"""Build a new schema-5 capacity fixture from a closed schema-4 source using the maintenance packer.

The application never uses this path. It measures a separately built installation without
making an extra, disposable multi-GB copy of the old fits table. Use compact_store.py for
in-place maintenance and measure that independently.
"""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import time

from installed_verify import stopped_state
from measure_packed_store import ledger

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'fit-cache-maintenance'))
from compact_store import build_fit_tables


def build(source, dest):
    source=source.resolve(strict=True)
    initial=stopped_state(source)
    dest=dest.absolute()
    dest.parent.mkdir(parents=True,exist_ok=True)
    # Refuse to overwrite any installation or reuse a journal.
    if any(Path(str(dest)+s).exists() for s in ('','-journal','-wal','-shm')):
        raise ValueError('Use an empty output path')
    start=time.monotonic()
    with closing(sqlite3.connect(dest,uri=True,isolation_level=None)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA temp_store=FILE')
        db.execute("PRAGMA temp_store_directory='"+str(dest.parent.resolve()).replace("'","''")+"'")
        db.execute('ATTACH ? AS old',(source.as_uri()+'?mode=ro&immutable=1',))
        if (db.execute('PRAGMA old.application_id').fetchone()!=(0x53464954,) or
                db.execute('PRAGMA old.user_version').fetchone()!=(4,)):
            raise ValueError('Use a stopped schema-4 capacity fixture')
        page=db.execute('PRAGMA old.page_size').fetchone()[0]
        mode=db.execute('PRAGMA old.auto_vacuum').fetchone()[0]
        db.execute(f'PRAGMA page_size={page}')
        db.execute(f'PRAGMA auto_vacuum={mode}')
        db.execute('BEGIN')
        for table in ('state','objects','payloads'):
            sql=db.execute('SELECT sql FROM old.sqlite_schema WHERE type=\'table\' AND name=?',(table,)).fetchone()[0]
            db.execute(sql)
            db.execute(f'INSERT INTO {table} SELECT * FROM old.{table} ORDER BY id')
        for name in ('object_prefix','object_hash_insert','object_hash_update'):
            db.execute(db.execute('SELECT sql FROM old.sqlite_schema WHERE name=?',(name,)).fetchone()[0])
        version=build_fit_tables(db,'SELECT * FROM old.fits',5)
        db.execute('ALTER TABLE new_fits RENAME TO fits')
        if version==5:
            db.execute('ALTER TABLE new_templates RENAME TO fit_templates')
        db.execute('PRAGMA application_id=0x53464954')
        db.execute(f'PRAGMA user_version={version}')
        db.execute('COMMIT')
        templates=(db.execute('SELECT count(*),sum(refs),sum(length(prefix)),min(length(prefix)),max(length(prefix)) FROM fit_templates').fetchone()
                   if version==5 else (0,0,0,0,0))
    if initial!=stopped_state(source):
        raise ValueError('Source changed')
    return dict(closure=ledger(dest),templates=templates,elapsedSeconds=time.monotonic()-start,
                construction='Sorted independent copy using the production maintenance packing function; no subsequent VACUUM.')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('source','dest','output'):
        p.add_argument('--'+arg,type=Path,required=True)
    a=p.parse_args()
    a.output.write_text(json.dumps(build(a.source,a.dest),indent=2)+'\n')
