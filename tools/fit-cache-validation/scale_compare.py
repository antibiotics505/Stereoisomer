"""Stream-verify two closed capacity fixtures made in identical order.

Inputs must have the same logical packet/ID sequence; the physical catalogue or
receipt representation may differ. This intentionally checks stricter invariants than
general semantic comparisons of unrelated player installations.
"""
import argparse
from array import array
from collections import Counter
import hashlib
from itertools import zip_longest
import json
from pathlib import Path
import sqlite3
import struct

from receipt_wire import canonical_receipt


def connect(path):
    path=path.resolve(strict=True)
    wal=Path(str(path)+'-wal')
    if wal.exists() and wal.stat().st_size:
        raise ValueError('Checkpoint and close the capacity fixture first')
    db=sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)
    if db.execute('pragma application_id').fetchone()!=(0x53464954,) or db.execute('pragma user_version').fetchone() not in ((2,),(3,),(4,),(5,)):
        raise ValueError('Expected capacity schema 2 through 5')
    return db


def logical_rows(db):
    if db.execute("PRAGMA user_version").fetchone() != (5,):
        yield from db.execute('SELECT addr,k,fmt,p,b,h,receipt,stamp FROM fits ORDER BY addr')
        return
    # Independent reconstruction of opaque bytes and full reference accounting. No production
    # decoding SQL is used. Only dictionary occurrences are counted, not complete fit bodies.
    templates = {i:(key,prefix,refs) for i,key,prefix,refs in db.execute('SELECT id,k,prefix,refs FROM fit_templates')}
    used = Counter()
    for address,key,fmt,p,b,h,receipt,stamp in db.execute('SELECT addr,k,fmt,p,b,h,receipt,stamp FROM fits ORDER BY addr'):
        if isinstance(key,int):
            ident = key
            key,prefix,_ = templates[ident]
            used[ident] += 1
            if receipt is not None:
                receipt = prefix + receipt
        yield address,key,fmt,p,b,h,receipt,stamp
    if len(used) != len(templates) or any(refs != used[i] for i,(_,_,refs) in templates.items()):
        raise ValueError('Fit template reference count differs from stored edges')


def compare(old_path, new_path):
    old,new=connect(old_path),connect(new_path)
    try:
        if old.execute('select * from state').fetchall()!=new.execute('select * from state').fetchall():
            raise ValueError('Epoch or menu history changed')
        epoch=old.execute('select epoch from state where id=1').fetchone()[0]
        exact_objects=0
        n,maximum=old.execute('select count(*),coalesce(max(id),0) from objects').fetchone()
        if maximum>2*n+65536:raise ValueError('Unexpected sparse object IDs in this generated fixture')
        hashes=[None]*(maximum+1)
        expected_refs=array('q',[0])*(maximum+1)
        # Only distinct packet bodies are read; a 10-million-row highly shared
        # fixture thus consults a few thousand object digests during the row scan.
        objects='select id,hash,refs,data from objects join payloads using(id) order by id'
        for a,b in zip_longest(old.execute(objects),new.execute(objects)):
            if a!=b or a is None or hashlib.sha256(a[3]).digest()!=a[1] or a[2]<=0:
                raise ValueError('Object sequence, bytes, digest or positive refcount differs')
            oid,checksum,refs,_=a
            if oid<1:raise ValueError('Invalid physical object ID')
            hashes[oid]=checksum;expected_refs[oid]=refs;exact_objects+=1
        for db in (old,new):
            if db.execute('select (select count(*) from objects),(select count(*) from payloads)').fetchone()!=(exact_objects,exact_objects):
                raise ValueError('Orphaned object or payload')
        ref_tally=array('q',[0])*(maximum+1)
        logical=hashlib.sha256()
        count=0;sizes=[0,0]
        header={}
        for a,b in zip_longest(logical_rows(old),logical_rows(new)):
            if a is None or b is None:raise ValueError('Number of fit records differs')
            if a[:6]!=b[:6]:
                fields=('address','input key','format','result reference','basis reference','history reference')
                changed=[name for name,x,y in zip(fields,a,b) if x!=y]
                raise ValueError(f"Sorted row {count+1} differs in {', '.join(changed)}")
            address,key,fmt,p,basis,h=a[:6]
            if h is None or key is None or a[6] is None or b[6] is None:
                raise ValueError('Capacity fixture has a missing key, receipt or history')
            old_receipt=a[6] if a[6][0]<=1 else canonical_receipt(a[6])
            new_receipt=b[6] if b[6][0]<=1 else canonical_receipt(b[6])
            if old_receipt!=new_receipt:raise ValueError('Logical receipt changed')
            flags=(fmt,basis is not None)
            if flags not in header:header[flags]=struct.pack('<iqBB',fmt,epoch,basis is not None,3)
            prefix=header[flags]+address+key+hashes[p]+(hashes[basis] if basis is not None else b'')+hashes[h]
            for i,row in enumerate((a,b)):
                if hashlib.sha256(prefix+row[6]).digest()!=row[7]:raise ValueError('Row authentication failed')
                sizes[i]+=len(row[6])
            ref_tally[p]+=1;ref_tally[h]+=1
            if basis is not None:ref_tally[basis]+=1
            # Same canonical input fingerprint used by installed_ledger.py.
            for item in (address,key,struct.pack('<i',fmt),old_receipt):
                logical.update(struct.pack('<i',len(item)));logical.update(item)
            count+=1
        if expected_refs!=ref_tally:raise ValueError('Stored reference count differs from live edges')
        return dict(records=count,verifiedObjects=exact_objects,allPacketBytesEqual=True,
                    allReceiptFieldsEqual=True,allRowStampsVerified=True,allReferenceCountsExact=True,
                    menuStateEqual=True,receiptBytes=sizes,logicalSlotFingerprint=logical.hexdigest())
    finally:
        old.close();new.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('old','new','output'):parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--old-report',type=Path)
    parser.add_argument('--new-report',type=Path)
    a=parser.parse_args()
    if bool(a.old_report)!=bool(a.new_report):parser.error('Supply both tier reports or neither')
    provenance={}
    if a.old_report:
        old,new=(json.loads(f.read_text()).get('metadata',{}) for f in (a.old_report,a.new_report))
        if not old.get('manifest_sha256') or old['manifest_sha256']!=new.get('manifest_sha256'):
            raise ValueError('A matched fixture requires the same recorded source manifest digest')
        provenance['sourceManifestSha256']=old['manifest_sha256']
    a.output.write_text(json.dumps({**provenance,**compare(a.old,a.new)},indent=2)+'\n')


if __name__=='__main__':main()
