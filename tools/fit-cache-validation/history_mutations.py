"""Measure standalone exact history grouping with random point reads, live replacements and reclaim."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import random
import sqlite3
import struct
import time

from cold_owner import quant
from history_blocks import allocated, digest, entry, read_member
from history_layouts import Codec


def source_packets(source, count):
    wal = Path(str(source) + '-wal')
    if wal.exists() and wal.stat().st_size:
        raise ValueError('Select a checkpointed fixture')
    with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        sql = '''SELECT o.hash,p.data FROM (SELECT DISTINCT h FROM fits WHERE h IS NOT NULL) used
                 JOIN objects o ON o.id=used.h JOIN payloads p ON p.id=o.id ORDER BY o.id LIMIT ?'''
        packets = [packet for sha, packet in db.execute(sql, (count,)) if verify(sha, packet)]
    if len(packets) < 16:
        raise ValueError('Need at least 16 distinct referenced history packets')
    return packets


def verify(sha, packet):
    if digest(packet) != sha:
        raise ValueError('Source digest mismatch')
    return True


def layout(db, grouped):
    db.executescript('''
        CREATE TABLE bindings(addr INTEGER PRIMARY KEY,obj INTEGER NOT NULL);
        CREATE TABLE objects(id INTEGER PRIMARY KEY,hash BLOB NOT NULL UNIQUE,refs INTEGER NOT NULL);
    ''')
    if grouped:
        db.executescript('''
            CREATE TABLE blocks(id INTEGER PRIMARY KEY,data BLOB NOT NULL);
            CREATE TABLE slots(id INTEGER PRIMARY KEY,block INTEGER NOT NULL,off INTEGER NOT NULL);
            CREATE INDEX block_members ON slots(block,off);
        ''')
    else:
        db.execute('CREATE TABLE payloads(id INTEGER PRIMARY KEY,data BLOB NOT NULL)')


class Store:
    def __init__(self, db, codec, grouped):
        self.db = db
        self.codec = codec
        self.grouped = grouped
        self.encoded = 0

    def members(self, block):
        rows = list(self.db.execute('SELECT id,off FROM slots WHERE block=? ORDER BY off',(block,)))
        data, = self.db.execute('SELECT data FROM blocks WHERE id=?',(block,)).fetchone()
        raw = self.codec.expand(data)
        result = []
        for ident, off in rows:
            quality, length = struct.unpack_from('<BI',raw,off)
            field = raw[off+5:off+5+length]
            if len(field) != length or quality not in (0,3,5):
                raise ValueError('Invalid block')
            result.append((ident,quality,field))
        return result

    def write_block(self, block, members):
        self.db.execute('DELETE FROM slots WHERE block=?',(block,))
        if not members:
            self.db.execute('DELETE FROM blocks WHERE id=?',(block,))
            return
        raw = bytearray()
        for ident, quality, field in members:
            self.db.execute('INSERT INTO slots VALUES(?,?,?)',(ident,block,len(raw)))
            raw.extend(struct.pack('<BI',quality,len(field)))
            raw.extend(field)
        encoded = self.codec.encoder.encode(bytes(raw),3)
        self.encoded += len(encoded)
        self.db.execute('INSERT OR REPLACE INTO blocks VALUES(?,?)',(block,encoded))

    def add(self, packet):
        sha = digest(packet)
        row = self.db.execute('SELECT id FROM objects WHERE hash=?',(sha,)).fetchone()
        if row:
            return row[0]
        ident = self.db.execute('INSERT INTO objects(hash,refs) VALUES(?,0)',(sha,)).lastrowid
        if self.grouped:
            last, = self.db.execute('SELECT coalesce(max(id),0) FROM blocks').fetchone()
            size, = self.db.execute('SELECT count(*) FROM slots WHERE block=?',(last,)).fetchone()
            block = last if 0 < size < 16 else last+1
            members = self.members(block) if block == last else []
            self.write_block(block, members+[(ident,*entry(self.codec,packet))])
        else:
            self.db.execute('INSERT INTO payloads VALUES(?,?)',(ident,packet))
            self.encoded += len(packet)
        return ident

    def assign(self, addr, packet):
        row = self.db.execute('SELECT obj FROM bindings WHERE addr=?',(addr,)).fetchone()
        ident = self.add(packet)
        if row == (ident,):
            return
        self.db.execute('INSERT OR REPLACE INTO bindings VALUES(?,?)',(addr,ident))
        self.db.execute('UPDATE objects SET refs=refs+1 WHERE id=?',(ident,))
        if not row:
            return
        old = row[0]
        self.db.execute('UPDATE objects SET refs=refs-1 WHERE id=?',(old,))
        if self.db.execute('SELECT refs FROM objects WHERE id=?',(old,)).fetchone()[0]:
            return
        if self.grouped:
            block, = self.db.execute('SELECT block FROM slots WHERE id=?',(old,)).fetchone()
            self.write_block(block,[r for r in self.members(block) if r[0] != old])
        else:
            self.db.execute('DELETE FROM payloads WHERE id=?',(old,))
        self.db.execute('DELETE FROM objects WHERE id=?',(old,))


def arm(path, grouped, packets, codec):
    timings = {}
    rewritten = {}
    cpu_us = {}
    rng = random.Random(391)
    oracle = {}
    initial = len(packets)//2
    new = (len(packets)-initial)//2
    locations = rng.sample(range(initial),new)
    updates = [('initial', [(i,packets[i]) for i in range(initial)]),
               ('shared', [(initial*3+i,packets[i]) for i in range(0,initial,4)]),
               ('append', [(initial+i,packets[initial+i]) for i in range(new)]),
               ('duplicate', [(i,packets[i]) for i in locations]),
               ('replace', [(i,p) for i,p in zip(locations,packets[initial+new:])])]
    with closing(sqlite3.connect(path)) as db:
        db.execute('PRAGMA auto_vacuum=FULL')
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('PRAGMA synchronous=FULL')
        db.execute('PRAGMA wal_autocheckpoint=0')
        layout(db,grouped)
        store = Store(db,codec,grouped)
        for name, entries in updates:
            store.encoded = 0
            samples = []
            db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            cpu_start = time.process_time_ns()
            for addr, packet in entries:
                start = time.perf_counter_ns()
                with db:
                    store.assign(addr,packet)
                samples.append((time.perf_counter_ns()-start)/1e6)
                oracle[addr] = packet
            cpu_us[name] = (time.process_time_ns()-cpu_start)/(1000*len(entries))
            timings[name] = quant(samples)
            rewritten[name] = dict(count=len(entries),payloadBytesEncoded=store.encoded,
                                   walBytes=Path(str(path)+'-wal').stat().st_size)
        # Interrupt a mutation after its rewrite, before commit; make sure neither old
        # bindings nor the old group offsets are changed by transaction rollback.
        with db:
            db.execute('BEGIN IMMEDIATE')
            store.assign(locations[0], packets[locations[0]])
            db.rollback()
    with closing(sqlite3.connect(path)) as db:
        if db.execute('PRAGMA integrity_check').fetchone() != ('ok',):
            raise ValueError('Integrity check failed')
        counts = db.execute('SELECT id,refs FROM objects ORDER BY id').fetchall()
        if counts != db.execute('SELECT obj,count(*) FROM bindings GROUP BY obj ORDER BY obj').fetchall():
            raise ValueError('Lost a reference or retained an orphan')
        if grouped and db.execute('SELECT count(*) FROM blocks WHERE id NOT IN (SELECT block FROM slots)').fetchone()!=(0,):
            raise ValueError('Stale group')
        ids = dict(db.execute('SELECT addr,obj FROM bindings'))
        if set(oracle)!=set(ids):
            raise ValueError('Binding set changed')
        for addr, packet in oracle.items():
            if read_member(db,codec,ids[addr],grouped)!=packet:
                raise ValueError('Reopened history or original wire changed')
        reads = []
        cpu_start = time.process_time_ns()
        for i in rng.sample(list(ids),min(256,len(ids))):
            start = time.perf_counter_ns()
            packet=read_member(db,codec,ids[i],grouped)
            reads.append((time.perf_counter_ns()-start)/1e6)
            verify(digest(oracle[i]),packet)
        cpu_us['pointRead'] = (time.process_time_ns()-cpu_start)/(1000*len(reads))
        timings['pointRead'] = quant(reads)
    return dict(ms=timings,meanProcessCpuUs=cpu_us,rewritten=rewritten,closedAllocated=allocated(path),bindings=len(oracle),verified=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('source','work','output'):
        p.add_argument('--'+k,required=True,type=Path)
    p.add_argument('--count',type=int,default=1024)
    a=p.parse_args()
    a.work.mkdir(parents=True)
    packets=source_packets(a.source,a.count)
    codec=Codec()
    result=[]
    for rep in range(3):
        for order in ('AB','BA'):
            for label in order:
                path=a.work/f'{rep}-{order}-{label}.db'
                result.append(dict(rep=rep,order=order,grouped=label=='B',
                                   **arm(path,label=='B',packets,codec)))
    a.output.write_text(json.dumps(dict(count=len(packets),sha256=hashlib.sha256(b''.join(map(digest,packets))).hexdigest(),
        boundary='Independent SQLite stores, each publication committed, input packets extracted from original store. Two bindings share every fourth seeded history. All live bindings verified on reopen.',runs=result),indent=2)+'\n')


if __name__=='__main__':
    main()
