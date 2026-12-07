# Low-reuse allocation and page-size controls

The small public sweep contains 4,015 independent solver outputs and 4,015 distinct fit keys, including panels and sheets. Its geometry inputs are generated. The reference is the closed, already packed schema-4 store with 4 KiB pages. Page-size alternatives are test copies of the same file.

| Actual on-disk charge in bytes | 4 KiB pages | 1 KiB pages |
|---|---:|---:|
| Geometry including bases and its attributable cells/pages | 14,006,703 | 14,029,322 |
| Per-key authenticated entries, including their lookup tree | 790,528 | 825,344 |
| Histories, including the global Recent bytes/digest | 654,050 | 660,581 |
| Shared structure and unassignable mixed-page space | 1,272,687 | 426,385 |
| **Allocated file** | **16,723,968** | **15,941,632** |

The ledger assigns each object ID exactly once from the actual fit edges. It charges stored cells (including their pointers and row IDs), by-ID catalog and object-index entries, and whole overflow chains to the object's role. On a page containing a single role, that role receives the entire page. On a mixed page, framing and unoccupied bytes go into the shared line. Interior table separator pages, schema, pointer maps, free pages and filesystem allocation adjustments are separately recorded there. The fit tree contains the address, full key, format, object references, per-slot receipt and row SHA. Its full page cost goes in the per-key line. The state row's global ordered history and its digest go in the history line. The script checks relevant parsed cell lengths against SQLite's dbstat page payload and unused byte counts. All four physical charges sum to Linux ext4 allocation (st_blocks times 512).

The geometry packet data itself is 13,710,694 bytes. Historical packets contain 401,697 bytes plus 3,580 bytes of global history and digest. The fit tree contains 132,495 bytes of addresses, 128,480 bytes of stored full keys, 128,480 bytes of row stamps and 283,953 bytes of authenticated receipts. These are component sizes within the table above. All logical values survive the test conversions exactly.

The largest measured saving comes from packing the **geometry-heavy payload B-tree**, specifically its mixed-page unused space. On the same records the B-tree falls from 15,470,592 to 14,592,000 bytes at 1 KiB. Its dbstat unused space falls from 1,248,101 to 322,616 bytes. The per-key tree grows by 34,816 bytes. The whole file saves 782,336 bytes (194.85 bytes per tested key, 4.68%). These rates apply only to this measured sweep.

To isolate the cause, fresh scratch databases store just the selected original payload objects, preserving IDs, every byte, and sorted insertion, followed by VACUUM. The full-subset tree must reproduce the original packed input tree's page bytes and unused bytes exactly. The geometry-only tree shrinks from 15,142,912 to 14,184,448 bytes. The history-only tree grows from 450,560 to 461,824 bytes. The two subset measurements have separate headers and page occupancy. Experimental 2 KiB figures and all tree/role breakdowns are in the receipt.

## Reproduce on a scratch volume

Use Python 3.12 with SQLite dbstat, a .NET 9 SDK, the two public checkouts, and a new work directory on the desired Linux volume. The small solver corpus recipe and source limitations are in [CORPUS.md](CORPUS.md). A retained sweep may be used directly. Run the following from the directory containing both repositories.

~~~sh
T=core/tools/fit-cache-validation
W=/path/on/scratch/low-pages
mkdir -p "$W"
python "$T/storage_corpus.py" --core core --caller caller --candidate --sweep 2240 --output-dir "$W/source"
S="$W/source/sweep"
mkdir -p "$W/reference/ClothingFitCache59"
cp "$S/replay/candidate/direct/install/ClothingFitCache59/fits.sqlite3" "$W/reference/ClothingFitCache59/fits.sqlite3"
DB="$W/reference/ClothingFitCache59/fits.sqlite3"
python core/tools/fit-cache-maintenance/compact_store.py "$DB" --layout prefix4
for n in 4096 1024 2048; do
  python "$T/page_size_fixture.py" --source "$DB" --output "$W/test-$n" --page-size "$n"
  python "$T/low_role_pages.py" --store "$W/test-$n/ClothingFitCache59/fits.sqlite3" \
    --isolated-work "$W/isolated" --output "$W/roles-$n.json"
done
python "$T/low_page_checks.py" --core core --caller caller --manifest "$S/manifest.json" \
  --store "$DB" --work "$W/low-recovery" --page-size 1024 --output "$W/low-recovery.json"
~~~

For a mixed V5 verification, build the small fixture from [MATCHED_V5_FIXTURE.md](MATCHED_V5_FIXTURE.md). Use its ClothingFitCache59/fits.sqlite3 and cases/manifest.json as --store and --manifest. A previously compiled CorpusReplay DLL may replace --core/--caller with --runner. The input to the page ledger must be closed and checkpointed.

The recovery tests require Linux. They require a fresh work directory, duplicate the closed source before fault injection, stop a real rewriting process after observing a changed main-file offset and a live rollback journal, and terminate another at the restoring WAL statement after VACUUM has committed. A fresh production provider performs the first read after each loss. The harness checks raw SQL cells and DDL, SQLite integrity/indexes, exact object bytes, reference counts, all per-row authentication, complete geometry/wire and ordered Recent, retry to WAL, publication in another save, busy peers, a truncated disposable file, and substitution of a valid foreign row stamp. Storage correctness and runtime tail acceptance are independent gates.
