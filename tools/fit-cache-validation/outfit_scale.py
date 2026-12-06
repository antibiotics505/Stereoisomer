"""Offline capacity experiment. Expand complete solver templates into distinct outfit addresses.
Reads geometry packets from an actual provider installation; inserts equivalent V2 rows in
batches. It measures physical layout and receipts, never runtime or IO latency in the game.
"""
import argparse
import collections
import ctypes
import ctypes.util
import hashlib
import json
import random
from pathlib import Path
import sqlite3
import struct
import time
from receipt_wire import encode as encode_receipt


def digest(data):
    return hashlib.sha256(data).digest()


def string(value):
    data = value.encode()
    n = len(data)
    prefix = bytearray()
    while n >= 128:
        prefix.append(128 | (n & 127))
        n >>= 7
    prefix.append(n)
    return bytes(prefix) + data


class Histories:
    """The provider's V2 BinaryWriter history and Pack(raw, null) Brotli Q3 window 20."""
    def __init__(self, quality=3, compact=False):
        self.compact = compact
        self.quality = quality
        lib = ctypes.CDLL(ctypes.util.find_library('brotlienc') or 'libbrotlienc.so')
        self.compress = lib.BrotliEncoderCompress
        self.compress.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_size_t,
                                  ctypes.c_char_p, ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p]
        self.compress.restype = ctypes.c_int
        self.recent = collections.deque(maxlen=12)

    def encode(self, raw, quality):
        buf = ctypes.create_string_buffer(len(raw) + 128)
        size = ctypes.c_size_t(len(buf))
        if not self.compress(quality, 20, 0, len(raw), raw, ctypes.byref(size), buf):
            raise ValueError('Brotli compression failed')
        compressed = buf.raw[:size.value]
        smaller = len(compressed) < len(raw)
        return struct.pack('<BI', smaller, len(raw)) + (compressed if smaller else raw)

    def pack(self, raw):
        packet = self.encode(raw, self.quality)
        if self.compact and len(packet) >= 32:
            alternative = self.encode(raw, 5)
            if len(alternative) < len(packet):
                return alternative
        return packet

    def remember(self, shape, defs):
        self.recent.appendleft(string(shape) + string(defs))
        return self.pack(bytes([len(self.recent)]) + b''.join(self.recent))


def address(shape, defs, target, context, index):
    slot = dict(Outfit=dict(Shape=shape, OrderedDefs=defs), Target=target, Context=context, Index=index)
    wire = json.dumps(slot, separators=(',', ':')).encode('ascii')
    return b'\x01' + digest(wire)


def metadata(shape, defs, target, context, index, signature, compact=False):
    return encode_receipt(shape,defs,target,context,index,signature,compact)


def alloc(path):
    try:
        st = path.stat()
        return st.st_blocks * 512
    except FileNotFoundError:
        return 0


def files(dbpath):
    return {ext or 'db':alloc(Path(str(dbpath) + ext)) for ext in ('','-wal','-shm')}


def peak(peaks, values):
    for k,v in dict(**values, total=sum(values.values())).items():
        peaks[k] = max(peaks.get(k,0), v)


def verify_resume_samples(db, samples, geometry, histories, compact_receipt, templates):
    """Check stored receipt, key, two packet identities and history against every earlier witness."""
    by_body=collections.defaultdict(set)
    for _,rows in geometry:
        for r,ids in rows:
            by_body[r['body']].add(tuple(pair[0] for pair in ids))
    by_id = {ident:(key,prefix) for key,(ident,prefix) in templates.items()}
    for s in samples:
        slot=b'\x01'+bytes.fromhex(s['slot'])
        record=db.execute('select k,fmt,p,b,receipt,d.data from fits join payloads d on h=d.id where addr=?',(slot,)).fetchone()
        if record and isinstance(record[0],int):
            key,prefix=by_id[record[0]]
            record=(key,*record[1:4],prefix+record[4],record[5])
        fields=(s['shape'],s['defs'],s['target'],s['context'],s['index'],bytes.fromhex(s['signature']))
        recent=s['history']
        history=histories.pack(bytes([len(recent)])+b''.join(string(r['Shape'])+string(r['OrderedDefs']) for r in recent))
        if (record is None or record[0]!=bytes.fromhex(s['key']) or record[1]!=s['fmt']
            or tuple(record[2:4]) not in by_body[s['rawBody']] or record[4]!=metadata(*fields,compact=compact_receipt)
            or record[5]!=history):
            raise ValueError('Earlier outfit or history does not match the existing capacity database')


