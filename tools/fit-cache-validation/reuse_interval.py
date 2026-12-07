"""Measure a full closed fit-cache at independently controlled key and receipt-prefix reuse.

This offline capacity experiment always keeps the same addresses, packet bytes, reference
edges and per-fit historical snapshots. Only modeled digests and authenticated row headers
vary. Fresh stages and outputs are required. No game installation is edited.
"""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import struct
import sys
import time

from installed_verify import stopped_state

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'fit-cache-maintenance'))
from compact_store import shared_prefix

MASK_KEY = bytes(i ^ 0xa5 for i in range(256))
MASK_SIG = bytes(i ^ 0x3c for i in range(256))


def signed_parts(row):
    return hashlib.sha256(b'r10 family selection '+row['key']).digest()


def catalogue(db, output):
    """One pass independent of an existing dictionary. Keep only extremes and counts."""
    groups = {}
    for key, receipt in db.execute('SELECT k,receipt FROM fits'):
        if not isinstance(key,bytes) or len(key)!=32 or not isinstance(receipt,bytes) or len(receipt)<33:
            raise ValueError('Expected the tagged, keyed public outfit fixture')
        group = groups.get(key)
        if group is None:
            groups[key] = [1,receipt,receipt]
        else:
            group[0] += 1
            if receipt < group[1]: group[1] = receipt
            if receipt > group[2]: group[2] = receipt
    result = [{'key':key.hex(),'prefix':shared_prefix(first,last).hex(),'count':count}
              for key,(count,first,last) in sorted(groups.items())]
    output.write_text(json.dumps(result,indent=2)+'\n')


def read_families(path, keyed, prefixes):
    groups = [dict(key=bytes.fromhex(g['key']),prefix=bytes.fromhex(g['prefix']),count=g['count'])
              for g in json.loads(path.read_text())]
    by_family = sorted(groups,key=signed_parts)
    retained = by_family[:round(len(groups)*keyed/100)]
    # Distinct ordering: the few-digit selection threshold does not depend on digest values in a prefix.
    retained.sort(key=lambda g:hashlib.sha256(b'r10 prefix selection '+g['key']).digest())
    n = round(len(retained)*prefixes/100)
    preserved = {g['key'] for g in retained[:n]}
    templates = {}
    for ident,g in enumerate(sorted(retained,key=lambda x:x['key']),start=1):
        key = g['key']
        prefix = g['prefix'] if key in preserved else g['prefix'][:1]
        if not prefix or g['count']*(32-8+len(prefix)) <= 112+len(prefix):
            raise ValueError('Fixture groups must be profitable under the production rule')
        templates[key] = ident,prefix,g['count'],key in preserved
    return {g['key'] for g in groups}, templates


def ensure_fresh(path):
    if any(Path(str(path)+s).exists() for s in ('','-wal','-shm','-journal')):
        raise ValueError(f'Refusing existing output {path}')
    path.parent.mkdir(parents=True,exist_ok=True)


def require_space(path, amount):
    if shutil.disk_usage(path.parent).free < amount:
        raise OSError(f'Need {amount:,} free bytes before {path.name}')


def start_db(path, source, cache=500):
    db = sqlite3.connect(path,uri=True,isolation_level=None,timeout=0)
    db.execute('PRAGMA trusted_schema=OFF')
    db.execute('PRAGMA temp_store=FILE')
    db.execute("PRAGMA temp_store_directory='"+str(path.parent.resolve()).replace("'","''")+"'")
    db.execute(f'PRAGMA cache_size=-{cache*1024}')
    db.execute('PRAGMA synchronous=FULL')
    db.execute('ATTACH ? AS old',(source.resolve().as_uri()+'?mode=ro&immutable=1',))
    if db.execute('PRAGMA old.application_id').fetchone()!=(0x53464954,) or db.execute('PRAGMA old.user_version').fetchone()!=(4,):
        raise ValueError('Requires the closed, inline schema-4 source')
    return db


def transform(addr,key,receipt,families,templates):
    if len(addr)!=33 or addr[0]!=1:
        raise ValueError('This experiment requires distinct keyed slot addresses')
    t = templates.get(key)
    if t is None:
        # A bijection of the unique 32-byte slot digest gives exact, distinct opaque
        # input keys without relying on probabilistic hash collision arguments.
        changed = addr[1:].translate(MASK_KEY)
        if changed in families:
            raise ValueError('A generated distinct key overlaps the original key domain')
        return changed,receipt
    if not t[3]:
        # Tags 0–5 store the complete 32-byte signature immediately after the tag.
        if receipt[0]>5 or len(receipt)<33:
            raise ValueError('Unrecognized public receipt wire')
        receipt = receipt[:1]+addr[1:].translate(MASK_SIG)+receipt[33:]
    return key,receipt


