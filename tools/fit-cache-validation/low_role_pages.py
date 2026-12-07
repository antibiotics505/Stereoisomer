"""Charge a closed small SQLite fit store's actual bytes to exclusive owners or measured shared space."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile

from scale_compare import connect

GEOMETRY = "geometryIncludingBasis"
FIT = "perKeyAuthenticationAndIndex"
HISTORY = "history"
SHARED = "sharedStructure"


def varint(page, offset):
    value = 0
    for i in range(9):
        byte = page[offset]
        offset += 1
        if i == 8:
            return (value << 8) | byte, offset
        value = (value << 7) | (byte & 127)
        if byte < 128:
            return value, offset
    raise ValueError("Invalid SQLite integer")


def index_rowid(record):
    # The last serial type of a SQLite rowid index stores the indexed table's rowid.
    stop, pos = varint(record, 0)
    last = None
    while pos < stop:
        last, pos = varint(record, pos)
    if last in (8,9):
        return last-8
    if pos != stop or last not in (1,2,3,4,5,6):
        raise ValueError("Missing integer object ID in index")
    width = (1,2,3,4,6,8)[last-1]
    return int.from_bytes(record[-width:], "big", signed=True)


def measure(path):
    path = path.resolve(strict=True)
    raw = path.read_bytes()
    with closing(connect(path)) as db:
        if db.execute("PRAGMA application_id").fetchone()[0] != 0x53464954:
            raise ValueError("Expected stopped fit store")
        size = db.execute("PRAGMA page_size").fetchone()[0]
        pages = list(db.execute("SELECT name,path,pageno,pagetype,ncell,payload,unused,pgsize FROM dbstat"))
        owner = {}
        for oid, role in db.execute("""SELECT p,'geometry' FROM fits UNION SELECT b,'geometry' FROM fits WHERE b IS NOT NULL
                UNION SELECT h,'history' FROM fits WHERE h IS NOT NULL"""):
            which = GEOMETRY if role=="geometry" else HISTORY
            if oid in owner and owner[oid] != which:
                which = SHARED
            owner[oid] = which
        content = Counter()
        for oid,n in db.execute("SELECT id,length(data) FROM payloads"):
            content[owner[oid]] += n
        row_values = dict(zip(("address","fullStoredKey","rowStamp","perKeyReceipt"),
            db.execute("""SELECT sum(length(addr)),sum(CASE WHEN typeof(k)='blob' THEN length(k) ELSE 0 END),
                          sum(length(stamp)),sum(length(receipt)) FROM fits""").fetchone()))
        recent = db.execute("SELECT coalesce(length(recent),0)+coalesce(length(recent_hash),0) FROM state WHERE id=1").fetchone()[0]

    # dbstat names overflow chains by the exact path of their originating cell.
    chains = defaultdict(lambda:[0,0])
    for name,location,_,kind,_,payload,_,physical in pages:
        if kind == "overflow":
            cell = location.rsplit("+",1)[0]
            sums = chains[name,cell]
            sums[0] += payload
            sums[1] += physical

    by_tree = defaultdict(Counter)
    page_slack = Counter()
    for name,loc,pg,kind,ncell,payload,unused,physical in pages:
        page_slack[name] += unused
        charge = by_tree[name]
        if name == "fits" or "fit_templates" in name:
            charge[FIT] += physical
            continue
        if name == "state":
            charge[SHARED] += physical
            continue
        if name not in ("objects","object_prefix","sqlite_autoindex_objects_1","payloads"):
            charge[SHARED] += physical
            continue
        if kind == "overflow":
            continue
        page = memoryview(raw)[(pg-1)*size:pg*size]
        page_type = page[0]
        if page_type == 5:  # interior table pages contain separators only.
            charge[SHARED] += physical
            continue
        if page_type not in (2,10,13):
            raise ValueError("Unexpected B-tree page type")
        header_bytes = 12 if page_type == 2 else 8
        owners = set()
        local_record_bytes = charged_cells = 0
        for i in range(ncell):
            pointer = header_bytes + 2*i
            cell = int.from_bytes(page[pointer:pointer+2],"big")
            pos = cell + (4 if page_type == 2 else 0)
            total, pos = varint(page,pos)
            overflow, chain_bytes = chains.get((name,loc+f"{i:03x}"),(0,0))
            local = total-overflow
            if page_type == 13:
                oid,pos = varint(page,pos)
            else:
                if overflow:
                    raise ValueError("Unexpected overflow in object digest index")
                oid = index_rowid(page[pos:pos+local])
            role = owner[oid]
            owners.add(role)
            occupied = 2 + pos-cell + local + (4 if overflow else 0)
            charge[role] += occupied + chain_bytes
            charged_cells += occupied
            local_record_bytes += local
        if local_record_bytes != payload or charged_cells+unused+header_bytes != physical:
            raise ValueError(f"Cell attribution differs from SQLite dbstat for {name} page {pg}")
        # A one-role page (including its holes/header) has an unambiguous owner. For a mixed
        # page only cell bytes have owners; leave its header/unused area explicitly shared.
        charge[next(iter(owners)) if len(owners)==1 else SHARED] += physical-charged_cells

    # State includes one global Recent list and its digest plus an epoch and page framing.
    by_tree["state"][SHARED] -= recent
    by_tree["state"][HISTORY] += recent
    named = sum(p[-1] for p in pages)
    if sum(sum(c.values()) for c in by_tree.values()) != named:
        raise ValueError("Unmatched named pages")
    by_tree["otherPagesIncludingPointerMapAndFreelist"][SHARED] += len(raw)-named
    disk = path.stat().st_blocks * 512
    by_tree["allocationBeyondLogicalFile"][SHARED] += disk-len(raw)
    total = Counter()
    for c in by_tree.values():
        total.update(c)
    if sum(total.values()) != disk:
        raise ValueError("Unbalanced allocation ledger")
    return dict(pageSize=size,logicalFileBytes=len(raw),allocatedBytes=disk,allocatedByRole=total,
                perTree=by_tree,pageSlackByTree=page_slack,distinctStoredPacketBytesByRole=content,
                fitFieldContentBytes=row_values,menuAndDigestBytes=recent)


def isolate_payload_tree(source, work, report):
    """Measure page packing of the real geometry and history packets, holding every rowid constant."""
    work.mkdir(parents=True, exist_ok=True)
    page_size=report["pageSize"]
    results={}
    with closing(connect(source)) as src, tempfile.TemporaryDirectory(dir=work) as tmp:
        role={oid:GEOMETRY for (oid,) in src.execute("SELECT p FROM fits UNION SELECT b FROM fits WHERE b IS NOT NULL")}
        for oid, in src.execute("SELECT DISTINCT h FROM fits WHERE h IS NOT NULL"):
            if oid in role:
                raise ValueError("The isolated controls need distinct geometry and history object IDs")
            role[oid]=HISTORY
        auto_vacuum=src.execute("PRAGMA auto_vacuum").fetchone()[0]
        for group in ("empty",GEOMETRY,HISTORY,"all"):
            dest=Path(tmp)/(group+".sqlite3")
            with closing(sqlite3.connect(dest)) as db:
                db.execute(f"PRAGMA page_size={page_size}")
                db.execute(f"PRAGMA auto_vacuum={auto_vacuum}")
                db.execute("CREATE TABLE payloads(id INTEGER PRIMARY KEY, data BLOB NOT NULL)")
                db.executemany("INSERT INTO payloads VALUES(?,?)",
                    ((oid,data) for oid,data in src.execute("SELECT id,data FROM payloads ORDER BY id")
                     if group=="all" or group==role[oid]))
                db.commit()
                db.execute("VACUUM")
                size,payload,unused=db.execute("""SELECT sum(pgsize),sum(payload),sum(unused)
                    FROM dbstat WHERE name='payloads'""").fetchone()
                rows=db.execute("SELECT count(*) FROM payloads").fetchone()[0]
            results[group]=dict(rows=rows,treeBytes=size,sqliteRecordBytes=payload,
                                treeUnusedBytes=unused,wholeControlAllocated=dest.stat().st_blocks*512)
    if (results["all"]["treeBytes"]!=sum(report["perTree"]["payloads"].values()) or
            results["all"]["treeUnusedBytes"]!=report["pageSlackByTree"]["payloads"]):
        raise ValueError("Full isolated control failed to reproduce the measured packed tree")
    results["mixingEffectBytes"]=(results["all"]["treeBytes"]-results[GEOMETRY]["treeBytes"]
                                  -results[HISTORY]["treeBytes"]+results["empty"]["treeBytes"])
    return results


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--store",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--isolated-work",type=Path,help="Scratch directory for optional role-only packet B-trees")
    a=p.parse_args()
    report=measure(a.store)
    if a.isolated_work:
        report["isolatedPayloadTrees"]=isolate_payload_tree(a.store.resolve(strict=True),a.isolated_work,report)
    a.output.write_text(json.dumps(report,indent=2)+"\n")
