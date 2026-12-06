"""Summarize a stopped game's installation-local fit database without reading fit geometry."""
import argparse
import json
import os
from pathlib import Path
import sqlite3


def allocated_bytes(path, stat):
    if hasattr(stat, "st_blocks"):
        return stat.st_blocks * 512
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        import msvcrt

        class StandardInfo(ctypes.Structure):
            _fields_ = [("allocation", ctypes.c_longlong), ("size", ctypes.c_longlong),
                        ("links", wintypes.DWORD), ("pending", ctypes.c_ubyte), ("directory", ctypes.c_ubyte)]
        info = StandardInfo()
        get_info = ctypes.WinDLL("kernel32", use_last_error=True).GetFileInformationByHandleEx
        get_info.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        get_info.restype = wintypes.BOOL
        with path.open("rb") as file:
            if get_info(msvcrt.get_osfhandle(file.fileno()), 1, ctypes.byref(info), ctypes.sizeof(info)):
                return info.allocation
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="path to fits.sqlite3, after quitting the game")
    args = parser.parse_args()
    path = args.database.resolve(strict=True)
    sidecars = [p for suffix in ("-journal", "-wal", "-shm") if (p := Path(str(path) + suffix)).exists()]
    if sidecars:
        parser.error("A journal or WAL sidecar is present. Reopen the game for recovery, then quit cleanly.")
    # immutable is safe only on the stopped, clean snapshot requested above.
    with sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        if db.execute("PRAGMA application_id").fetchone()[0] != 0x53464954 or db.execute("PRAGMA user_version").fetchone()[0] not in (1, 2):
            parser.error("Unrecognized fit database")
        rows, relative = db.execute("SELECT count(*),count(b) FROM fits").fetchone()
        objects, refs = db.execute("SELECT count(*),coalesce(sum(refs),0) FROM objects").fetchone()
        encoded = db.execute("SELECT coalesce(sum(length(data)),0) FROM payloads").fetchone()[0]
        receipt = db.execute("SELECT coalesce(sum(length(receipt)),0) FROM fits").fetchone()[0]
        free = db.execute("PRAGMA freelist_count").fetchone()[0] * db.execute("PRAGMA page_size").fetchone()[0]
    st = os.stat(path)
    logical = st.st_size
    print(json.dumps({
        "fit_records": rows, "records_using_shared_basis": relative, "distinct_blobs": objects,
        "blob_references": refs, "encoded_blob_bytes": encoded, "receipt_bytes": receipt,
        "sqlite_and_index_bytes_including_free": logical - encoded - receipt,
        "free_page_bytes": free, "database_logical_bytes": logical,
        "database_allocated_bytes": allocated_bytes(path, st),
        "logical_bytes_per_fit": round(logical / rows, 2) if rows else None,
    }, indent=2))


if __name__ == "__main__":
    main()