def graph_hashes(db):
    end = db.execute('SELECT max(id) FROM old.objects').fetchone()[0]
    buf = bytearray(32*(end+1))
    for ident,h in db.execute('SELECT id,hash FROM old.objects ORDER BY id'):
        buf[32*ident:32*(ident+1)] = h
    return buf


def fill_rows(stage, source, families, templates, order, page_size, cache):
    ensure_fresh(stage)
    started=time.monotonic()
    with closing(start_db(stage,source,cache)) as db:
        db.execute(f'PRAGMA page_size={page_size}')
        db.execute('PRAGMA auto_vacuum=FULL')
        db.execute('BEGIN')
        schema=db.execute("SELECT sql FROM old.sqlite_schema WHERE name='fits'").fetchone()[0]
        db.execute(schema)
        if templates:
            db.execute('CREATE TABLE fit_templates(id INTEGER PRIMARY KEY,k BLOB NOT NULL UNIQUE,prefix BLOB NOT NULL,refs INTEGER NOT NULL)')
            db.executemany('INSERT INTO fit_templates VALUES(?,?,?,?)',[(i,k,p,n) for k,(i,p,n,_) in templates.items()])
        hashes=graph_hashes(db)
        head={}
        epoch=db.execute('SELECT epoch FROM old.state WHERE id=1').fetchone()[0]
        # h increments once per independent historical outfit. Each outfit keeps its original
        # membership; address provides a stable tie-breaker for its one or more pieces.
        by='h,addr' if order=='outfits' else 'addr'
        rows=db.execute('SELECT addr,k,fmt,p,b,h,receipt,stamp FROM old.fits ORDER BY '+by)
        batch=[];count=0;factored=0;preserved=0
        uses={};extremes={}
        for addr,key,fmt,p,b,h,raw,stamp in rows:
            logical,receipt=transform(addr,key,raw,families,templates)
            if logical!=key or receipt!=raw:
                typ=(fmt,p,b)
                if typ not in head:
                    head[typ]=(struct.pack('<iqBB',fmt,epoch,b is not None,3),bytes(hashes[32*p:32*(p+1)])+
                               (bytes(hashes[32*b:32*(b+1)]) if b is not None else b''))
                prefix,body=head[typ]
                stamp=hashlib.sha256(prefix+addr+logical+body+hashes[32*h:32*(h+1)]+receipt).digest()
            templ=templates.get(logical)
            if templ:
                tid,prefix,_,same=templ
                if not receipt.startswith(prefix): raise ValueError('Template does not match the original bytes')
                if tid not in extremes: extremes[tid]=[receipt,receipt]
                elif receipt<extremes[tid][0]: extremes[tid][0]=receipt
                elif receipt>extremes[tid][1]: extremes[tid][1]=receipt
                physical,part=tid,receipt[len(prefix):]
                factored+=1;preserved+=same;uses[tid]=uses.get(tid,0)+1
            else: physical,part=logical,receipt
            batch.append((addr,physical,fmt,p,b,part,stamp,h));count+=1
            if len(batch)==2048:
                db.executemany('INSERT INTO fits VALUES(?,?,?,?,?,?,?,?)',batch);batch.clear()
        db.executemany('INSERT INTO fits VALUES(?,?,?,?,?,?,?,?)',batch)
        if any(uses.get(i)!=n or shared_prefix(*extremes[i])!=prefix for i,prefix,n,_ in templates.values()):
            raise ValueError('Dictionary differs from full membership or the actual common prefix')
        db.execute('PRAGMA application_id=0x53464954')
        db.execute('PRAGMA user_version='+str(5 if templates else 4))
        db.commit()
    prefix_histogram={}
    for _,prefix,rows,_ in templates.values():
        length=len(prefix)
        prefix_histogram[length]=prefix_histogram.get(length,0)+rows
    prefix_bytes=sum(n*amount for n,amount in prefix_histogram.items())
    return dict(rows=count,factoredRows=factored,originalPrefixRows=preserved,templates=len(templates),
                sharedPrefixLengthToRowCount=prefix_histogram,totalSharedPrefixBytesAcrossRows=prefix_bytes,
                meanSharedPrefixPerTemplatedRow=prefix_bytes/factored if factored else None,
                meanSharedPrefixPerAllRows=prefix_bytes/count,
                distinctFullKeysPerRow=(count-factored+len(templates))/count,
                distinctFullKeys=count-factored+len(templates),reusedFullKeyFraction=(factored-len(templates))/count,
                templateCoverage=factored/count,fullPrefixCoverage=preserved/count,
                fitStageBytes=stage.stat().st_blocks*512,elapsedSeconds=time.monotonic()-started)


