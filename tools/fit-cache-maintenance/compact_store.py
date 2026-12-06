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
    if app != 0x53464954 or version not in (1, 2, 3, 4, 5):
        raise ValueError("Unknown fit-cache application or schema")
    if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
        raise ValueError("SQLite quick_check failed")
    return version


def shared_prefix(first, last):
    # The lexicographic extremes have precisely the prefix shared by every non-NULL BLOB.
    if first is None:
        return b""
    lo, hi = 0, min(len(first),len(last))
    while lo < hi:
        step = (lo + hi + 1) // 2
        if first[:step] == last[:step]:
            lo = step
        else:
            hi = step - 1
    return first[:lo]


def build_fit_tables(db,source,target,keep_inline_on_empty=False):
    db.execute("CREATE TEMP VIEW source_fits AS " + source)
    db.execute("""CREATE TABLE new_fits(addr BLOB PRIMARY KEY,k BLOB,fmt INTEGER NOT NULL,p INTEGER NOT NULL,
                  b INTEGER,receipt BLOB,stamp BLOB NOT NULL,h INTEGER) WITHOUT ROWID""")
    if target == 5:
        db.execute("""CREATE TABLE new_templates(id INTEGER PRIMARY KEY,k BLOB NOT NULL UNIQUE,
                      prefix BLOB NOT NULL,refs INTEGER NOT NULL)""")
        groups = """SELECT k,count(*),count(receipt),min(receipt),max(receipt) FROM source_fits
                    WHERE typeof(k)='blob' AND length(k)=32 GROUP BY k
                    HAVING count(*)>1 AND count(receipt)=sum(typeof(receipt)='blob')"""
        for key, rows, receipts, first, last in db.execute(groups):
            prefix = shared_prefix(first,last)
            # Budget the full digest twice (unique index and row), conservative 8-byte
            # references and table/index/record headers. Singles and unprofitable pairs stay inline.
            if rows*(32-8) + receipts*len(prefix) > 112 + len(prefix):
                db.execute("INSERT INTO new_templates(k,prefix,refs) VALUES(?,?,?)",(key,prefix,rows))
        if not db.execute("SELECT 1 FROM new_templates LIMIT 1").fetchone():
            db.execute("DROP TABLE new_templates")
            target = 4
    if target == 5:
        db.execute("""INSERT INTO new_fits SELECT f.addr,coalesce(t.id,f.k),f.fmt,f.p,f.b,
                        CASE WHEN t.id IS NULL OR f.receipt IS NULL THEN f.receipt
                             ELSE coalesce(substr(f.receipt,length(t.prefix)+1),x'') END,f.stamp,f.h
                      FROM source_fits f LEFT JOIN new_templates t ON t.k=f.k ORDER BY f.addr""")
    elif keep_inline_on_empty:
        db.execute("DROP TABLE new_fits")
    else:
        db.execute("INSERT INTO new_fits SELECT * FROM source_fits ORDER BY addr")
    db.execute("DROP VIEW source_fits")
    return target


