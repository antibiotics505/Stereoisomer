"""Pack the B-trees of a stopped mod-local fit cache with SQLite's atomic VACUUM."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import time


def allocated(path):
    stat = path.stat()
    return stat.st_blocks * 512 if hasattr(stat, "st_blocks") else None


def check_store(db):
    app = db.execute("PRAGMA application_id").fetchone()[0]
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if app != 0x53464954 or version not in (1, 2, 3, 4):
        raise ValueError("Unknown fit-cache application or schema")
    if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
        raise ValueError("SQLite quick_check failed")
    return version


def convert(db, current, layout):
    if layout=="keep":
        return current
    target = {"full": 2, "prefix": 3, "prefix4": 4}[layout]
    if current==target:
        return current
    if current==1:
        raise ValueError("Open this schema-1 cache with its normal writer to upgrade before changing the index")
    tables = {"state", "objects", "payloads", "fits"}
    allowed = tables | ({"object_prefix","object_hash_insert","object_hash_update"} if current>=3 else set())
    found = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*'")}
    cols = [r[1:6] for r in db.execute("PRAGMA table_info(objects)")]
    if found!=allowed or cols!=[("id","INTEGER",0,None,1),("hash","BLOB",1,None,0),("refs","INTEGER",1,None,0)]:
        raise ValueError("Unknown extended catalogue; keep its existing layout")
    if current == 2:
        indexes = db.execute("PRAGMA index_list(objects)").fetchall()
        if (len(indexes) != 1 or indexes[0][2] != 1 or not indexes[0][3] == "u"
                or db.execute("SELECT name FROM pragma_index_info(?)",(indexes[0][1],)).fetchall() != [("hash",)]):
            raise ValueError("Expected a complete unique checksum index")
    # The switch is one ordinary SQLite transaction. No half-built membership index
    # or ambiguous schema marker survives rollback, interruption or an ENOSPC failure.
    constraint = " UNIQUE" if target==2 else ""
    db.execute("BEGIN EXCLUSIVE")
    try:
        if current >= 3 and target >= 3:
            db.execute("DROP TRIGGER object_hash_update")
            db.execute("DROP TRIGGER object_hash_insert")
            db.execute("DROP INDEX object_prefix")
        else:
            db.execute(f"CREATE TABLE new_objects(id INTEGER PRIMARY KEY,hash BLOB NOT NULL{constraint},refs INTEGER NOT NULL)")
            db.execute("INSERT INTO new_objects SELECT id,hash,refs FROM objects ORDER BY id")
            db.execute("DROP TABLE objects")
            db.execute("ALTER TABLE new_objects RENAME TO objects")
        if target >= 3:
            width = 4 if target == 4 else 8
            db.execute(f"CREATE INDEX object_prefix ON objects(substr(hash,1,{width}))")
            for event, name, exclude in (("INSERT","insert",""), ("UPDATE OF hash","update","AND id!=OLD.id")):
                db.execute(f"""CREATE TRIGGER object_hash_{name} BEFORE {event} ON objects
                    WHEN EXISTS (SELECT 1 FROM objects INDEXED BY object_prefix
                        WHERE substr(hash,1,{width})=substr(NEW.hash,1,{width}) AND hash=NEW.hash {exclude})
                    BEGIN SELECT RAISE(ABORT,'duplicate fit object digest'); END""")
        db.execute(f"PRAGMA user_version={target}")
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.rollback()
        raise
    return target


def compact(path,layout="keep"):
    path = path.absolute()
    if (path.is_symlink() or path.parent.is_symlink() or not path.is_file()
            or path.name != "fits.sqlite3"):
        raise ValueError("Select the installation's existing fits.sqlite3")
    for suffix in ("-wal", "-shm", "-journal"):
        if Path(str(path) + suffix).is_symlink():
            raise ValueError("Unexpected linked SQLite sidecar")
    # This standalone process has its own SQLite temporary-file directory.
    # SQLite creates and retires VACUUM's private scratch file inside the mod.
    folder = str(path.parent.resolve()).replace("'", "''")
    started = time.monotonic()
    db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, isolation_level=None, timeout=0)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA temp_store=FILE")
        db.execute(f"PRAGMA temp_store_directory='{folder}'")
        location = db.execute("PRAGMA temp_store_directory").fetchone()
        if not location or not os.path.samefile(location[0], path.parent):
            raise ValueError("This SQLite build cannot place temporary files beside the store")
        # Acquire exclusive ownership before inspecting the source. Keep it until close.
        db.execute("PRAGMA locking_mode=EXCLUSIVE")
        db.execute("BEGIN EXCLUSIVE")
        db.execute("COMMIT")
        version = check_store(db)
        db.execute("PRAGMA synchronous=FULL")
        if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] != 0:
            raise ValueError("Stop the game before compaction")
        before = path.stat().st_size
        before_alloc = allocated(path)
        original_version = version
        version = convert(db,version,layout)
        db.execute("VACUUM")
        if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] != 0:
            raise ValueError("The compacted WAL has not checkpointed")
        if check_store(db) != version:
            raise ValueError("Unexpected version after compaction")
    finally:
        db.close()
    return dict(previousSchema=original_version, schema=version, beforeFileBytes=before, afterFileBytes=path.stat().st_size,
                beforeAllocatedBytes=before_alloc, afterAllocatedBytes=allocated(path),
                elapsedSeconds=time.monotonic()-started)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--layout", choices=("keep","prefix","prefix4","full"), default="keep",
                        help="prefix uses 8-byte keys (schema 3); prefix4 uses 4-byte keys (schema 4); full restores schema 2")
    args = parser.parse_args()
    print(json.dumps(compact(args.database,args.layout), indent=2))
