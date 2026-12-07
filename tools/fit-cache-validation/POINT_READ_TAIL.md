# Per-key tails and cold foreground migration on Linux

Use the same stopped high-reuse ten-million fit stores as the preceding template comparison. V4 and V5 must represent the same authenticated row stream. These drivers leave all runtime and format decisions in production code. All added meters and artificial controls compile only into throwaway validation programs. Use Python 3.12, .NET 9, Linux procfs with thread schedstat, mincore and fadvise; the native diagnostic requires a C compiler and glibc. Measurements require independent new working directories and a quiet host.

For the point test, TEN4/TEN5 are the two full database file paths. SMALL4/SMALL5 are separate, checked, equivalent installations with the corresponding schema, used only for the disposable process prelude and native inode-filter control. The working and evidence directories may be anywhere with sufficient temporary disk space. INPUT, when provided, is the exact JSON target list produced by template_points.py. Omitting --sample regenerates the reproducible 4,096 dispersed targets from TEN4. Codes hash-check each returned payload and optional basis outside its individual point clock. The full pass CPU time includes verification.

~~~bash
T="$CORE/tools/fit-cache-validation"
mkdir -p "$OUT/points" "$OUT/migration"
P=(python3 "$T/point_read_tail.py" --core "$CORE" --caller "$CALLER" --work "$WORK/points" --dotnet "$DOTNET"
   --v4 "$TEN4" --v5 "$TEN5" --prime-v4 "$SMALL4" --prime-v5 "$SMALL5")
"${P[@]}" --prepare
"${P[@]}" --mode normal --trials 3 --output "$OUT/points/normal.json"
"${P[@]}" --mode diagnostic --trials 2 --output "$OUT/points/diagnostic.json"
"${P[@]}" --mode primed --trials 2 --output "$OUT/points/primed.json"
"${P[@]}" --mode controls --trials 1 --output "$OUT/points/control.json"

N=(python3 "$T/point_native_calls.py" --work "$WORK/native" --probes "$WORK/points" --dotnet "$DOTNET"
   --v4 "$TEN4" --v5 "$TEN5" --output "$OUT/points/native.json")
"${N[@]}" --prepare
"${N[@]}" --trials 2 --watch 712 1368 2960 1137
"${N[@]}" --filter-control --v4 "$SMALL4" --v5 "$SMALL5" --output "$OUT/points/inode-control.json"
python3 "$T/point_tail_summary.py" --work "$OUT/points" --output "$OUT/points/summary.json"

R=(python3 "$T/point_ordinal.py" --work "$WORK/ordinal" --probes "$WORK/points" --dotnet "$DOTNET"
   --v4 "$TEN4" --v5 "$TEN5" --index 1148 --shift 1024 --trials 1 --output "$OUT/points/ordinal.json")
"${R[@]}" --prepare
"${R[@]}"
~~~

The ordinary program records unrounded duration ticks for every success and retains their original order. Each process starts from a file passed through DONTNEED with residency checked before the first read. Its second pass reads the same keys through the same connection pool. The independent primer reads eight other addresses in a matching schema and verifies them before the measured file is opened. It may prime JIT, runtime services and the thread pool together. First-pixel and Unity presentation times require the Windows game.

The diagnostic boundaries cover dispatch, open or idle reuse, SQL prepare/bind, sqlite step, authentication/object extraction and statement release, connection return, payload hashes, and return. Thread clock, /proc/thread-self/schedstat, per-thread block-accounted read bytes, owner JIT and process GC counters refer to the recorded interval; their scopes overlap. The separate native program interposes pread/pread64, pwrite/pwrite64, fsync and fdatasync on the target database inode and times actual POSIX calls. It checks the device and inode with fstat; that check adds cost. Its measured inside-call duration can include scheduler delay and VFS processing. Kernel, hypervisor, controller and physical-device service times cannot be partitioned here. The native counters exclude sidecars and other files. Diagnostic meters themselves touch procfs and can change allocation/GC alignment. An injected sleep and an injected GC both target point 31 inside the sqlite step segment; moving that segment's counters to another method must fail verification. Watching a different inode must remove all measured calls while the eight returned rows stay exact.

For cold foreground migration, prepare the published-F provider and seed as in [IMPORT_CAUSALITY.md](IMPORT_CAUSALITY.md). Then use template_import_pair.py --prepare with the current public candidate core and caller. Its catalogs.json supplies the V4 entry for the frozen candidate runner and physical seed. OWNER is the original managed replay build with its 256 archive inputs. Every trial demands the geometry digest, 96 individual receipt histories, queue drain, the 256 migrated fits and first cross-save 96 hits with zero writes. The transaction control imposes the hold only on an active migration; the subsequent empty profile has no archive and is still verified independently.

~~~bash
M=(python3 "$T/migration_cold_tail.py" --catalog "$WORK/final/catalogs.json" --arm V4
   --build "$OWNER" --work "$WORK/migration" --dotnet "$DOTNET")
"${M[@]}" --prepare --output "$OUT/migration/visible.json"
"${M[@]}" --contrast visible --repeats 2 --output "$OUT/migration/visible.json"
"${M[@]}" --contrast priming --repeats 2 --output "$OUT/migration/priming.json"
"${M[@]}" --contrast transaction --repeats 1 --output "$OUT/migration/transaction.json"
python3 "$T/import_frame_report.py" --input "$OUT/migration/"{visible,priming,transaction}.json --output "$OUT/migration/summary.json"
~~~

The migration diagnostic adds per-thread block-accounted read/write bytes and allocation deltas on the same owner intervals as GC, JIT, CPU, runnable delay and named waits. The background reports the same byte counters and allocations on the actual touches. Linux write_bytes may charge a dirty page before bytes reach the device. A file-page hit may perform a native read while adding zero block-accounted bytes. Process-wide allocations can occur outside the owner slice. Recorded first visible results end when a managed Part is drawable.


For a paired warm-page V5 check, use a separate work directory and the V5 member of the same catalog. Warming file pages leaves the owner in a fresh process; both the live run and its independent cross-profile read record measured residency. The default for the earlier V4 commands remains eviction.

~~~bash
W5=(python3 "$T/migration_cold_tail.py" --catalog "$WORK/final/catalogs.json" --arm V5
    --build "$OWNER" --work "$WORK/migration-v5" --dotnet "$DOTNET" --pages warm)
"${W5[@]}" --prepare --output "$OUT/migration/v5-warm-visible.json"
"${W5[@]}" --contrast visible --repeats 2 --output "$OUT/migration/v5-warm-visible.json"
python3 "$T/import_frame_report.py" --input "$OUT/migration/v5-warm-visible.json" --output "$OUT/migration/v5-warm-summary.json"
~~~