def repack_templates(db, current, target):
    fits_sql, = db.execute("SELECT sql FROM sqlite_schema WHERE type='table' AND name='fits'").fetchone()
    canonical = "createtablefits(addrblobprimarykey,kblob,fmtintegernotnull,pintegernotnull,binteger,receiptblob,stampblobnotnull,hinteger)withoutrowid"
    if "".join(fits_sql.lower().replace('"','').split()) != canonical:
        raise ValueError("Unknown extended fit table; keep its original layout")
    # Reject ambiguous SQLite storage classes before assigning integer template IDs.
    # Reinterpreting a malformed pre-template integer as an ID could resurrect a bad row.
    valid_keys = "('null','blob','integer')" if current == 5 else "('null','blob')"
    if db.execute(f"SELECT 1 FROM fits WHERE typeof(k) NOT IN {valid_keys} OR typeof(receipt) NOT IN ('null','blob') LIMIT 1").fetchone():
        raise ValueError("Unrecognized stored key or receipt type")
    source = "SELECT * FROM fits"
    if current == 5:
        templates = [r[1] for r in db.execute("PRAGMA table_info(fit_templates)")]
        if templates != ["id", "k", "prefix", "refs"]:
            raise ValueError("Unexpected fit template table")
        # Refuse to expand or retune a dangling/invalid reference. A missing dictionary
        # entry must never be confused with the older NULL-key address convention.
        db.execute("CREATE TEMP TABLE checked_uses(id INTEGER PRIMARY KEY,n INTEGER NOT NULL)")
        db.execute("INSERT INTO checked_uses SELECT k,count(*) FROM fits WHERE typeof(k)='integer' GROUP BY k")
        if (db.execute("""SELECT 1 FROM fit_templates t LEFT JOIN checked_uses u USING(id)
                          WHERE u.n IS NULL OR typeof(t.refs)!='integer' OR t.refs!=u.n OR typeof(t.k)!='blob' OR length(t.k)!=32
                            OR typeof(t.prefix)!='blob' LIMIT 1""").fetchone()
                or db.execute("SELECT 1 FROM checked_uses u LEFT JOIN fit_templates t USING(id) WHERE t.id IS NULL LIMIT 1").fetchone()):
            raise ValueError("Invalid fit template or reference count")
        db.execute("DROP TABLE checked_uses")
        source = """SELECT f.addr,CASE WHEN t.id IS NULL THEN f.k ELSE t.k END AS k,f.fmt,f.p,f.b,
                    CASE WHEN t.id IS NULL OR f.receipt IS NULL THEN f.receipt
                         ELSE CAST(t.prefix||f.receipt AS BLOB) END AS receipt,f.stamp,f.h
                    FROM fits f LEFT JOIN fit_templates t ON t.id=f.k AND typeof(f.k)='integer'"""
    target = build_fit_tables(db,source,target,current != 5)
    if current != 5 and target == 4:
        return target
    db.execute("DROP TABLE fits")
    db.execute("ALTER TABLE new_fits RENAME TO fits")
    if current == 5:
        db.execute("DROP TABLE fit_templates")
    if target == 5:
        db.execute("ALTER TABLE new_templates RENAME TO fit_templates")
    return target


def convert(db, current, layout):
    if layout=="keep":
        return current
    target = {"full": 2, "prefix": 3, "prefix4": 4, "templates": 5}[layout]
    if current==target and target!=5:
        return current
    if current==1:
        raise ValueError("Open this schema-1 cache with its normal writer to upgrade before changing the index")
    tables = {"state", "objects", "payloads", "fits"}
    allowed = tables | ({"object_prefix","object_hash_insert","object_hash_update"} if current>=3 else set())
    if current == 5:
        allowed.add("fit_templates")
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
        if current == 5 or target == 5:
            target = repack_templates(db,current,target)
        same_index = current >= 4 and target >= 4
        if current >= 3 and target >= 3 and not same_index:
            db.execute("DROP TRIGGER object_hash_update")
            db.execute("DROP TRIGGER object_hash_insert")
            db.execute("DROP INDEX object_prefix")
        elif current < 3 or target < 3:
            db.execute(f"CREATE TABLE new_objects(id INTEGER PRIMARY KEY,hash BLOB NOT NULL{constraint},refs INTEGER NOT NULL)")
            db.execute("INSERT INTO new_objects SELECT id,hash,refs FROM objects ORDER BY id")
            db.execute("DROP TABLE objects")
            db.execute("ALTER TABLE new_objects RENAME TO objects")
        if target >= 3 and not same_index:
            width = 4 if target >= 4 else 8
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
    parser.add_argument("--layout", choices=("keep","prefix","prefix4","templates","full"), default="keep",
                        help="prefix uses 8-byte keys (schema 3); prefix4 uses 4-byte keys (schema 4); templates also packs repeated keys/receipt prefixes (schema 5); full restores schema 2")
    args = parser.parse_args()
    print(json.dumps(compact(args.database,args.layout), indent=2))
