"""Compare reversible per-history encodings on small weighted samples of closed cache databases."""
import argparse
from contextlib import closing
import ctypes
import ctypes.util
import hashlib
import json
from pathlib import Path
import sqlite3
import statistics
import time

from outfit_scale import Histories
from receipt_wire import read_uint, sized, uint

# Trial-only identifiers for a structural transformation before standard absolute packing.
# Production understands only standard absolute packets here.
LAYOUT_TAG = {"columns": 0xA0, "dictionary": 0xA1, "sorted": 0xA2}
TAG_LAYOUT = {tag: mode for mode, tag in LAYOUT_TAG.items()}


class Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def take(self, size):
        if size < 0 or size > len(self.data) - self.pos:
            raise ValueError("Truncated snapshot")
        start = self.pos
        self.pos += size
        return self.data[start:self.pos]

    def integer(self):
        value, self.pos = read_uint(self.data, self.pos)
        return value

    def field(self):
        return self.take(self.integer())

    def front_field(self, previous):
        length = self.integer()
        if length > len(previous):
            raise ValueError("Invalid common prefix")
        return previous[:length] + self.field()

    def done(self):
        if self.pos != len(self.data):
            raise ValueError("Trailing history bytes")


def front_bytes(previous, current):
    prefix = next((i for i, (a, b) in enumerate(zip(previous, current)) if a != b),
                  min(len(previous), len(current)))
    return uint(prefix) + sized(current[prefix:])


def transform(raw, mode):
    reader = Reader(raw)
    count = reader.take(1)[0]
    rows = [(reader.field(), reader.field()) for _ in range(count)]
    reader.done()
    out = bytearray([count])

    if mode == "columns":
        for col in (0, 1):
            for row in rows:
                out.extend(sized(row[col]))
    elif mode == "dictionary":
        # The ordered list survives empty names, repeated names and arbitrary UTF-8 bytes.
        tokens = [[shape, *definitions.split(b"\n")] for shape, definitions in rows]
        words = sorted({word for row in tokens for word in row})
        word_ids = {word: index for index, word in enumerate(words)}
        out.extend(uint(len(words)))
        previous = b""
        for word in words:
            out.extend(front_bytes(previous, word))
            previous = word
        for row in tokens:
            out.extend(uint(len(row)))
            for word in row:
                out.extend(uint(word_ids[word]))
    elif mode == "sorted":
        order = sorted(range(count), key=rows.__getitem__)
        out.extend(order)
        for col in (0, 1):
            previous = b""
            for index in order:
                word = rows[index][col]
                out.extend(front_bytes(previous, word))
                previous = word
    else:
        raise ValueError(mode)
    return bytes(out)


def restore(data, mode):
    reader = Reader(data)
    count = reader.take(1)[0]
    if mode == "columns":
        shapes = [reader.field() for _ in range(count)]
        definitions = [reader.field() for _ in range(count)]
        rows = zip(shapes, definitions)
    elif mode == "dictionary":
        words = []
        previous = b""
        for _ in range(reader.integer()):
            previous = reader.front_field(previous)
            words.append(previous)
        rows = []
        for _ in range(count):
            terms = [words[reader.integer()] for _ in range(reader.integer())]
            if len(terms) < 2:
                raise ValueError("Missing ordered definitions")
            rows.append((terms[0], b"\n".join(terms[1:])))
    elif mode == "sorted":
        order = reader.take(count)
        if sorted(order) != list(range(count)):
            raise ValueError("Invalid history order")
        rows = [[b"", b""] for _ in range(count)]
        for col in (0, 1):
            previous = b""
            for index in order:
                previous = reader.front_field(previous)
                rows[index][col] = previous
    else:
        raise ValueError(mode)
    reader.done()
    return bytes([count]) + b"".join(sized(field) for row in rows for field in row)


class Codec:
    def __init__(self):
        self.encoder = Histories(3)
        lib = ctypes.CDLL(ctypes.util.find_library("brotlidec") or "libbrotlidec.so")
        self.decode = lib.BrotliDecoderDecompress
        self.decode.argtypes = [ctypes.c_size_t, ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p]
        self.decode.restype = ctypes.c_int

    def expand(self, packet):
        if len(packet) < 5 or packet[0] > 1:
            raise ValueError("Expected a standard absolute packet")
        length = int.from_bytes(packet[1:5], "little")
        if packet[0] == 0:
            if length != len(packet) - 5:
                raise ValueError("Invalid raw history length")
            return packet[5:]
        out = ctypes.create_string_buffer(length)
        size = ctypes.c_size_t(length)
        status = self.decode(len(packet) - 5, packet[5:], ctypes.byref(size), out)
        if status != 1 or size.value != length:
            raise ValueError("Bad Brotli packet")
        return out.raw

    def compare(self, raw, mode, quality):
        old = self.encoder.pack(raw)
        if mode == "standard":
            alternative = self.encoder.encode(raw, quality)
        else:
            alternative = bytes([LAYOUT_TAG[mode]]) + self.encoder.encode(transform(raw, mode), quality)
        return alternative if len(alternative) < len(old) else old

    def unpack_trial(self, packet):
        mode = TAG_LAYOUT.get(packet[0])
        if mode:
            return restore(self.expand(packet[1:]), mode)
        return self.expand(packet)


