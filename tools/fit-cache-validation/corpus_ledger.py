"""Measure allocated SQLite pages and compare decoded, reversible layouts on one corpus."""
import collections
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import zlib


def distribution(values):
    values = sorted(values)
    if not values:
        return {"n": 0}
    return {"n": len(values), "sum": sum(values), "min": values[0],
            **{k: values[math.ceil(q*len(values))-1] for k,q in (("p50",.5),("p95",.95),("p99",.99))},
            "max": values[-1], "mean": sum(values)/len(values)}


def files(root):
    totals = collections.Counter()
    if root.exists():
        for file in root.rglob("*"):
            if not file.is_file():
                continue
            try:
                st = file.stat()
            except FileNotFoundError:
                continue  # Atomic V1 retire, checkpoint, or temporary file rename.
            role = ("legacy" if "saves" in file.relative_to(root).parts else
                    "wal" if file.name.endswith("-wal") else "shm" if file.name.endswith("-shm") else "database")
            totals[role+"Bytes"] += st.st_size
            totals[role+"Allocated"] += st.st_blocks*512
            totals["totalBytes"] += st.st_size
            totals["totalAllocated"] += st.st_blocks*512
    return dict(totals)


def sqlite_ledger(path, rows):
    db=sqlite3.connect(f"file:{path}?mode=ro",uri=True)
    page_size=db.execute("pragma page_size").fetchone()[0]
    fields=["addr","k","fmt","p","b","receipt","stamp","h"]
    columns={name:db.execute("select coalesce(sum(length("+name+")),0) from fits").fetchone()[0]
             for name in ("addr","k","receipt","stamp")}
    selected=db.execute("select "+",".join(fields)+" from fits").fetchall()
    mapped={r["slotId"]:r for r in rows}
    if set(mapped)!={r[0][1:].hex().upper() for r in selected}:
        raise ValueError("Exported slots differ from SQLite")
    objects=dict(db.execute("select id,length(data) from payloads"))
    roles={o:set() for o in objects}
    lengths=collections.defaultdict(list); novel=collections.defaultdict(dict)
    for addr,key,fmt,p,b,receipt,stamp,h in selected:
        row=mapped[addr[1:].hex().upper()]
        if row["key"]!=(key if key else addr[1:]).hex().upper() or row["format"]!=fmt:
            raise ValueError("Wrong live key/format")
        label=str(fmt)
        lengths[label].append(objects[p])
        novel[label].setdefault(row["body"],set()).add(objects[p])
        for item,role in ((p,"body"),(b,"basis"),(h,"history")):
            if item is not None: roles[item].add(role)
    actual_roles=collections.defaultdict(list)
    for oid,role in roles.items():actual_roles["+".join(sorted(role)) or "unreachable"].append(objects[oid])
    table_pages={}
    for name,count,size,payload,unused in db.execute("select name,count(*),sum(pgsize),sum(payload),sum(unused) from dbstat group by name"):
        table_pages[name]=dict(pages=count,bytes=size,payload=payload,unused=unused)
    ret={"slots":len(selected),"pageSize":page_size,"pageCount":db.execute("pragma page_count").fetchone()[0],
         "freelistPages":db.execute("pragma freelist_count").fetchone()[0],"dbstat":table_pages,"fitColumnBytes":columns,
         "uniqueObjectBytesByRole":{r:distribution(v) for r,v in actual_roles.items()},
         "encodedBodyBytesByRow":{r:distribution(v) for r,v in lengths.items()},
         "encodedBodyBytesPerDistinctRawPayload":{r:distribution(min(sizes) for sizes in v.values()) for r,v in novel.items()},
         "distinctBodiesWithMultipleEncodedSizes":{r:sum(len(sizes)>1 for sizes in v.values()) for r,v in novel.items()}}
    db.close()
    return ret


def xor(a,b):
    if len(a)!=len(b):raise ValueError("XOR length")
    return bytes(x^y for x,y in zip(a,b))


def shuffle(data):
    return b"".join(data[i::4] for i in range(4))


def unshuffle(data):
    if len(data)%4:raise ValueError("Invalid float layout")
    result=bytearray(len(data)); n=len(data)//4
    for i in range(4):result[i::4]=data[i*n:(i+1)*n]
    return bytes(result)


def compressed(data):
    payload=zlib.compress(data,3)
    if len(payload)+1<len(data)+1:return b"z"+payload
    return b"r"+data


def expand(packet):
    return zlib.decompress(packet[1:]) if packet[:1]==b"z" else packet[1:]


