"""Measure a trial-only exact delta against an immutable preceding history packet, with isolated point reads."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
import sqlite3
import time
import zlib
from history_layouts import Codec, Reader
from native_pilot import summarize
from receipt_wire import canonical_receipt, take_string


def seconds(clock):
    return (time.perf_counter_ns() - clock) / 1e6


def classify(source):
    if any(Path(str(source) + x).exists() and Path(str(source) + x).stat().st_size for x in ("-wal", "-journal")):
        raise ValueError("Select a stopped source")
    db = sqlite3.connect(source.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)
    codec = Codec()
    seen = set(); pairs = set(); keys = set(); signatures = set(); receipts = set(); stamps = set()
    counts = Counter()
    for k, receipt, stamp, h in db.execute("select k,receipt,stamp,h from fits order by addr"):
        wire = canonical_receipt(receipt)
        if wire is None:
            raise ValueError("Expected supported fixture receipt")
        shape, pos = take_string(wire, 33)
        defs, _ = take_string(wire, pos)
        seen.add((h, shape, defs))
        pairs.add((k, wire[1:33])); keys.add(k); signatures.add(wire[1:33])
        receipts.add(receipt); stamps.add(stamp)
        counts["rows"] += 1; counts["keyEqualsSignature"] += k == wire[1:33]
    packets = list(db.execute("""select p.id, o.hash, p.data from payloads p join objects o on p.id=o.id
                  join (select distinct h from fits) f on f.h=p.id order by p.id"""))
    db.close()
    snapshots = {}; tokens = set(); prev = []
    for ident, sha, pkt in packets:
        if hashlib.sha256(pkt).digest() != sha:
            raise ValueError("Input history digest mismatch")
        reader = Reader(codec.expand(pkt))
        rows = [(reader.field(),reader.field()) for _ in range(reader.take(1)[0])]
        reader.done()
        counts["pairOccurrences"] += len(rows)
        counts["adjacentHistoriesSharingPreviousOrderedTail"] += bool(prev and rows and rows[1:] == prev[:len(rows)-1])
        tokens.update(rows); snapshots[ident] = set(rows); prev = rows
    counts["uniqueReceiptOutfitsFoundInTheirHistory"] = sum((a,b) in snapshots[h] for h,a,b in seen)
    return packets, dict(counts, distinctLogicalReceiptOutfitHistoryTriples=len(seen), distinctOutfitPairsInHistory=len(tokens),
            distinctFullKeys=len(keys), distinctSignatures=len(signatures), distinctKeySignaturePairs=len(pairs),
            distinctReceiptWires=len(receipts), distinctRowStamps=len(stamps), distinctStoredHistories=len(packets))


def encode(pkt, anchor):
    # Deflate dictionaries contain exact stored packet bytes, including their original Brotli stream.
    compressor = zlib.compressobj(3, zlib.DEFLATED, -15, zdict=anchor)
    return compressor.compress(pkt) + compressor.flush()


def readone(db, ident, trial):
    if trial:
        sha, data, anchor = db.execute("select sha,data,anchor from packets where id=?", (ident,)).fetchone()
        if anchor is not None:
            other = db.execute("select data from packets where id=?", (anchor,)).fetchone()[0]
            decoder = zlib.decompressobj(-15, zdict=other)
            data = decoder.decompress(data) + decoder.flush()
            if not decoder.eof or decoder.unused_data:
                raise ValueError("Incomplete history delta")
    else:
        sha, data = db.execute("select sha,data from packets where id=?", (ident,)).fetchone()
    if hashlib.sha256(data).digest() != sha:
        raise ValueError("Restored opaque history packet digest differs")
    return data


def measure(dbfile, packets, trial):
    db = sqlite3.connect(dbfile)
    extra = ",anchor INTEGER" if trial else ""
    db.execute(f"create table packets(id integer primary key,sha blob not null,data blob not null{extra})")
    start = time.perf_counter_ns()
    anchors = saved = 0; witness = None
    for i, (ident, sha, pkt) in enumerate(packets):
        if i % 16 == 0:
            anchor_id, anchor = ident, pkt
        if trial:
            delta = encode(pkt, anchor) if ident != anchor_id else None
            used = delta is not None and len(delta) + 3 < len(pkt)
            body, ref = (delta,anchor_id) if used else (pkt,None)
            anchors += used; saved += len(pkt) - len(body)
            if used and witness is None: witness = (ident, anchor_id)
            db.execute("insert into packets values(?,?,?,?)", (ident, sha, body, ref))
        else:
            db.execute("insert into packets values(?,?,?)", (ident, sha, pkt))
    db.commit(); write_ms = seconds(start)
    ids = [ident for ident, _, _ in packets]
    random.Random(391).shuffle(ids)
    ms = []
    for ident in ids:
        start = time.perf_counter_ns()
        readone(db, ident, trial)
        ms.append(seconds(start))
    negative = None
    if witness:
        ident, anchor_id = witness
        db.execute("update packets set data=zeroblob(length(data)) where id=?", (anchor_id,))
        try:
            readone(db, ident, True)
        except (ValueError, zlib.error):
            negative = True
        else:
            raise ValueError("Wrong anchor accepted")
        db.rollback()
    db.close()
    return dict(rows=len(packets), linked=anchors, rawPacketBytesSaved=saved, databaseBytes=dbfile.stat().st_size,
                allocatedBytes=dbfile.stat().st_blocks*512, fullInsertCommitMs=write_ms,
                pointMs=summarize(ms), wrongAnchorRejected=negative)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case", action="append", nargs=2, required=True, metavar=("LABEL","V4_DATABASE"))
    p.add_argument("--work", type=Path, required=True); p.add_argument("--output", type=Path, required=True)
    a = p.parse_args(); a.work.mkdir(parents=True, exist_ok=False)
    report = dict(method="Opaque per-packet lossless trial; every 16th packet in insertion order is immutable. "
                         "Full digest on every read. Separate packet table only; OS warm uncontrolled Linux. "
                         "Fresh files and connections; write includes chose/encode plus one bulk transaction. "
                         "No live overwrite/reclaim or game frames; no shipping history change.", cases={})
    for label, file in a.case:
        packets, counts = classify(Path(file))
        arms = []
        for r in range(4):
            for trial in ([False,True] if r % 2 == 0 else [True,False]):
                dest = a.work / f"{len(report['cases'])}-{r}-{trial}.db"
                arms.append(dict(round=r, trial=trial, **measure(dest, packets, trial)))
                dest.unlink()
        report["cases"][label] = dict(observed=counts, runs=arms)
    a.output.write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
