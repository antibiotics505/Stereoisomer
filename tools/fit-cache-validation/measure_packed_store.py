"""Measure a separately packed full or prefix-index copy of a closed V2 cache."""
import argparse
from contextlib import closing
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile

from installed_verify import snapshot, stopped_state


def ledger(path):
    state = stopped_state(path)
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1",uri=True)) as db:
        meta = {name:db.execute("PRAGMA "+name).fetchone()[0]
                for name in ("application_id","user_version","page_size","freelist_count")}
        tables={n:dict(pageBytes=size,payloadBytes=data,pageSlack=slack) for n,size,data,slack
                in db.execute("SELECT name,sum(pgsize),sum(payload),sum(unused) FROM dbstat GROUP BY name")}
        condition="hash=?1"
        if meta["user_version"] in (3,4,5):
            width = 4 if meta["user_version"] >= 4 else 8
            condition+=f" AND substr(hash,1,{width})=substr(?1,1,{width})"
        plans=[r[-1] for r in db.execute("EXPLAIN QUERY PLAN SELECT id FROM objects WHERE "+condition,(bytes(32),))]
        if not any("SEARCH" in p for p in plans):
            raise ValueError("Unexpected object-catalogue scan")
    stat=path.stat()
    if stopped_state(path)!=state:
        raise ValueError("Store changed during allocation measurement")
    return dict(fileBytes=stat.st_size,allocatedBytes=stat.st_blocks*512,pages=tables,lookup=plans,**meta)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("source","staging","copy","output"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--layout",choices=("full","prefix","prefix4","templates"),required=True)
    a=p.parse_args()
    source=a.source.resolve(strict=True)
    target=a.copy.absolute()
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists() or any(Path(str(target)+s).exists() for s in ("-wal","-shm","-journal")):
        raise ValueError("Use a new destination file")
    a.staging.mkdir(parents=True,exist_ok=True)
    src=Path(__file__).resolve().parents[1]/"fit-cache-maintenance"/"compact_store.py"
    spec=importlib.util.spec_from_file_location("packed_maintenance",src)
    tool=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    source_state=stopped_state(source)
    before=ledger(source)
    with tempfile.TemporaryDirectory(dir=a.staging) as tmp:
        staging=Path(tmp).resolve()
        snapshot(source,staging)
        with closing(sqlite3.connect(staging/"fits.sqlite3",isolation_level=None)) as db:
            # Dispose this duplicate when finished. Use rollback journaling on staging
            # to avoid keeping a second allocation of the entire DB in its WAL.
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("PRAGMA trusted_schema=OFF")
            version=tool.check_store(db)
            tool.convert(db,version,a.layout)
            db.execute("VACUUM INTO ?",(str(target),))
    if stopped_state(source)!=source_state:
        raise ValueError("Source changed during measurement")
    after=ledger(target)
    a.output.write_text(json.dumps(dict(layout=a.layout,previous=before,candidate=after,
        measurement="Native catalogue DDL on a private stage; SQLite VACUUM INTO a separate measured volume path."),indent=2)+"\n")


if __name__=="__main__":
    main()