def layout_comparison(root,rows):
    """Count each compressed object once, plus an explicit 32B digest and four-byte object ref.
    Omits B-tree, receipts and safety stamps. The same accounting applies to every prototype."""
    names=("absolute","shared-xor","plane-xor","raw-block-1024","raw-block-4096","xor-block-1024")
    pools={n:{} for n in names}; refs={n:0 for n in names}; unique_refs={n:set() for n in names}
    originals=set(); unique_sources=set(); unique_results=set(); lengths=collections.defaultdict(list)
    vertex_counts=collections.defaultdict(list)
    def get(file):
        data=(root/file).read_bytes()
        if hashlib.sha256(data).hexdigest().upper()!=Path(file).stem:raise ValueError("Corpus content hash mismatch")
        return data
    for r in rows:
        data=get(r["body"]);source=get(r["source"]);out=get(r["result"])
        originals.add(r["body"]);unique_sources.add(r["source"]);unique_results.add(r["result"])
        lengths[str(r["format"])].append(len(data));vertex_counts[str(r["format"])].append(r["vertices"])
        if not data.endswith(out):raise ValueError("Unexpected fit body layout")
        prefix=data[:len(data)-len(out)]; residual=xor(source,out)
        for name in names:
            parts=[]
            if name=="absolute":
                parts=[compressed(data)]; decoded=expand(parts[0])
            elif name in ("shared-xor","plane-xor"):
                plane=name=="plane-xor"
                enc=shuffle if plane else lambda x:x
                dec=unshuffle if plane else lambda x:x
                parts=[compressed(prefix),compressed(enc(source)),compressed(enc(residual))]
                decoded=expand(parts[0])+xor(dec(expand(parts[1])),dec(expand(parts[2])))
            else:
                relative=name.startswith("xor")
                block=int(name.rsplit("-",1)[-1])
                parts=[compressed(prefix)]
                if relative:parts.append(compressed(source))
                stream=residual if relative else out
                parts.extend(compressed(stream[i:i+block]) for i in range(0,len(stream),block))
                decoded_stream=b"".join(map(expand,parts[2 if relative else 1:]))
                decoded=expand(parts[0])+(xor(expand(parts[1]),decoded_stream) if relative else decoded_stream)
            if decoded!=data:raise ValueError(f"{name} isn't lossless on {r['id']}")
            packet_ids=[]
            for packet in parts:
                digest=hashlib.sha256(packet).digest()
                pools[name][digest]=len(packet);packet_ids.append(digest)
            refs[name]+=4*len(parts);unique_refs[name].add(tuple(packet_ids))
    report={}
    for k in names:
        unique_lists=unique_refs[k]
        report[k]={"uniqueObjects":len(pools[k]),"uniqueEncodedObjectBytes":sum(pools[k].values()),
                   "perObjectHashBytes":32*len(pools[k]),"rowReferenceBytes":refs[k],
                   "totalWithoutReceiptOrBtree":sum(pools[k].values())+32*len(pools[k])+refs[k],
                   "uniqueBlockMapBytesIfInterned":sum(4*len(x)+32 for x in unique_lists),"rowToMapBytesIfInterned":4*len(rows)}
    return {"uniqueSources":len(unique_sources),"uniqueRawOutputs":len(unique_results),"uniqueBodies":len(originals),
            "rawPayloadBytesByFormat":{k:distribution(v) for k,v in lengths.items()},
            "vertexCountsByFormat":{k:distribution(v) for k,v in vertex_counts.items()},
            "decodedBytesVerifiedLayouts":report,"codec":"DEFLATE level 3 or raw per packet, no quantization; prototypes only"}


def manifest(root,extras):
    rows=[]
    for name in ("sheets","panels"):
        p=root/(name+".jsonl")
        if p.exists():rows.extend(json.loads(s) for s in p.read_text().splitlines())
    if len(rows)!=len(set(r["slotId"] for r in rows)):
        raise ValueError("Repeated slot")
    groups=collections.Counter((r["shape"],tuple(r["outfit"])) for r in rows)
    errors=(root/"rejections.txt").read_text().splitlines()
    complete=sum(n==len(k[1]) for k,n in groups.items())
    for r in rows:
        r["completeOutfit"]=groups[r["shape"],tuple(r["outfit"])]==len(r["outfit"])
        r["namedPreview"]=r["shape"]=="Thin" and r["outfit"] in [["RK_WorkerWear"],["RK_KO_AcademicUniform"]]
    obj={"fixture":"Public CPU solvers, generated meshes and policies; no observed player distribution.","rows":rows,
         "rejections":errors,"attemptedOutfits":complete+len(errors),"completeOutfits":complete,
         "partialOutfits":len(groups)-complete,**extras}
    pending=root/"manifest.next";pending.write_text(json.dumps(obj,indent=2)+"\n");pending.replace(root/"manifest.json")
    return rows
