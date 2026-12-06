"""Measure candidate SQLite membership indexes on a stopped V2 object catalogue.

Only the catalogue and index are materialized. Object IDs, complete SHA-256 values and
reference counts are copied exactly. No runtime database is migrated or modified.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile

from inspect_store import allocated_bytes
from installed_verify import stopped_state


def lookup(width):
    if not width:
        return "hash=?1"
    return f"substr(hash,1,{width})=substr(?1,1,{width}) AND hash=?1"


def measure(source, work, width):
    path = work / f"index-{width}.sqlite3"
    with sqlite3.connect(path,uri=True) as db:
        db.execute("PRAGMA page_size=4096")
        db.execute("PRAGMA auto_vacuum=FULL")
        db.execute("PRAGMA temp_store=FILE")
        full_constraint = "" if width else " UNIQUE"
        db.execute(f"CREATE TABLE objects(id INTEGER PRIMARY KEY,hash BLOB NOT NULL{full_constraint},refs INTEGER NOT NULL)")
        if width:
            db.execute(f"CREATE INDEX membership ON objects(substr(hash,1,{width}))")
        db.execute("ATTACH DATABASE ? AS src", (source,))
        db.execute("INSERT INTO objects SELECT id, hash, refs FROM src.objects ORDER BY id")
        db.commit()
        pages = {name: dict(bytes=b, unused_bytes=u) for name,b,u in db.execute(
            "SELECT name,sum(pgsize),sum(unused) FROM dbstat GROUP BY name")}
        where = lookup(width)
        query = f"SELECT id FROM objects WHERE {where}"
        plan = [r[-1] for r in db.execute("EXPLAIN QUERY PLAN "+query,(bytes(32),))]
        if not any("INDEX" in step for step in plan):
            raise ValueError(plan)
        # Verify every original identity. This catches coarse-prefix matches even when
        # the reader returns a plausible object ID, e.g. on a four-byte collision.
        observed = db.execute("SELECT count(*),sum(o.refs),sum(o.hash!=s.hash) "
            "FROM src.objects s JOIN objects o ON " +
            ((f"substr(o.hash,1,{width})=substr(s.hash,1,{width}) AND ") if width else "") +
            "o.hash=s.hash AND o.id=s.id").fetchone()
        expected = db.execute("SELECT count(*),sum(refs),0 FROM src.objects").fetchone()
        if expected != observed:
            raise ValueError((expected,observed))
        clashing = 0
        if width:
            clashing = db.execute(f"SELECT coalesce(sum(c-1),0) FROM (SELECT count(*) c "
                f"FROM objects GROUP BY substr(hash,1,{width}) HAVING count(*)>1)").fetchone()[0]
        n = expected[0]
        disk = allocated_bytes(path,path.stat())
        # An old writer still uses the unqualified hash predicate. A full scan here
        # is a material compatibility cost even when the new path is collision-safe.
        old_plan = [r[-1] for r in db.execute(
            "EXPLAIN QUERY PLAN SELECT id FROM objects WHERE hash=?", (bytes(32),))]
        # A forced collision and same-prefix miss, even when a tiny sample has no
        # naturally colliding prefixes. Roll back the two verification rows.
        db.execute("BEGIN")
        prefix = hashlib.sha256(b"fit cache collision control").digest()[:8]
        probes = [prefix+bytes([k])*24 for k in (1,2,3)]
        for k, h in enumerate(probes[:2]):
            db.execute("INSERT INTO objects VALUES(?,?,1)",(-2+k,h))
        if [db.execute(query,(h,)).fetchone() for h in probes] != [(-2,),(-1,),None]:
            raise ValueError("Exact digest verification failed")
        db.rollback()
    db.close()
    path.unlink()
    return dict(objects=n, refs=expected[1], allocated_bytes=disk, bytes_per_object=disk/n,
                pages=pages, excess_prefix_collisions=clashing, indexed_lookup=plan,
                old_writer_lookup=old_plan, identical_catalogue=True, collision_control=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--store",type=Path,required=True)
    p.add_argument("--work",type=Path,required=True,help="Directory on the volume to measure")
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    path=args.store.resolve(strict=True)
    before=stopped_state(path)
    source=path.as_uri()+"?mode=ro&immutable=1"
    args.work.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.work) as folder:
        data={str(width):measure(source,Path(folder),width) for width in (0,8,4)}
    if stopped_state(path)!=before:
        raise ValueError("Source changed during comparison")
    data["note"]="Allocated catalogue and index only. Prefix alternatives keep full hashes for equality; original binaries lack the prefix probe."
    args.output.write_text(json.dumps(data,indent=2)+"\n")


if __name__=="__main__":
    main()
