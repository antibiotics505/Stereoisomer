"""Independent per-object, per-edge and signature audit of a reuse_interval capacity arm."""
import argparse
from array import array
from contextlib import closing
import hashlib
from itertools import zip_longest
import json
from pathlib import Path
import struct
import time

from scale_compare import connect, logical_rows


def audit(source, candidate, families_file, keyed, prefixes):
    started=time.monotonic()
    meta=json.loads(families_file.read_text());keys=[bytes.fromhex(row['key']) for row in meta]
    keys.sort(key=lambda k:hashlib.sha256(b'r10 family selection '+k).digest())
    families=keys[:round(len(keys)*keyed/100)];families.sort(key=lambda k:hashlib.sha256(b'r10 prefix selection '+k).digest())
    original_prefix=set(families[:round(len(families)*prefixes/100)]);families=set(families)
    keymask=int.from_bytes(b'\xa5'*32,'big');sigmask=int.from_bytes(b'\x3c'*32,'big')
    with closing(connect(source)) as base, closing(connect(candidate)) as out:
        state=base.execute('SELECT * FROM state').fetchall()
        if state!=out.execute('SELECT * FROM state').fetchall() or len(state)!=1:raise ValueError('Menu or epoch differs')
        epoch=state[0][1]
        if hashlib.sha256(state[0][2]).digest()!=state[0][3]:raise ValueError('Invalid menu snapshot')
        count,end=out.execute('SELECT count(*),max(id) FROM objects').fetchone()
        if not 0<count<=end<=2*count+65536:raise ValueError('Expected dense generated object catalogue')
        hashes=bytearray((end+1)*32);refs=array('q',[0])*(end+1);histories=bytearray(end+1)
        cat=hashlib.sha256();ordered=hashlib.sha256();refs_digest=hashlib.sha256();objects=0
        query='SELECT id,hash,refs,data FROM objects JOIN payloads USING(id) ORDER BY id'
        for orig,new in zip_longest(base.execute(query),out.execute(query)):
            if orig!=new or orig is None:raise ValueError('Object bytes, ID, hash or reference count changed')
            i,h,n,data=new
            if n<=0 or hashlib.sha256(data).digest()!=h:raise ValueError('Invalid packet SHA')
            cat.update(struct.pack('<qq',i,n));cat.update(h);hashes[32*i:32*(i+1)]=h;refs[i]=n;objects+=1
        if objects!=count or count!=out.execute('SELECT count(*) FROM payloads').fetchone()[0]:raise ValueError('Dangling packet')
        rows=0;changed_keys=0;changed_signatures=0;parts={};format_rows={}
        for a,b in zip_longest(logical_rows(base),logical_rows(out)):
            if a is None or b is None:raise ValueError('Fit cardinality changed')
            addr,k,fmt,p,basis,h,receipt,oldstamp=a
            format_rows[fmt]=format_rows.get(fmt,0)+1
            if len(addr)!=33 or addr[0]!=1 or addr!=b[0] or a[2:6]!=b[2:6]:
                raise ValueError('A fit address is invalid or an address, format or object edge changed')
            if k not in families:
                k=(int.from_bytes(addr[1:],'big') ^ keymask).to_bytes(32,'big');changed_keys+=1
            elif k not in original_prefix:
                signature=(int.from_bytes(addr[1:],'big') ^ sigmask).to_bytes(32,'big')
                receipt=receipt[:1]+signature+receipt[33:];changed_signatures+=1
            if k!=b[1] or receipt!=b[6]:raise ValueError('Full modeled key or complete original/modeled receipt differs')
            kind=(fmt,p,basis)
            if kind not in parts:
                parts[kind]=(struct.pack('<iqBB',fmt,epoch,basis is not None,3),bytes(hashes[p*32:p*32+32])+
                             (bytes(hashes[basis*32:basis*32+32]) if basis is not None else b''))
            hdr,geometry=parts[kind]
            hasher=hashlib.sha256(hdr);hasher.update(addr);hasher.update(k);hasher.update(geometry)
            hasher.update(hashes[h*32:h*32+32]);hasher.update(receipt)
            if hasher.digest()!=b[7] or (k==a[1] and receipt==a[6] and oldstamp!=b[7]):raise ValueError('Row stamp differs')
            ordered.update(addr);ordered.update(b[7]);refs_digest.update(addr);refs_digest.update(struct.pack('<iqqq',fmt,p,basis or 0,h))
            for i in (p,basis,h):
                if i is not None:refs[i]-=1
            histories[h]=1;rows+=1
        if any(refs):raise ValueError('Stored reference count differs from actual edges')
    return dict(rows=rows,formatRows=format_rows,objects=objects,distinctHistories=sum(histories),changedKeys=changed_keys,
                changedReceiptSignatures=changed_signatures,allPacketBytesEqual=True,allInputKeysAndReceiptsChecked=True,
                allOriginalGeometryAndHistoryEdgesEqual=True,allRowStampsRecomputed=True,allRefsExact=True,menuEqual=True,
                catalogueSha256=cat.hexdigest(),orderedStampsSha256=ordered.hexdigest(),orderedEdgesSha256=refs_digest.hexdigest(),
                elapsedSeconds=time.monotonic()-started)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('source','candidate','catalogue','output'):parser.add_argument('--'+key,type=Path,required=True)
    for key in ('key-percent','prefix-percent'):parser.add_argument('--'+key,type=float,required=True)
    a=parser.parse_args();a.output.write_text(json.dumps(audit(a.source,a.candidate,a.catalogue,a.key_percent,a.prefix_percent),indent=2)+'\n')