def load(a, db):
    source=a.source_db.resolve(strict=True)
    wal=Path(str(source)+'-wal')
    if wal.exists() and wal.stat().st_size:
        raise ValueError('Use a closed, checkpointed source installation')
    src = sqlite3.connect(source.as_uri() + '?mode=ro&immutable=1', uri=True)
    for sql, in src.execute("select sql from sqlite_master where sql is not null order by rowid"):
        if a.rowid_fits and sql.startswith("CREATE TABLE fits("):
            sql = sql.replace(" WITHOUT ROWID", "")
        db.execute(sql)
    for pragma in ('application_id','user_version'):
        db.execute('pragma '+pragma+'='+str(src.execute('pragma '+pragma).fetchone()[0]))
    db.execute('insert into state(id,epoch) values(1,0)')
    manifest = json.loads(a.manifest.read_text())
    history_codec = Histories(3, a.compact_history)
    old_codec = Histories(3)
    source_histories = collections.Counter()
    groups = collections.defaultdict(list)
    packets, roles = {}, collections.defaultdict(set)
    shared_bodies = {}
    for r in manifest['rows']:
        if not r['completeOutfit']:
            continue
        defs = '\n'.join(r['outfit'])
        ix, target, ctx = r['index'],r['target'],r['context']
        addr = address(r['shape'],defs,target,ctx,ix)
        assert addr[1:].hex().upper()==r['slotId']
        p,b,receipt,stored_history = src.execute(
            'select p,b,receipt,d.data from fits join payloads d on h=d.id where addr=?',(addr,)).fetchone()
        items = r['history']
        raw_history = bytes([len(items)]) + b''.join(string(t['Shape'])+string(t['OrderedDefs']) for t in items)
        if stored_history == history_codec.pack(raw_history):
            source_histories['matches_selected'] += 1
        elif a.compact_history and stored_history == old_codec.pack(raw_history):
            # A same-body source database from before the Q5 option has canonical Q3 snapshots.
            source_histories['compatible_prior'] += 1
        else:
            raise ValueError('Native encoder differs from the production snapshot for '+r['slotId'])
        fields=(r['shape'],defs,target,ctx,ix,bytes.fromhex(r['signature']))
        if receipt not in (metadata(*fields),metadata(*fields,compact=True)):
            raise ValueError('Source receipt differs from both supported provider encodings')
        if a.body_reuse=='shared':
            # Capacity control: hold this source mesh and one actual solved result
            # fixed, while independent outfit addresses, receipts and histories grow.
            # Preserve the selected solve's key and signature along with its bytes.
            chosen,p,b=shared_bodies.setdefault((r['format'],r['source']),(r,p,b))
            r = {**r, **{field:chosen[field] for field in ('body','key','signature')}}
        ids = []
        for oid,role in ((p,'geometry'),(b,'basis')):
            if oid is None:
                ids.append((None,b''))
                continue
            if oid not in packets:
                h,data=src.execute('select o.hash,d.data from objects o join payloads d using(id) where o.id=?',(oid,)).fetchone()
                assert digest(data)==h
                db.execute('insert into objects values(?,?,0)',(oid,h))
                db.execute('insert into payloads values(?,?)',(oid,data))
                packets[oid]=h
            roles[role].add(oid)
            ids.append((oid,packets[oid]))
        groups[r['shape'], tuple(r['outfit'])].append((r,ids))
    for oid in roles['geometry'] & roles['basis']:
        roles['both'].add(oid)
    geometry_bytes={}
    for role,ids in roles.items():
        geometry_bytes[role]=sum(src.execute('select length(data) from payloads where id=?',(i,)).fetchone()[0] for i in ids)
    src.close()
    return sorted(groups.items()),max(packets),geometry_bytes,source_histories


