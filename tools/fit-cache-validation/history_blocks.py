"""Compare individual history packets with reversible groups on a stopped public fixture.

This tests a possible on-disk layout separately from the installed V2 store.
Both experimental files keep the full object digest and reference count.
"""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import random
import sqlite3
import struct
import time

from history_layouts import Codec
from cold_owner import quant


def digest(data):
    return hashlib.sha256(data).digest()


def allocated(path):
    return path.stat().st_blocks * 512


def checked_expand(codec, packet):
    if len(packet) < 5 or packet[0] > 1 or int.from_bytes(packet[1:5], 'little') > 65536:
        raise ValueError('Expected an ordinary bounded outfit-history packet')
    return codec.expand(packet)


def entry(codec, packet):
    # Only use expanded input when this encoder can reconstruct the exact old wire.
    # Other encoder versions, qualities and custom packets can be carried literally.
    if len(packet) >= 5 and packet[0] <= 1 and int.from_bytes(packet[1:5], 'little') <= 65536:
        raw = checked_expand(codec, packet)
        for quality in (3, 5):
            if codec.encoder.encode(raw, quality) == packet:
                return quality, raw
    return 0, packet


def read_member(db, codec, ident, blocked):
    if blocked:
        checksum, payload, offset = db.execute(
            'SELECT o.hash,b.data,s.off FROM objects o JOIN slots s USING(id) '
            'JOIN blocks b ON b.id=s.block WHERE o.id=?', (ident,)).fetchone()
        raw = codec.expand(payload)
        quality, size = struct.unpack_from('<BI', raw, offset)
        field = raw[offset+5:offset+5+size]
        if len(field) != size or quality not in (0, 3, 5):
            raise ValueError('Invalid member')
        packet = codec.encoder.encode(field, quality) if quality else field
    else:
        checksum, packet = db.execute(
            'SELECT hash,data FROM objects JOIN payloads USING(id) WHERE id=?', (ident,)).fetchone()
    if digest(packet) != checksum:
        raise ValueError('History digest mismatch')
    return packet


def finish_group(db, codec, members):
    body = bytearray()
    offsets = []
    for ident, quality, field in members:
        offsets.append((ident, len(body)))
        body.extend(struct.pack('<BI', quality, len(field)))
        body.extend(field)
    block = db.execute('INSERT INTO blocks(data) VALUES (?)',
                       (codec.encoder.encode(bytes(body), 3),)).lastrowid
    db.executemany('INSERT INTO slots(id,block,off) VALUES(?,?,?)',
                   ((ident, block, off) for ident, off in offsets))


def run(source, directory, limit, group_size):
    directory.mkdir(parents=True)
    source = source.resolve(strict=True)
    wal = Path(str(source)+'-wal')
    if wal.exists() and wal.stat().st_size:
        raise ValueError('Checkpoint and close the source first')
    paths = [directory/'individual.sqlite3', directory/'grouped.sqlite3']
    if any(p.exists() for p in paths):
        raise ValueError('Use a fresh output directory')
    codec = Codec()
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro&immutable=1', uri=True)) as src, \
            closing(sqlite3.connect(paths[0])) as old, closing(sqlite3.connect(paths[1])) as new:
        src.execute('CREATE TEMP TABLE wanted(id INTEGER PRIMARY KEY)')
        src.execute('INSERT OR IGNORE INTO wanted SELECT h FROM fits WHERE h IS NOT NULL')
        for db in (old,new):
            db.execute('CREATE TABLE objects(id INTEGER PRIMARY KEY, hash BLOB NOT NULL UNIQUE, refs INTEGER NOT NULL)')
        old.execute('CREATE TABLE payloads(id INTEGER PRIMARY KEY, data BLOB NOT NULL)')
        new.execute('CREATE TABLE blocks(id INTEGER PRIMARY KEY, data BLOB NOT NULL)')
        new.execute('CREATE TABLE slots(id INTEGER PRIMARY KEY,block INTEGER NOT NULL,off INTEGER NOT NULL)')
        members = []
        ids = []
        total = literal = 0
        query = ('SELECT w.id,o.hash,o.refs,p.data FROM wanted w JOIN objects o ON o.id=w.id '
                 'JOIN payloads p ON p.id=w.id ORDER BY w.id LIMIT ?')
        for ident, checksum, refs, packet in src.execute(query,(limit,)):
            if digest(packet) != checksum:
                raise ValueError('Invalid source digest')
            for db in (old,new):
                db.execute('INSERT INTO objects VALUES(?,?,?)', (ident, checksum, refs))
            old.execute('INSERT INTO payloads VALUES(?,?)',(ident,packet))
            quality, field = entry(codec, packet)
            members.append((ident,quality,field))
            total += len(packet)
            literal += quality==0
            ids.append(ident)
            if len(members)==group_size:
                finish_group(new,codec,members)
                members.clear()
        if members:
            finish_group(new,codec,members)
        if not ids:
            raise ValueError('Empty sample')
        old.commit()
        new.commit()
        checked=0
        for ident in ids:
            if read_member(old,codec,ident,False) != read_member(new,codec,ident,True):
                raise ValueError('Reconstructed packet differs')
            checked+=1
        rng=random.Random(59)
        random_ids = rng.sample(ids,min(1024,len(ids)))
        trials=[]
        pooled={'individual':[], 'grouped':[]}
        arms=[('individual',old,False),('grouped',new,True)]
        for repeat in range(3):
            for reverse in (False,True):
                for label,db,blocked in (reversed(arms) if reverse else arms):
                    samples=[]
                    for ident in random_ids:
                        start=time.perf_counter_ns()
                        read_member(db,codec,ident,blocked)
                        samples.append((time.perf_counter_ns()-start)/1e6)
                    trials.append(dict(repeat=repeat+1, order='BA' if reverse else 'AB',
                                       arm=label, memberMs=quant(samples)))
                    pooled[label].extend(samples)
        timings={k:quant(v) for k,v in pooled.items()}
        refs_equal=(old.execute('SELECT SUM(refs) FROM objects').fetchone()
                    ==new.execute('SELECT SUM(refs) FROM objects').fetchone())
        if not refs_equal:
            raise ValueError('Reference total differs')
    return dict(checkedExactWire=checked, packetsCarriedLiterally=literal, requested=limit,
                oldestObjectIds=True, groupSize=group_size, originalWireBytes=total,
                closedAllocatedBytes=[allocated(p) for p in paths], warmRandomMemberMs=timings, trials=trials,
                boundary='History-only independent SQLite stores, exact old wire and digest; warm Python point reads. '
                         'A grouped reader may need to re-encode one member. No installed format change or renderer timing.')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('source','work','output'):
        p.add_argument('--'+name,required=True,type=Path)
    p.add_argument('--limit',type=int,default=10000)
    p.add_argument('--group',type=int,default=16)
    a=p.parse_args()
    if a.limit<=0 or not 1<=a.group<=256:
        p.error('Positive sample and 1 to 256 members per test block required')
    a.output.write_text(json.dumps(run(a.source,a.work,a.limit,a.group),indent=2)+'\n')