def add_graph(path,source):
    with closing(start_db(path,source)) as db:
        db.execute('BEGIN')
        for table in ('state','objects','payloads'):
            db.execute(db.execute('SELECT sql FROM old.sqlite_schema WHERE name=?',(table,)).fetchone()[0])
            db.execute(f'INSERT INTO {table} SELECT * FROM old.{table} ORDER BY id')
        for name in ('object_prefix','object_hash_insert','object_hash_update'):
            db.execute(db.execute('SELECT sql FROM old.sqlite_schema WHERE name=?',(name,)).fetchone()[0])
        db.commit()


def vacuum(source,dest):
    ensure_fresh(dest)
    with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        db.execute('PRAGMA temp_store=FILE')
        db.execute("PRAGMA temp_store_directory='"+str(dest.parent.resolve()).replace("'","''")+"'")
        db.execute('VACUUM INTO ?', (str(dest.resolve()),))


def disk_record(db,source):
    path=db.resolve()
    initial=stopped_state(path)
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as conn:
        # dbstat's aggregate mode enumerates the same pages without sorting a
        # temporary GROUP BY record for every one of a million-plus pages.
        tables={name:dict(pageBytes=n,payloadBytes=b,pageSlack=u) for name,n,b,u in
                conn.execute('SELECT name,pgsize,payload,unused FROM dbstat WHERE aggregate=1')}
        meta={field:conn.execute('PRAGMA '+field).fetchone()[0] for field in
              ('application_id','user_version','page_size','freelist_count')}
        plans=[r[-1] for r in conn.execute('EXPLAIN QUERY PLAN SELECT id FROM objects WHERE hash=?1 AND substr(hash,1,4)=substr(?1,1,4)',(bytes(32),))]
        if not any('SEARCH' in row for row in plans):
            raise ValueError('Full-digest lookup no longer uses the prefix index')
    if initial!=stopped_state(path):raise ValueError('File changed during physical measurement')
    res=dict(fileBytes=path.stat().st_size,allocatedBytes=path.stat().st_blocks*512,pages=tables,lookup=plans,**meta)
    res['bytesPerOutfit']=res['allocatedBytes']/source['distinctReferencedHistories']
    res['bytesPerFit']=res['allocatedBytes']/source['rows']
    return res


