"""Write a verified, offline copy of a stopped provider DB readable by the 54a4a6d caller."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import struct
import subprocess
import tempfile

import installed_verify
import metadata_replay
from receipt_wire import canonical_receipt
from storage_corpus import pinned_args


def convert(copy):
    count = 0
    after = b""
    with sqlite3.connect(copy) as db:
        epoch, = db.execute("SELECT epoch FROM state WHERE id=1").fetchone()
        while True:
            # Finish reading a page before updating its rows. The destination remains
            # private until all pages have been verified with the preceding provider.
            rows = db.execute("""SELECT f.addr,f.k,f.fmt,p.hash,b.hash,h.hash,f.receipt,f.stamp
                FROM fits f LEFT JOIN objects p ON f.p=p.id LEFT JOIN objects b ON f.b=b.id
                LEFT JOIN objects h ON f.h=h.id WHERE f.addr>? AND f.receipt IS NOT NULL
                ORDER BY f.addr LIMIT 512""",(after,)).fetchall()
            if not rows:
                break
            for addr,key,fmt,body,basis,history,receipt,stamp in rows:
                if receipt and receipt[0]<=1:
                    continue
                old = canonical_receipt(receipt)
                if len(addr)!=33 or addr[0]!=1 or key is None or len(key)!=32 or body is None or len(body)!=32:
                    raise ValueError("Invalid compact provider row")
                header = struct.pack("<iqBB",fmt,epoch,basis is not None,1 | (2 if history is not None else 0))
                prefix = header+addr+key+body+(basis or b"")+(history or b"")
                if hashlib.sha256(prefix+receipt).digest()!=stamp:
                    raise ValueError("Original receipt failed authentication")
                changed = db.execute("UPDATE fits SET receipt=?,stamp=? WHERE addr=? AND stamp=?",
                                     (old,hashlib.sha256(prefix+old).digest(),addr,stamp))
                if changed.rowcount!=1:
                    raise ValueError("Receipt update lost its original row")
                count+=1
            db.commit()
            after=rows[-1][0]
        if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
            raise ValueError("Destination checkpoint failed")
    db.close()
    return count


def verify(dotnet,exe,directory):
    output=subprocess.check_output([dotnet,exe,directory],text=True)
    proof=json.loads(output)
    if not proof["verified"]:
        raise ValueError("Production reader rejected the database copy")
    return proof


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("core","caller","source","output"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--dotnet",default="dotnet")
    a=p.parse_args()
    source=a.source.resolve(strict=True)
    if a.output.exists():
        p.error("Choose a new output filename")
    with tempfile.TemporaryDirectory(dir=a.output.parent) as folder:
        root=Path(folder)
        new_build,old_build=root/"new",root/"old"
        new_build.mkdir();old_build.mkdir()
        previous=pinned_args(a,root,metadata_replay.CORE,metadata_replay.CALLER)
        current=installed_verify.executable(a,new_build)
        old=installed_verify.executable(previous,old_build)
        dest=root/"copy"
        dest.mkdir()
        installed_verify.snapshot(source,dest)
        path=dest/"fits.sqlite3"
        before=verify(a.dotnet,current,dest)
        converted=convert(path)
        after=verify(a.dotnet,old,dest)
        if before!=after:
            raise ValueError("Old reader produced different verified geometry, receipts or history")
        installed_verify.stopped_state(path)
        # No overwrite, including if a second export finished while this one ran.
        os.link(path,a.output)
        print(json.dumps(dict(convertedReceipts=converted,previousReader=after)))


if __name__=="__main__":
    main()
