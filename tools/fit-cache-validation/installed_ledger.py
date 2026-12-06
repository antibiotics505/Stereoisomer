"""Aggregate stopped, installation-local V2 stores. Output contains no names, meshes or individual keys."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import struct

from inspect_store import allocated_bytes
from receipt_wire import canonical_receipt


def outfit_fields(receipt, garments_only=False):
    """Return the two length-prefixed .NET strings identifying a cached outfit."""
    if receipt is None or len(receipt) < 34 or receipt[0] > 5:
        return None
    if receipt[0]>1:
        try:receipt=canonical_receipt(receipt)
        except ValueError:return None
    at = 33
    for _ in range(2):
        start = at
        n = 0
        for shift in range(0, 35, 7):
            if at >= len(receipt):
                return None
            b = receipt[at]
            at += 1
            n |= (b & 127) << shift
            if b < 128:
                break
        else:
            return None
        if n < 1 or at + n > len(receipt):
            return None
        at += n
    return receipt[start if garments_only else 33:at]


def ledger(label, filename):
    path = Path(filename).resolve(strict=True)
    if any(Path(str(path)+suffix).exists() for suffix in ('-wal','-shm','-journal')):
        raise ValueError('Close the game and use a clean, quiescent snapshot for '+label)
    db = sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)
    with db:
        if db.execute('pragma application_id').fetchone()[0] != 0x53464954 or db.execute('pragma user_version').fetchone()[0] != 2:
            raise ValueError('The ledger requires a recognized fit schema 2 store')
        db.create_function('outfit_fields',1,outfit_fields,deterministic=True)
        db.create_function('garments_only',1,lambda receipt: outfit_fields(receipt,True),deterministic=True)
        rows,outfits,garments,unidentified = db.execute('select count(*),count(distinct outfit_fields(receipt)),'
            'count(distinct garments_only(receipt)),count(*)-count(outfit_fields(receipt)) from fits').fetchone()
        role_sql = """with uses as (
            select p id,1 body,0 basis,0 history,count(*) n from fits group by p union all
            select b,0,1,0,count(*) from fits where b is not null group by b union all
            select h,0,0,1,count(*) from fits where h is not null group by h),
            totals as (select id,max(body) p,max(basis) b,max(history) h,sum(n) n from uses group by id)
            select p,b,h,count(*),sum(length(data)),sum(n*length(data))
            from totals join payloads using(id) group by p,b,h"""
        roles = {}
        for p,b,h,count,once,flat in db.execute(role_sql):
            name = '+'.join(n for n,v in (('geometry',p),('basis',b),('history',h)) if v)
            roles[name] = dict(objects=count,unique_bytes=once,referenced_bytes=flat)
        names=('addr','k','receipt','stamp')
        fields=dict(zip(names,db.execute('select '+','.join('coalesce(sum(length('+n+')),0)' for n in names)+' from fits').fetchone()))
        pagesize=db.execute('pragma page_size').fetchone()[0]
        try:
            pages={name:dict(bytes=size,unused=free) for name,size,free in
                   db.execute('select name,sum(pgsize),sum(unused) from dbstat group by name')}
        except sqlite3.OperationalError as e:
            if 'no such table: dbstat' not in str(e):
                raise
            pages=None  # Some Windows Python SQLite builds omit SQLITE_ENABLE_DBSTAT_VTAB.
        slots=hashlib.sha256()
        opaque=0
        for address,key,fmt,receipt in db.execute('select addr,k,fmt,receipt from fits order by addr'):
            # Preserve the original semantic fingerprint across the compact physical
            # representation. Unknown/custom records contribute their original bytes.
            if receipt and receipt[0]>1:
                try:receipt=canonical_receipt(receipt)
                except ValueError:opaque+=1
            for field in (address,key,struct.pack('<i',fmt),receipt):
                slots.update(struct.pack('<i',len(field) if field is not None else -1))
                if field is not None:
                    slots.update(field)
        freelist=db.execute('pragma freelist_count').fetchone()[0]*pagesize
    db.close()
    stat=path.stat()
    allocated=allocated_bytes(path,stat)
    return dict(label=label,records=rows,unique_receipted_outfits=outfits,unique_ordered_garment_lists=garments,unidentified_records=unidentified,
                file_bytes=stat.st_size,allocated_bytes=allocated,
                allocated_bytes_per_receipted_outfit=allocated/outfits if outfits and allocated is not None else None,
                geometry_basis_history=roles,fit_column_bytes=fields,page_size=pagesize,
                page_layout=pages,freelist_bytes=freelist,unexpanded_custom_receipts=opaque,
                slot_key_format_receipt_sha256=slots.hexdigest())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--store',action='append',required=True,metavar='LABEL=PATH',
                   help='Use separate measured installs or controlled cohorts; a label is supplied by the operator.')
    a=p.parse_args()
    results=[]
    for entry in a.store:
        label,equals,path=entry.partition('=')
        if not label or not equals or not path:
            p.error('Expected a label and a path to a stopped fits.sqlite3')
        results.append(ledger(label,path))
    print(json.dumps(results,indent=2))


if __name__=='__main__':
    main()
