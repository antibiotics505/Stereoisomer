"""Authenticate a single closed, dense-ID, changing-history capacity fixture without another copy."""
import argparse
from array import array
from contextlib import closing
import hashlib
import json
from pathlib import Path
import struct
import time

from scale_compare import connect


def audit(path):
    started = time.monotonic()
    with closing(connect(path)) as db:
        objects, end = db.execute('SELECT count(*),max(id) FROM objects').fetchone()
        if not objects or end < objects or end > 2*objects+65536:
            raise ValueError('This verifier expects the dense ID range of the capacity generator')
        # Compact fixed-width buffers allow a streaming scan of large ext4 fixtures.
        hashes = bytearray((end+1)*32)
        remaining = array('q',[0])*(end+1)
        histories = bytearray(end+1)
        catalogue = hashlib.sha256()
        authenticated_rows = hashlib.sha256()
        seen = 0
        for ident, sha, refs, data in db.execute('SELECT id,hash,refs,data FROM objects JOIN payloads USING(id) ORDER BY id'):
            if ident<=0 or refs<=0 or hashlib.sha256(data).digest()!=sha:
                raise ValueError('Invalid stored packet or reference count')
            hashes[32*ident:32*(ident+1)] = sha
            remaining[ident] = refs
            catalogue.update(struct.pack("<qq",ident,refs))
            catalogue.update(sha)
            seen += 1
        if seen!=objects or seen!=db.execute('SELECT count(*) FROM payloads').fetchone()[0]:
            raise ValueError('Orphaned packet or catalogue entry')
        epoch, recent, check = db.execute('SELECT epoch,recent,recent_hash FROM state WHERE id=1').fetchone()
        if recent is None or hashlib.sha256(recent).digest()!=check:
            raise ValueError('Recent menu snapshot mismatch')
        rows = 0
        for addr,key,fmt,p,b,h,receipt,stamp in db.execute('SELECT addr,k,fmt,p,b,h,receipt,stamp FROM fits ORDER BY addr'):
            auth=hashlib.sha256(struct.pack('<iqBB',fmt,epoch,b is not None,3))
            auth.update(addr)
            auth.update(key)
            for ident in (p,b,h):
                if ident is not None:
                    if not 0<ident<=end or remaining[ident]<=0:
                        raise ValueError('Invalid packet reference')
                    remaining[ident]-=1
                    auth.update(hashes[32*ident:32*(ident+1)])
            auth.update(receipt)
            if auth.digest()!=stamp:
                raise ValueError('Row authentication failed')
            authenticated_rows.update(addr)
            authenticated_rows.update(stamp)
            histories[h]=1
            rows+=1
        if any(remaining):
            raise ValueError('Retained unreferenced packet')
    return dict(rows=rows,objects=seen,distinctReferencedHistories=sum(histories),
                packetHashes=True,rowStamps=True,exactReferences=True,menuDigest=True,
                catalogueSha256=catalogue.hexdigest(),rowsSha256=authenticated_rows.hexdigest(),
                fileBytes=path.stat().st_size,allocatedBytes=path.stat().st_blocks*512,
                elapsedSeconds=time.monotonic()-started)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--store',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    args.output.write_text(json.dumps(audit(args.store),indent=2)+'\n')
