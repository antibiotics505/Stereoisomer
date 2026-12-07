"""Construct a fresh verification copy with another page size; the source is never opened for writing."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

from installed_verify import snapshot, stopped_state

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "fit-cache-maintenance"))
from compact_store import allocated, check_store, convert

PAGE_SIZES = (1024, 2048, 4096)


def resize_private_copy(path, page_size, *, prefix4=False):
    """In-place part of the test, also called by the isolated crash-injection harness."""
    if page_size not in PAGE_SIZES:
        raise ValueError("Unknown comparison arm")
    start = time.monotonic()
    before_allocated = allocated(path)
    before_length = path.stat().st_size
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=rw", uri=True, isolation_level=None, timeout=0)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        cfg = str(path.parent.resolve()).replace("'", "''")
        db.execute("PRAGMA temp_store=FILE")
        db.execute(f"PRAGMA temp_store_directory='{cfg}'")
        temp = db.execute("PRAGMA temp_store_directory").fetchone()
        if not temp or not os.path.samefile(temp[0],path.parent):
            raise ValueError("Could not confine SQLite's temporary files to the fixture")
        db.execute("PRAGMA locking_mode=EXCLUSIVE")
        db.execute("BEGIN EXCLUSIVE")
        db.execute("COMMIT")
        schema = check_store(db)
        previous_size = db.execute("PRAGMA page_size").fetchone()[0]
        db.execute("PRAGMA synchronous=FULL")
        if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
            raise ValueError("The fixture is busy")
        # The write-seed builder starts with the ordinary schema-2 writer.
        # Both A/B arms then use the same public schema-4 representation.
        version = convert(db,schema,"prefix4") if prefix4 else schema
        try:
            if previous_size != page_size:
                if db.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                    raise ValueError("Could not acquire the rollback journal")
                db.execute(f"PRAGMA page_size={page_size}")
            db.execute("VACUUM")
            if db.execute("PRAGMA page_size").fetchone() != (page_size,):
                raise ValueError("Page size did not change")
        finally:
            # A hot-journal recovery may begin with the committed DB in rollback mode.
            if db.execute("PRAGMA journal_mode=WAL").fetchone() != ("wal",):
                raise ValueError("Could not restore the test writer's WAL mode")
        if check_store(db) != version or db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
            raise ValueError("Could not validate the completed fixture")
    return dict(previousSchema=schema, schema=version, previousPageSize=previous_size, pageSize=page_size,
                beforeFileBytes=before_length, afterFileBytes=path.stat().st_size,
                beforeAllocatedBytes=before_allocated, afterAllocatedBytes=allocated(path),
                elapsedSeconds=time.monotonic()-start)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,required=True,help="Stopped synthetic fits.sqlite3")
    parser.add_argument("--output",type=Path,required=True,help="New QA directory on the chosen volume")
    parser.add_argument("--page-size",type=int,choices=PAGE_SIZES,required=True)
    parser.add_argument("--prefix4",action="store_true",help="Build a schema-4 write-test copy from the ordinary writer seed")
    a = parser.parse_args()
    src = a.source.resolve(strict=True)
    if src.name != "fits.sqlite3":
        parser.error("Point --source at the stopped database")
    stopped_state(src)
    folder = a.output.resolve()
    folder.mkdir(parents=True,exist_ok=False)
    install = folder / "ClothingFitCache59"
    install.mkdir()
    snapshot(src,install)
    print(json.dumps(resize_private_copy(install/"fits.sqlite3",a.page_size,prefix4=a.prefix4),indent=2))


if __name__ == "__main__":
    main()