def sample_report(source, target, families, templates):
    d=json.loads(source.read_text());changed=0
    for s in d['samples']:
        key=bytes.fromhex(s['key']);slot=bytes.fromhex(s['slot']);t=templates.get(key)
        if t is None:
            s['key']=slot.translate(MASK_KEY).hex().upper();changed+=1
        elif not t[3]:
            s['signature']=slot.translate(MASK_SIG).hex().upper();changed+=1
    target.write_text(json.dumps(d,separators=(',',':'))+'\n')
    return changed


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ['source','catalogue']:p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--make-catalogue',action='store_true');p.add_argument('--source-audit',type=Path)
    p.add_argument('--source-report',type=Path);p.add_argument('--work',type=Path);p.add_argument('--output',type=Path)
    p.add_argument('--key-percent',type=float);p.add_argument('--prefix-percent',type=float)
    p.add_argument('--order',choices=('outfits','address'),default='outfits')
    p.add_argument('--compare-packers',action='store_true',help='Also compare the whole-file and per-tree compact results (small validation fixtures).')
    p.add_argument('--fit-stage-only',action='store_true',
                   help='Close the private fit tree and record its distribution. Repeat without this switch to assemble and measure the complete database.')
    p.add_argument('--measure-pack-budget',action='store_true',
                   help='Measure packed fit-tree bytes first to allow direct whole-file packing on a constrained volume.')
    p.add_argument('--reserve-mib',type=int,default=480)
    p.add_argument('--build-cache-mib',type=int,default=500,
                   help='Offline SQLite page cache for random fit-tree inserts. Does not affect game settings.')
    a=p.parse_args();src=a.source.resolve(strict=True);original=stopped_state(src)
    if a.make_catalogue:
        with closing(sqlite3.connect(src.as_uri()+'?immutable=1',uri=True)) as db:catalogue(db,a.catalogue)
        return
    if not all((a.work,a.output,a.source_audit,a.source_report)) or any(x is None or not 0<=x<=100 for x in (a.key_percent,a.prefix_percent)):
        p.error('Supply work, output, source audit/report and percentages in [0,100]')
    a.work.mkdir(parents=True,exist_ok=True);a.output.parent.mkdir(parents=True,exist_ok=True)
    stage=a.work/'fit-tree.sqlite3';pre=a.work/'before'/'ClothingFitCache59'/'fits.sqlite3';out=a.work/'after'/'ClothingFitCache59'/'fits.sqlite3'
    ensure_fresh(pre);ensure_fresh(out)
    source=json.loads(a.source_audit.read_text());families,templates=read_families(a.catalogue,a.key_percent,a.prefix_percent)
    with closing(sqlite3.connect(src.as_uri()+'?immutable=1',uri=True)) as db:page=db.execute('PRAGMA page_size').fetchone()[0]
    info=dict(order=a.order,requestedKeyFamiliesPercent=a.key_percent,requestedPreservePrefixWithinSharedFamiliesPercent=a.prefix_percent,
              sourceCatalogueSha256=source['catalogueSha256'],outfits=source['distinctReferencedHistories'],rows=source['rows'])
    def save():a.output.write_text(json.dumps(info,indent=2)+'\n')
    if stage.exists() and a.output.exists():
        old=json.loads(a.output.read_text())
        if not all(old.get(k)==v for k,v in info.items()) or 'actual' not in old:raise ValueError('Cannot resume a partial or different fit stage')
        info=old
    else:
        info['actual']=fill_rows(stage,src,families,templates,a.order,page,a.build_cache_mib);save()
    if info['actual']['rows']!=source['rows']:raise ValueError('Source cardinality changed')
    if a.fit_stage_only:
        if original!=stopped_state(src):raise ValueError('Source changed during fit-tree preparation')
        return
    reserve=a.reserve_mib*1024**2
    # B-tree bytes for all invariant tables are known. Use the measured uncompressed
    # fit B-tree size as a safe predictor for a new whole file, allowing pointer-map pages.
    with closing(sqlite3.connect(src.as_uri()+'?immutable=1',uri=True)) as db:
        graph=db.execute("SELECT sum(pgsize) FROM dbstat WHERE aggregate=1 AND name IN ('objects','payloads','object_prefix','state')").fetchone()[0]
    estimated=stage.stat().st_size+graph+max(8*1024**2,src.stat().st_size//500)
    compact_estimated=estimated
    if a.measure_pack_budget:
        fit_probe=a.work/'fit-budget.sqlite3'
        require_space(fit_probe,stage.stat().st_size+reserve)
        vacuum(stage,fit_probe)
        info['fitBudgetProbeBytes']=fit_probe.stat().st_size
        compact_estimated=fit_probe.stat().st_size+graph+max(8*1024**2,src.stat().st_size//500)
        fit_probe.unlink()
    duplicated=shutil.disk_usage(pre.parent).free>=estimated+reserve
    if duplicated:
        shutil.copyfile(stage,pre)
    else:
        # The final low-reuse database can be larger than half a scratch volume.
        # Deliver an actual pre-pack file then replay its deterministic fit stage,
        # if necessary, instead of assuming two near-six-GB files will fit.
        require_space(pre,graph+max(8*1024**2,src.stat().st_size//500)+reserve)
        stage.rename(pre)
    add_graph(pre,src);info['asBuilt']=disk_record(pre,source);save()
    # Reserve full-file VACUUM where possible. Otherwise rebuild unchanged graph trees
    # after VACUUM of the fit trees. All reported bytes are from complete on-disk files.
    full=shutil.disk_usage(pre.parent).free+(stage.stat().st_blocks*512 if duplicated else 0) >= compact_estimated+reserve
    if full and not a.compare_packers:
        if duplicated:stage.unlink()
        vacuum(pre,out);info['compactMethod']='whole-file VACUUM INTO';pre.unlink()
    else:
        if a.compare_packers:
            control=a.work/'whole.sqlite3';vacuum(pre,control);info['wholeControl']=disk_record(control,source);control.unlink()
        pre.unlink()
        if not duplicated:
            again=fill_rows(stage,src,families,templates,a.order,page,a.build_cache_mib)
            if again['rows']!=info['actual']['rows'] or again['fitStageBytes']!=info['actual']['fitStageBytes']:
                raise ValueError('Deterministic stage replay differs')
        vacuum(stage,out);stage.unlink();add_graph(out,src)
        info['compactMethod']='SQLite VACUUM INTO for fit/dictionary trees; rebuilt identical fixed graph tables in ID order and bulk-created the index'
        # Once the pre-pack file has been released, a second, whole-file compact
        # copy may fit even when the original before/after pair would not.
        if not a.compare_packers and shutil.disk_usage(out.parent).free >= out.stat().st_size+reserve:
            info['compactTrees']=disk_record(out,source)
            certified=a.work/'whole.sqlite3'
            vacuum(out,certified)
            os.replace(certified,out)
            info['compactMethod']='Whole-file VACUUM INTO after packing fit/dictionary trees and copying the fixed graph'
    info['packed']=disk_record(out,source)
    if a.compare_packers:
        x,y=info['wholeControl'],info['packed']
        if x['fileBytes']!=y['fileBytes'] or x['pages']!=y['pages']:
            raise ValueError('Whole-file packing and compact-tree reconstruction differ')
    info['mutatedSampleEntries']=sample_report(a.source_report,a.work/'samples.json',families,templates)
    if original!=stopped_state(src):raise ValueError('Source changed during measurement')
    save()


if __name__=='__main__':main()
