# Low-reuse geometry and SQLite pages

The measured database contains 4,015 different full keys and 4,015 complete history packets. The public CPU solvers used generated input meshes. The provider tests compare the geometry bits and per-row receipt snapshots and exercise wrong keys, formats and epochs. The recovery suite covers interrupted and damaged copies. The page-size experiment operates on fresh private fixtures. The shipped maintenance and storage code retain their previous behavior.

On Linux/ext4, the already packed schema-4 file with 4 KiB pages occupies **16,723,968 B**. Rebuilding the same rows with 1 KiB pages uses **15,941,632 B** (−782,336 B, 4.68%); 2 KiB uses **16,187,392 B** (−536,576 B, 3.21%). All packet contents, digests, row stamps, historical order and object IDs are identical. At 1 KiB the complete payload B-tree uses 878,592 fewer bytes. The separate geometry-only B-tree control saves 958,464 B, while the history-only control grows by 11,264 B. The complete database also pays for different fit, object and pointer-map page counts. These figures measure physical packing in this small corpus.

**The write tails rejected both changes.** Each comparison used four paired fresh-process rounds with the same 64 held-out full keys, appending to 3,951 existing rows and verifying the 4,015-row result. The new 1 KiB arm increased foreground write-offer p95 from 0.041 to 0.045 ms and p99 from 2.086 to 2.135 ms. The maximum issue-to-COMMIT time rose from 91.705 to 122.001 ms. The separate 2 KiB arm increased foreground p95/p99 from 0.035/2.290 to 0.053/3.102 ms and COMMIT-call p99 from 2.944 to 5.097 ms. The [role-accounting and recovery notes](LOW_REUSE_PAGE_ACCOUNTING.md) document the independent checks. The ledger and page probes are QA facilities. No maintenance switch was adopted.

Each layout was also read by six fresh, order-balanced production provider processes on the same 4,015-key set. Pooling individual point clocks gives the following milliseconds. The target file had zero observed resident pages at launch. Subsequent points can benefit from earlier page loads.

| Page bytes | First sweep p50 / p95 / p99 / max | Second sweep p50 / p95 / p99 / max |
|---:|---|---|
| 4,096 | 0.0125 / 0.307 / 0.581 / 26.143 | 0.0107 / 0.031 / 0.116 / 7.047 |
| 1,024 | 0.0129 / 0.248 / 0.530 / 26.190 | 0.0109 / 0.029 / 0.067 / 1.453 |
| 2,048 | 0.0114 / 0.224 / 0.465 / 22.330 | 0.0103 / 0.027 / 0.058 / 7.331 |

Pooled warm p95 is sensitive to one high 4 KiB baseline run. Comparing corresponding rounds, 1 KiB warm p95 rose in five of six. Windows winsqlite3, NTFS and actual game frame measurements require separate data.

## Small-fixture reproduction

Use two public candidate checkouts, Python 3.12 with SQLite's dbstat virtual table and the .NET 9 SDK. Put the fresh QA workspace on the volume selected for testing. In the following example the initial corpus comes from [the low-key sweep](MATCHED_V5_FIXTURE.md) generated with `storage_corpus.py --candidate --sweep 2240`. Set `S` to the resulting `sweep` directory, including its `manifest.json`. Set `W` to a fresh private QA directory. The source remains stopped and is only copied or opened read-only. No large synthetic corpus is necessary.

~~~sh
T=core/tools/fit-cache-validation
mkdir -p "$W"
SOURCE="$S/replay/candidate/direct/install/ClothingFitCache59/fits.sqlite3"
for size in 4096 1024 2048
do
  python "$T/page_size_fixture.py" --source "$SOURCE" --output "$W/p$size" --prefix4 --page-size "$size"
  python "$T/low_role_pages.py" --store "$W/p$size/ClothingFitCache59/fits.sqlite3" \
    --output "$W/roles-$size.json" --isolated-work "$W/roles-$size"
done
for size in 1024 2048
do
  python "$T/low_page_checks.py" --store "$W/p4096/ClothingFitCache59/fits.sqlite3" --manifest "$S/manifest.json" \
    --core core --caller caller --page-size "$size" --work "$W/recover-$size" --output "$W/recover-$size.json"
done
~~~

The point driver and tick-level results are in the evidence receipt. Prepare its normal diagnostic-free reader from `mixed_v5_points.py --prepare`. Pass the three stopped schema-4 fixture paths, baseline first, to `storage/point_ab.py`. For the smaller Windows write-tail kit, see [the single-command Windows pilot](WRITE_PILOT.md). The 64-case write and its held-out seed use the same full-key population as the ledger.
