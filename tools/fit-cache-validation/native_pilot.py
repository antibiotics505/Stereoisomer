"""Run the public cache worker on disposable copies of the paired scale and solve fixtures."""
import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def volume(path):
    if os.name != "nt":
        return None
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    root = ctypes.create_unicode_buffer(32768)
    name = ctypes.create_unicode_buffer(256)
    if not kernel.GetVolumePathNameW(str(path), root, len(root)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not kernel.GetVolumeInformationW(root.value, None, 0, None, None, None, name, len(name)):
        raise ctypes.WinError(ctypes.get_last_error())
    return name.value


def allocated(path):
    if os.name != "nt":
        return path.stat().st_blocks * 512
    # FILE_STANDARD_INFO.AllocationSize is distinct from the file's logical EOF.
    class Info(ctypes.Structure):
        _fields_ = [("AllocationSize", ctypes.c_int64), ("EndOfFile", ctypes.c_int64),
                    ("NumberOfLinks", wintypes.DWORD), ("DeletePending", ctypes.c_ubyte),
                    ("Directory", ctypes.c_ubyte)]
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    # An attributes-only handle sharing delete never pins a WAL filename.
    handle = kernel.CreateFileW(str(path), 0x80, 1 | 2 | 4, None, 3, 0, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        info = Info()
        if not kernel.GetFileInformationByHandleEx(wintypes.HANDLE(handle), 1, ctypes.byref(info), ctypes.sizeof(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        return info.AllocationSize
    finally:
        kernel.CloseHandle(wintypes.HANDLE(handle))


def footprint(database):
    result = {}
    for label, suffix in (("db", ""), ("wal", "-wal"), ("shm", "-shm"), ("journal", "-journal")):
        path = Path(str(database) + suffix)
        try:
            result[label] = allocated(path)
        except FileNotFoundError:
            result[label] = 0
    return result


def summarize(values):
    values = sorted(values)
    return dict(n=len(values), **{p: values[math.ceil(q * len(values)) - 1] for p, q in
                (("p50", .50), ("p95", .95), ("p99", .99), ("max", 1.))})


def timings(workers):
    return {**{key:summarize([item for w in workers for item in w[key]]) for key in
               ("read", "receiptMs", "write", "duplicate")},
            **{key:summarize([w[key] for w in workers]) for key in
               ("firstProviderMs", "crossSaveFirstProviderMs", "allocatedBytes", "cpuMs", "peakWorkingSet")}}


def trial(a, label, runner, layout, expected, cohort, round_id):
    fixture = a.kit / cohort
    install = a.work / f"{round_id}-{cohort}-{label}"
    cache = install / "ClothingFitCache59"
    cache.mkdir(parents=True)
    dst = cache / "fits.sqlite3"
    shutil.copyfile(fixture / (layout + ".sqlite3"), dst)
    before = footprint(dst)
    peak = before.copy()
    peak_total = sum(before.values())
    samples = 0
    unavailable = 0
    exe = a.kit / runner / "Runner.dll"
    # Timing is inside the managed process. File measurements use a separate sampler.
    started = time.monotonic()
    output = install / "worker.json"
    with output.open("w") as sink, subprocess.Popen([a.dotnet, str(exe), str(install), str(fixture), str(517 + round_id),
                           a.platform], stdout=sink, stderr=subprocess.STDOUT, text=True) as proc:
        while proc.poll() is None:
            try:
                sizes = footprint(dst)
            except PermissionError:
                unavailable += 1
            else:
                samples += 1
                for k in sizes:
                    peak[k] = max(peak[k], sizes[k])
                peak_total = max(peak_total, sum(sizes.values()))
            time.sleep(.02)
        sink.flush()
        out = output.read_text()
        if proc.returncode:
            raise RuntimeError(f"{label}/{cohort} failed ({proc.returncode})\n{out}")
    managed = json.loads(out.strip().splitlines()[-1])
    if managed["schema"] != expected:
        raise ValueError("Worker opened unexpected schema")
    result = dict(round=round_id, seed=517 + round_id, arm=label, cohort=cohort, elapsedSec=time.monotonic()-started,
                  before=before, after=footprint(dst), sampledPeakByFile=peak, sampledPeakTotal=peak_total,
                  samples=samples, samplesDenied=unavailable, **{"worker": managed})
    (install / "raw.json").write_text(json.dumps(result, indent=2))
    # Only the disposable copies created by this driver are retired after a successful run.
    shutil.rmtree(cache)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--work", type=Path, required=True, help="A new directory for private test installs and raw JSON")
    parser.add_argument("--platform", choices=("windows", "linux"), default="windows")
    parser.add_argument("--dotnet", default="dotnet")
    parser.add_argument("--rounds", type=int, default=4)
    a = parser.parse_args()
    if (a.platform == "windows" and os.name != "nt") or (a.platform == "linux" and not sys.platform.startswith("linux")):
        parser.error("Requested native platform does not match this OS")
    if a.rounds < 2 or a.rounds % 2:
        parser.error("Choose an even number of alternating rounds")
    a.work = a.work.resolve(); a.kit = a.kit.resolve()
    a.work.mkdir(parents=True, exist_ok=False)
    fs = volume(a.work)
    if os.name == "nt" and fs.upper() != "NTFS":
        parser.error(f"Select an NTFS test volume (found {fs})")
    index = json.loads((a.kit / "kit.json").read_text())
    for name, sha in index["files"].items():
        if digest(a.kit / name) != sha:
            raise ValueError("Kit hash mismatch: " + name)
    arms = index["arms"]
    rows = []
    for r in range(a.rounds):
        for cohort in (index["cohorts"] if r % 2 == 0 else list(reversed(index["cohorts"]))):
            for label in (list(arms) if r % 2 == 0 else list(reversed(arms))):
                runner, layout = arms[label]
                rows.append(trial(a, label, runner, layout, index["schemas"][cohort][layout], cohort, r))
    results = []
    for cohort in index["cohorts"]:
        for label in arms:
            selected = [x for x in rows if x["cohort"] == cohort and x["arm"] == label]
            by_order = {direction:timings([x["worker"] for x in selected if x["round"] % 2 == parity])
                        for direction, parity in (("forward", 0), ("reverse", 1))}
            results.append(dict(cohort=cohort, arm=label, byOrder=by_order,
                                **timings([x["worker"] for x in selected])))
    summary = dict(platform=a.platform, volume=fs, native=rows[0]["worker"]["native"], sqlite=rows[0]["worker"]["sqlite"],
                   timer="worker synchronous provider durations in ms; worker process cold, OS page cache uncontrolled after copying",
                   storage="closed db allocation before write; peaks sampled every 20ms; concurrent component maxima may occur separately",
                   rounds=a.rounds, results=results)
    (a.work / "summary.json").write_text(json.dumps(summary, indent=2))
    print(a.work / "summary.json")


if __name__ == "__main__":
    main()