def sample(path, max_rows):
    wal = Path(str(path) + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise ValueError("Sample a checkpointed database with no outstanding WAL frames")
    uri = path.resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        rows = []
        per_band = (max_rows + 15) // 16
        for band in range(16):
            start = bytes([1, band * 16])
            end = bytes([2]) if band == 15 else bytes([1, (band + 1) * 16])
            rows.extend(db.execute(
                "SELECT f.addr,p.data FROM fits f JOIN payloads p ON p.id=f.h "
                "WHERE f.addr>=? AND f.addr<? ORDER BY f.addr LIMIT ?", (start, end, per_band)
            ).fetchall())
    return rows[:max_rows]


def bytes_total(packets):
    return sum(map(len, packets))


def experiment(rows, codec, repeats):
    inputs = [codec.expand(packet) for _, packet in rows]
    baseline = Histories(3, compact=True)
    baseline_packets = [baseline.pack(raw) for raw in inputs]
    for raw, packet in zip(inputs, baseline_packets):
        if codec.expand(packet) != raw:
            raise ValueError("Existing Q3/Q5 selection failed to round-trip")
    for mode in LAYOUT_TAG:
        for raw in inputs:
            if restore(transform(raw, mode), mode) != raw:
                raise ValueError(f"{mode} changed the original BinaryWriter history")

    alternatives = {}
    choices = [("standard", q) for q in (3, 5, 7, 9, 11)]
    choices.extend((mode, q) for mode in LAYOUT_TAG for q in (3, 5))
    for mode, quality in choices:
        elapsed = []
        for _ in range(repeats):
            start = time.process_time_ns()
            packets = [codec.compare(raw, mode, quality) for raw in inputs]
            elapsed.append((time.process_time_ns() - start) / len(inputs) / 1000)
        decode_elapsed = []
        for _ in range(repeats):
            start = time.process_time_ns()
            decoded = [codec.unpack_trial(packet) for packet in packets]
            decode_elapsed.append((time.process_time_ns() - start) / len(inputs) / 1000)
            if decoded != inputs:
                raise ValueError("Round-trip lost history bytes or order")

        # Keep existing Q3/Q5 bytes on ties for sharing with older instances.
        shortest = [new if len(new) < len(old) else old for new, old in zip(packets, baseline_packets)]
        alternatives[mode + "Q" + str(quality)] = {
            "rowPacketBytes": bytes_total(packets),
            "uniquePacketBytes": bytes_total(set(packets)),
            "customRows": sum(p[0] in TAG_LAYOUT for p in packets),
            "withCurrentFallbackRowBytes": bytes_total(shortest),
            "withCurrentFallbackUniqueBytes": bytes_total(set(shortest)),
            "withCurrentFallbackChangedRows": sum(a != b for a, b in zip(shortest, baseline_packets)),
            "withCurrentFallbackCustomRows": sum(p[0] in TAG_LAYOUT for p in shortest),
            "cpuMicrosecondsPerInput": round(statistics.median(elapsed), 3),
            "decodeCpuMicrosecondsPerInput": round(statistics.median(decode_elapsed), 3),
            "roundtrips": len(packets)
        }
    return {
        "rows": len(rows),
        "distinctHistories": len(set(inputs)),
        "structuralRoundtripsBeforeSizeSelection": len(inputs) * len(LAYOUT_TAG),
        "storedRowBytes": bytes_total(p for _, p in rows),
        "currentQ3Q5RowBytes": bytes_total(baseline_packets),
        "currentQ3Q5UniqueBytes": bytes_total(set(baseline_packets)),
        "sampleAddressDigest": hashlib.sha256(b"".join(addr for addr, _ in rows)).hexdigest(),
        "alternatives": alternatives
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", nargs=2, metavar=("LABEL", "CLOSED_DATABASE"), action="append", required=True)
    parser.add_argument("--samples", type=int, default=128)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if min(args.samples, args.repeats) < 1:
        parser.error("Positive counts required")
    codec = Codec()
    result = {
        "maxSamples": args.samples,
        "repeats": args.repeats,
        "boundary": (
            "Size includes wire and fallback to original Q3. Structural alternatives need a newer decoder. "
            "Per-input CPU includes Python transforms, Brotli Q3 and the proposed pass, excludes decode/DB IO. "
            "withCurrentFallback additionally keeps the production Q3/Q5 winner on ties and when smaller. "
            "Its additional Q5 pass is excluded from CPU. SQLite indexes, hash stamps, WAL, shared-object refs "
            "and cross-snapshot vocabularies are outside this experiment. Q3/Q3 is a duplicate-pass control. "
            "Production reuses weakly memoized Q3/Q5 decisions. Platform Brotli uses window 20."
        ),
        "sampling": (
            "Up to ceil(samples/16) indexed rows per disjoint SHA-256 address band, ordered by address. "
            "Row totals count repeated snapshots. Unique totals count distinct packet bytes within each sample."
        ),
        "datasets": {}
    }
    for label, path in args.database:
        rows = sample(Path(path), args.samples)
        if not rows:
            raise ValueError("No sampled historical snapshots")
        result["datasets"][label] = experiment(rows, codec, args.repeats)
    args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
