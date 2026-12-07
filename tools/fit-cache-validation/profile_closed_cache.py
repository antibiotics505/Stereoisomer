"""Report only aggregate fit-key reuse from a stopped local QA copy. Prints no paths, keys or outfits."""
import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
import re
import stat
from pathlib import Path
import sqlite3
import struct
import tempfile


def prefix_length(a,b):
    if a is None:return 0
    return next((i for i,(x,y) in enumerate(zip(a,b)) if x!=y),min(len(a),len(b)))


def collect(groups, linked, layout):
    total=distinct=repeated=eligible=weighted=0
    histogram=Counter()
    for n,linkable,prefix,receipts in groups:
        total+=n;distinct+=1
        if n>1:repeated+=n
        if linkable:
            eligible+=linkable;weighted+=receipts*prefix
            if receipts:histogram[prefix]+=receipts
            if linkable>receipts:histogram[0]+=linkable-receipts
    rate=lambda number: number/total if total else None
    sqlite=linked is not None
    return dict(layout=layout,rows=total,distinctFullKeys=distinct,
                excessRepeatFraction=rate(total-distinct),rowsWithNonUniqueKeyFraction=rate(repeated),
                templateEligibleFraction=rate(eligible) if sqlite else None,
                physicallyLinkedRows=linked,physicallyLinkedFraction=rate(linked) if sqlite else None,
                eligiblePrefixBytesPerLinkedRow=weighted/eligible if eligible else None,
                eligiblePrefixLengthByRows=dict(sorted(histogram.items())) if sqlite else None)


def sqlite_profile(path):
    def state():
        if any(p.exists() and p.stat().st_size for p in [Path(str(path)+s) for s in ("-wal","-journal")]):
            raise ValueError("Use a closed, checkpointed copy")
        s=path.stat()
        return s.st_size,s.st_mtime_ns
    before=state()
    # Only scan a stopped copy. All disk-backed GROUP BY scratch is scoped to that copy's directory.
    with tempfile.TemporaryDirectory(dir=path.parent,prefix=".fit-profile-") as stage, closing(
            sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1",uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA temp_store=FILE")
        db.execute("PRAGMA temp_store_directory='"+stage.replace("'","''")+"'")
        if db.execute("PRAGMA temp_store_directory").fetchone()!=(stage,):
            raise RuntimeError("SQLite cannot confine sorting to the QA copy")
        db.execute("PRAGMA query_only=ON")
        ver,=db.execute("pragma user_version").fetchone()
        if db.execute("pragma application_id").fetchone()!=(0x53464954,) or ver not in (2,3,4,5):
            raise ValueError("Unsupported SQLite cache")
        # The normal provider omits k for an unscoped write. Its full key is
        # the 32 bytes after the address tag. Those rows do participate in
        # population reuse but the offline compactor never templates a NULL k.
        template_case = ""
        receipt_expr = "f.receipt"
        join = ""
        linked = 0
        if ver == 5:
            join = "LEFT JOIN fit_templates t ON typeof(f.k)='integer' AND f.k=t.id"
            template_case = """WHEN typeof(f.k)='integer' AND substr(f.addr,1,1)=x'01'
                     AND typeof(t.k)='blob' AND length(t.k)=32 AND typeof(t.prefix)='blob' THEN t.k"""
            receipt_expr = """CASE WHEN typeof(f.k)='integer' AND f.receipt IS NOT NULL
                     THEN CAST(t.prefix || f.receipt AS BLOB) ELSE f.receipt END"""
            linked,=db.execute("SELECT count(*) FROM fits WHERE typeof(k)='integer'").fetchone()
        query = f"""
            SELECT full_key, count(*), sum(linkable), count(receipt), min(receipt), max(receipt),
                   min(valid_receipt)
            FROM (
                SELECT CASE
                    WHEN typeof(f.addr)!='blob' OR length(f.addr)!=33 OR
                        substr(f.addr,1,1) NOT IN (x'00',x'01') THEN NULL
                    WHEN f.k IS NULL AND substr(f.addr,1,1)=x'00' THEN substr(f.addr,2)
                    WHEN typeof(f.k)='blob' AND length(f.k)=32 THEN f.k
                    {template_case} END AS full_key,
                    f.k IS NOT NULL AS linkable,
                    CASE WHEN f.k IS NOT NULL THEN {receipt_expr} END AS receipt,
                    typeof(f.receipt) IN ('blob','null') AS valid_receipt
                FROM fits f {join}
            ) GROUP BY full_key"""
        def groups():
            for key,total,slots,receipts,first,last,valid in db.execute(query):
                if not isinstance(key,bytes) or len(key)!=32:
                    raise ValueError("Unsupported address or unresolved full key")
                if not valid:
                    raise ValueError("Unsupported receipt storage class")
                length=prefix_length(first,last)
                # The maintenance query groups only rows with a full stored key.
                possible=slots>1 and slots*24+receipts*length>112+length
                yield total,slots if possible else 0,length,receipts
        result=collect(groups(),linked,"sqlite-"+str(ver))
    if state()!=before:raise ValueError("Source changed during profile")
    return result


def uat_profile(root):
    if (root/"fits.sqlite3").exists():raise ValueError("For SQLite, pass the closed database file")
    epochfile=root/"epoch"
    epoch=int(epochfile.read_text()) if epochfile.exists() else 0
    counts=Counter()
    skipped=0
    found=False
    for p in root.glob("*.fit"):
        # UAT FitStore.Entries rejects copies and unrelated files even if a
        # copied payload has a valid digest. A bare filename addresses its key.
        if not re.fullmatch(r"(?:ref-)?[0-9A-F]{64}", p.stem):
            continue
        attrs=p.lstat()
        if p.is_symlink() or getattr(attrs,"st_file_attributes",0)&stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Use a plain QA copy")
        if not stat.S_ISREG(attrs.st_mode):
            continue
        found=True
        if not 32<=attrs.st_size<=4*1024*1024:  # FitDiskStorage.ValidDigest in UAT.
            skipped+=1;continue
        with p.open("rb") as f:
            stamp=f.read(32)
            if hashlib.file_digest(f,"sha256").digest()!=stamp:
                skipped+=1;continue
            f.seek(32)
            header=f.read(13);key=f.read(64)
            if len(header)!=13 or len(key)!=64:
                skipped+=1;continue
            fmt,stored,size=struct.unpack("<iqB",header)
            if fmt not in (5,15) or stored!=epoch or size!=64 or any(c not in b"0123456789ABCDEF" for c in key):
                skipped+=1;continue
            if not p.stem.startswith("ref-") and key!=p.stem.encode("ascii"):
                skipped+=1;continue
            counts[key]+=1
    if not found:raise ValueError("No UAT fit files in this directory")
    result=collect(((n,0,0,0) for n in counts.values()),None,"UAT-files")
    result["excludedDigestVersionEpochOrKey"]=skipped
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("closed_copy",type=Path)
    args=p.parse_args()
    path=args.closed_copy.resolve(strict=True)
    print(json.dumps(uat_profile(path) if path.is_dir() else sqlite_profile(path),indent=2))


if __name__=="__main__":
    main()