def run(a):
    a.work.mkdir(parents=True,exist_ok=True)
    path=a.work/'fits.sqlite3'
    if path.exists()!=a.resume_held:
        raise ValueError('Use a fresh directory for a new arm, or resume an existing held-history experiment')
    if a.resume_held and not a.output.is_file():
        raise ValueError('Resume requires an existing capacity database and its own preceding tier report')
    db=sqlite3.connect(path)
    if a.page_bytes:
        db.execute('pragma page_size='+str(a.page_bytes))
    db.execute('pragma auto_vacuum=FULL')
    db.execute('pragma journal_mode=wal')
    db.execute('pragma synchronous=FULL')
    db.execute('pragma cache_size='+str(-1024*a.cache_mib))
    db.execute('pragma wal_autocheckpoint=8192')
    db.execute('pragma journal_size_limit=0')
    if a.resume_held:
        with sqlite3.connect(':memory:') as staging:
            groups,last_id,geometry,source_histories=load(a,staging)
    else:
        groups,last_id,geometry,source_histories=load(a,db)
    db.commit()
    hist=Histories(a.history_quality, a.compact_history)
    # Across different shapes, the same starting garment list gets disjoint cosmetic
    # triples in this sensitivity arm. This gives distinct ordered garments even if
    # the shape column is ignored. The default counts the provider's shape + garments.
    ranks = []
    occurrence = collections.Counter()
    for (_, base_names), _ in groups:
        ranks.append(occurrence[base_names])
        occurrence[base_names] += 1
    start=time.monotonic()
    tiers=sorted(set(a.tiers))
    if tiers[0] < len(groups):
        raise ValueError('First tier must visit all preloaded geometry templates')
    peaks={}
    stage_peaks={}
    ref_counts=collections.Counter()
    # The offline writer packs the same known live templates as the provider. Contents
    # and row stamps remain over original full keys/receipts. Only the capacity fixture
    # memoizes its stopped catalogue for batch construction.
    templates={}
    template_refs=collections.Counter()
    if db.execute('pragma user_version').fetchone()==(5,):
        templates={key:(ident,prefix) for ident,key,prefix in db.execute('select id,k,prefix from fit_templates')}
    cached={}
    fit_count=0
    histories_bytes=0
    receipt_bytes=0
    recent=collections.deque(maxlen=64)
    held_history = a.history_cadence == 0
    if held_history:
        # A prewarm can persist many fits before another outfit is remembered.
        # Use a real observed history, including the observed order.
        first_row = max((r for _, rows in groups for r, _ in rows),key=lambda r: len(r['history']))
        recent.extend(first_row['history'])
        hist.recent.extend(string(o['Shape'])+string(o['OrderedDefs']) for o in recent)
    hid=None
    history_count=0
    audit=[]
    samples=[]
    samples_at=set(tiers)
    rng=random.Random(1729)
    for end in tiers:
        samples_at.update(rng.sample(range(1,end+1),min(end,a.samples_per_tier)))
    completed=0
    if a.resume_held:
        previous=json.loads(a.output.read_text())
        fits_schema=db.execute("select sql from sqlite_schema where name='fits'").fetchone()[0]
        if ('WITHOUT ROWID' not in fits_schema.upper())!=a.rowid_fits:
            raise ValueError('Resume needs the original address index layout')
        if a.page_bytes and db.execute('pragma page_size').fetchone()[0]!=a.page_bytes:
            raise ValueError('Resume needs the original page size')
        m=previous.get('metadata')
        if m is None:
            raise ValueError('Earlier report lacks a source manifest digest. Rebuild that arm before extending it.')
        elif (m['manifest_sha256']!=digest(a.manifest.read_bytes()).hex()
            or m.get('history_cadence',1)!=a.history_cadence or m['compact_history']!=a.compact_history or m.get('compact_receipt',False)!=a.compact_receipt
            or m['distinct_ordered_garments']!=a.distinct_apparel
            or m.get('body_reuse','observed')!=a.body_reuse or m.get('unique_label_suffix',False)!=a.unique_labels
            or m['canonical_quality']!=a.history_quality):
            raise ValueError('Resume needs the same solver templates, names, history stream and encoding')
        verify_resume_samples(db,previous['samples'],groups,hist,a.compact_receipt,templates)
        totals=('select count(*),sum(length(f.receipt)+coalesce(length(t.prefix),0)) from fits f left join fit_templates t on t.id=f.k'
                if templates else 'select count(*),sum(length(receipt)) from fits')
        fit_count,receipt_bytes=db.execute(totals).fetchone()
        per_cycle=sum(len(rows) for _,rows in groups)
        rounds,remaining=divmod(fit_count,per_cycle)
        completed=rounds*len(groups)
        for _,rows in groups:
            if remaining==0:break
            remaining-=len(rows);completed+=1
        if remaining!=0 or completed<previous['tiers'][-1]['outfits'] or completed>=tiers[-1]:
            raise ValueError('Stored fits do not end at a complete, extendible outfit')
        raw_recent,seal=db.execute('select recent,recent_hash from state where id=1').fetchone()
        if digest(raw_recent)!=seal:raise ValueError('Stored recent history digest differs')
        recent=collections.deque(json.loads(raw_recent),maxlen=64)
        hist.recent.clear()
        hist.recent.extend(string(o['Shape'])+string(o['OrderedDefs']) for o in list(recent)[:12])
        history=hist.pack(bytes([len(hist.recent)])+b''.join(hist.recent))
        hh=digest(history)
        history_count,histories_bytes=db.execute('select count(*),sum(length(data)) from payloads where id>?',(last_id,)).fetchone()
        if history_count!=(1 if held_history else (completed-1)//a.history_cadence+1):
            raise ValueError('History object count differs from the committed outfit sequence')
        hid=last_id+history_count
        stored=db.execute('select hash,data from objects join payloads using(id) where id=?',(hid,)).fetchone()
        if stored!=(hh,history):raise ValueError('Last committed per-outfit history differs')
        audit,samples=previous['tiers'],previous['samples']
        peaks=dict(audit[-1]['peaks_at_commits'])
        print(f'Resuming after {completed} committed outfits',flush=True)
    for n in range(completed,tiers[-1]):
        template=n%len(groups)
        round_no=n//len(groups)
        shape,original=groups[template][0]
        if a.distinct_apparel:
            round_no = round_no * occurrence[original] + ranks[template]
        if round_no >= 8*512*512:
            raise ValueError('Fixture variant vocabulary exhausted')
        variant=(round_no*1321817)%(8*512*512)
        alias=variant%8
        rows=groups[template][1]
        suffix='_V'+str(alias)
        if a.unique_labels:
            suffix += '_'+digest(str(n).encode()).hex()[:32]
        names=[v+suffix for v in original]
        defs='\n'.join(names+['OuterTrim'+str((variant//8)%512),'OuterBadge'+str(variant//4096)])
        if hid is None or (not held_history and n%a.history_cadence==0):
            if held_history:
                history=hist.pack(bytes([len(hist.recent)])+b''.join(hist.recent))
            else:
                recent.appendleft(dict(Shape=shape,OrderedDefs=defs))
                history=hist.remember(shape,defs)
            hh=digest(history)
            hid=last_id+history_count+1
            db.execute('insert into objects values(?,?,?)',(hid,hh,len(rows)))
            db.execute('insert into payloads values(?,?)',(hid,history))
            histories_bytes+=len(history)
            history_count+=1
        else:
            ref_counts[hid]+=len(rows)
        for r,((p,ph),(b,bh)) in rows:
            target=r['target']+suffix
            fmt,ctx,ix=r['format'],r['context'],r['index']
            ckey=(template,r['slotId'],alias)
            if a.unique_labels:
                key,sig=(digest(bytes.fromhex(r[k])+suffix.encode()) for k in ('key','signature'))
            elif ckey not in cached:
                # Outer, non-solving cosmetic names do not change the solved support stream.
                cached[ckey]=(digest(bytes.fromhex(r['key'])+suffix.encode()),digest(bytes.fromhex(r['signature'])+suffix.encode()))
            if not a.unique_labels:key,sig=cached[ckey]
            addr=address(shape,defs,target,ctx,ix)
            receipt=metadata(shape,defs,target,ctx,ix,sig,a.compact_receipt)
            receipt_bytes+=len(receipt)
            header=struct.pack('<iqBB',fmt,0,b is not None,3)
            stamp=digest(header+addr+key+ph+bh+hh+receipt)
            stored_key,stored_receipt=key,receipt
            selected=templates.get(key)
            if selected and receipt.startswith(selected[1]):
                stored_key,prefix=selected
                stored_receipt=receipt[len(prefix):]
                template_refs[stored_key]+=1
            db.execute('insert into fits values(?,?,?,?,?,?,?,?)',(addr,stored_key,fmt,p,b,stored_receipt,stamp,hid))
            ref_counts[p]+=1
            if b is not None:
                ref_counts[b]+=1
            fit_count+=1
            if len(samples)<2 or n+1 in samples_at:
                samples.append(dict(outfit=n+1,slot=addr[1:].hex().upper(),key=key.hex().upper(),fmt=fmt,
                                    shape=shape,defs=defs,target=target,context=ctx,index=ix,
                                    rawBody=r['body'],signature=sig.hex().upper(),history=list(recent)[:12]))
        if (n+1)%4096==0 or n+1 in tiers:
            db.executemany('update objects set refs=refs+? where id=?',[(v,k) for k,v in ref_counts.items()])
            ref_counts.clear()
            if template_refs:
                db.executemany('update fit_templates set refs=refs+? where id=?',[(n,k) for k,n in template_refs.items()])
                template_refs.clear()
            current=json.dumps(list(recent),separators=(',',':')).encode()
            db.execute('update state set recent=?,recent_hash=? where id=1',(current,digest(current)))
            db.commit()
            physical=files(path)
            peak(peaks,physical)
            peak(stage_peaks,physical)
            if a.pause_file and a.pause_file.exists():
                paused = a.pause_file.with_suffix('.paused')
                paused.touch()
                try:
                    while a.pause_file.exists():
                        time.sleep(.1)
                finally:
                    paused.unlink(missing_ok=True)
        if n+1 not in tiers:
            continue
        checkpoint=db.execute('pragma wal_checkpoint(truncate)').fetchone()
        if checkpoint[0]:
            raise RuntimeError(checkpoint)
        tables={s:dict(pages=c,allocated_bytes=sz,payload_bytes=live,unused_bytes=free)
                for s,c,sz,live,free in db.execute('select name,count(*),sum(pgsize),sum(payload),sum(unused) from dbstat group by name')}
        allocated=alloc(path)
        assert db.execute('select count(*) from fits').fetchone()[0]==fit_count
        record=dict(outfits=n+1,fits=fit_count,db_bytes=path.stat().st_size,allocated_bytes=allocated,
                    bytes_per_outfit=allocated/(n+1),bytes_per_fit=allocated/fit_count,unique_geometry_role_bytes=geometry,
                    unique_historical_snapshots=history_count,
                    unique_history_bytes=histories_bytes,receipt_bytes=receipt_bytes,slot_key_stamp_bytes=fit_count*(33+32+32),
                    peaks_at_commits=dict(peaks),stage_peaks_at_commits=dict(stage_peaks),freelist_pages=db.execute('pragma freelist_count').fetchone()[0],
                    tables=tables,elapsed_s=time.monotonic()-start,process_started_after_outfits=completed)
        audit.append(record)
        stage_peaks.clear()
        a.output.write_text(json.dumps(dict(metadata=dict(sqlite=sqlite3.sqlite_version,
                manifest_sha256=digest(a.manifest.read_bytes()).hex(),source_histories=dict(source_histories),
                compact_history=a.compact_history,compact_receipt=a.compact_receipt,canonical_quality=a.history_quality,
                distinct_ordered_garments=a.distinct_apparel,history_cadence=a.history_cadence,
                unique_label_suffix=a.unique_labels,body_reuse=a.body_reuse,bulk_page_cache_mib=a.cache_mib,
                resumed_after_outfits=completed,samples_per_tier=a.samples_per_tier,
                auto_vacuum=db.execute('pragma auto_vacuum').fetchone()[0],
                page_size=db.execute('pragma page_size').fetchone()[0],complete_templates=len(groups)),
                method='offline full schema with batched insertion; two synthetic outer cosmetics, reused solver bodies; not a play trace',tiers=audit,samples=samples),indent=2)+'\n')
        print(json.dumps({k:record[k] for k in ('outfits','fits','db_bytes','allocated_bytes','bytes_per_outfit','elapsed_s')}),flush=True)
    assert db.execute('pragma quick_check').fetchone()[0]=='ok'
    assert db.execute('select sum(refs) from objects').fetchone()[0]==db.execute('select count(p)+count(b)+count(h) from fits').fetchone()[0]
    db.close()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('manifest','source-db','work','output'):
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--page-bytes', type=int, choices=(1024,2048,4096,8192,16384,32768,65536))
    p.add_argument('--distinct-apparel',action='store_true',help='Allocate different garment name triples across body shapes')
    p.add_argument('--compact-history',action='store_true',help='Match opt-in production Q5 only when shorter than the canonical packet')
    p.add_argument('--compact-receipt',action='store_true',help='Use the provider compact receipt wire when it is strictly shorter')
    p.add_argument('--history-cadence',type=int,default=1,
        help='Remember an outfit every N outfits, or 0 for one fixed observed history throughout a prewarm')
    p.add_argument('--unique-labels',action='store_true',help='Add a distinct 32-hex suffix to each generated garment alias')
    p.add_argument('--body-reuse',choices=('observed','shared'),default='observed',
        help='Use each observed solve or share one actual solved body per format and source mesh')
    p.add_argument('--cache-mib',type=int,default=192,help='Offline bulk loader SQLite page cache size, independent of the runtime')
    p.add_argument('--pause-file',type=Path,help='Pause after committing a batch while this file exists; create a .paused acknowledgement')
    p.add_argument('--resume','--resume-held',dest='resume_held',action='store_true',help='Resume a committed capacity experiment from its own database and tier report')
    p.add_argument('--samples-per-tier',type=int,default=0,help='Draw up to N additional deterministic outfits from each tier prefix for decoder checks')
    p.add_argument('--history-quality',type=int,choices=range(12),default=3)
    p.add_argument('--rowid-fits', action='store_true', help='measure the rowid plus secondary address index alternative')
    p.add_argument('--tiers',type=int,nargs='+',default=[1000,10000,100000,1000000])
    args=p.parse_args()
    if min(args.history_cadence,args.samples_per_tier)<0 or args.cache_mib<=0:p.error('Use nonnegative counts and a positive cache size')
    run(args)
