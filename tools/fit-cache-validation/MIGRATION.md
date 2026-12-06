# Legacy migration during live apparel fitting

The UAT writer stores independently sealed V1 files under the save-data root. The provider now streams these files into the installation-local V2 store. A normal game read checks the V2 snapshot. A caller supplying an explicit epoch can also import the requested V1 address. An absent old file takes no V1 mutex. A second exact-key, same-epoch V2 lookup closes the race with an importer that publishes and retires the source between the first lookup and the file probe.

On a fresh process, concurrent SQLite connections can contend while reconstructing the WAL index. The worker reader rents an idle handle first. If none is available, one worker initializes a read connection at a time, with a cancelable wait. It releases the gate before the payload query, decompression and mesh installation. The owner’s synchronous API and the writer never acquire this worker gate. SQLite retains its zero reader busy timeout. An external lock can still make a record unavailable. Publication uses a previously observed, transaction-checked epoch; a genuinely unknown epoch remains a visible memory-only outcome.

The background importer verifies the V1 generation, address, digest, receipt and payload under the old writer mutex. Each group stops after eight directory entries or after reaching 512 KiB of input; the last complete V1 file may take it over that byte threshold. Groups share one V2 writer transaction. The old files survive a rollback. After commit, an interruption can leave both copies. A restart verifies an installed incumbent before retiring its source. A newer slot wins, a durable clear fences the entire old generation, and receipt histories stay attached to the individual rows. The previous V2 core can service the new provider through its existing per-row writer. That fallback counts durable confirmations; the new core counts changed rows. There is no persisted migration cursor and no limit on the number of records imported.

Queued loads, clears and prewarm pause automatic migration. A settled, active game can resume it without opening settings. The V1 mutex and writer transaction are released before yielding between groups. With gameplay writes pending the automatic worker backs off between groups. A viewer with a valid prior outfit retains it until the replacement is ready. The read/solve worker prepares immutable sheet write data, and the owner captures the write-time history and admits it after the slot is still current and the mesh is installed. Compression and publication run on the bounded writer. A canceled title-screen clear can finish unwinding while the new game delivers fits.

## Reproduce the comparison

Use Python 3.9+ and a .NET SDK 8+; the archived Linux run uses .NET 9. Run from the parent of the two checkouts, named `core` and `caller`. The Git histories must contain the pinned UAT pair, the 0595f32 / 94cd7cb pair and the d81f557 / 2bbc5c3 pair. The working trees supply the candidate. Direct temporary data to the filesystem being measured. Keep the seed, timing and recovery tools on disposable, writable paths.

```sh
T=core/tools/fit-cache-validation
python3 "$T/maintenance.py" --core core --caller caller --uat-only --output uat-native.json
python3 "$T/maintenance.py" --core core --caller caller --uat-only --reverse --output uat-native-reverse.json
python3 "$T/migration_frames.py" --core core --caller caller --repeats 3 --orders both --original-direct --output migration-original.json
python3 "$T/migration_frames.py" --core core --caller caller --repeats 3 --orders both --output migration-focus.json
python3 "$T/migration_frames.py" --core core --caller caller --versions current candidate --modes automatic control --repeats 3 --orders both --light-auto --output migration-light.json
python3 "$T/migration_frames.py" --core core --caller caller --versions current candidate --light-auto --modes automatic control --repeats 3 --orders both --output migration-light.json
python3 "$T/migration_frames.py" --core core --caller caller --versions current candidate --first-read-path --repeats 1 --orders both --output migration-first-read.json
python3 "$T/migration_frames.py" --core core --caller caller --modes automatic control --repeats 1 --orders both --disk-pressure --output migration-pressure.json
python3 "$T/migration_summary.py" migration-original.json migration-focus.json migration-light.json migration-pressure.json > migration-summary.csv
python3 "$T/parallel_reopen.py" --core core --caller caller --repeats 16 --output cold-reader.json
python3 "$T/first_busy.py" --core core --caller caller --output external-busy.json
python3 "$T/migration_batch.py" --core core --caller caller --output migration-batch.json
python3 "$T/migration_crash.py" --core core --caller caller --output migration-crash.json
python3 "$T/menu.py" --core core --caller caller --output menu.json
python3 "$T/presentation.py" --core core --caller caller --output presentation.json
python3 "$T/identity.py" --core core --caller caller --output identity.json
python3 "$T/run.py" --core core --caller caller --task regression --output regression.json
```

The timing fixture seeds 256 V1 records of 1,024 vertices using the actual UAT writer. It requests 96 foreground sheets of 256 vertices, four every eight milliseconds, with 48 installed hits and 48 solves in each fresh process. UAT has no V1-to-V2 migration. The three timed V2 versions use the same UAT-generated archive. The UAT-only switch runs its native catalogue scan and replacement in opposite orders. On the V2 comparisons forward and reverse change the order of versions and scenarios; the actor arrival sequence stays fixed. All three modes reopen and verify the foreground geometry and the two import modes reopen the converted archive. The control leaves the same V1 directory untouched.

* **Original direct** retains the prior entry barrier and owner timer for comparing the reported p95. The old V2 barrier is at entry to the per-file importer; the grouped importer reaches its per-file verifier after taking the group mutex and checking the generation. The automatic series starts at the public-side scheduling call. Use the direct comparison’s owner frames overlapping the live migration window and record their sample counts. A shorter migration can select fewer frames and change the percentile.
* **Light automatic** times whole owner windows and the lifetime of the actual migration task. It leaves production methods free of per-stage probes and uses the same verification and control workloads.
* **Diagnostic direct** adds per-thread and method scopes to that same workload. **Automatic** launches the actual background scheduler during the foreground run. **Control** omits migration. Compare whole active-frame distributions, the same first 24 frames and the fixed 384 ms observation window alongside overlap. Keep the uninstrumented-by-the-new-scopes series separate when quoting the original estimator.
* Each result records its arrival and delivery counts, first usable managed result, owner p50/p95/p99/max, worker duration, writer depth and bytes, memory, and verification after reopen. The diagnostic report also includes per-frame CPU, JIT, observed GC pauses, Linux thread run-queue time, per-stage timing, and thread I/O counters. Thread counters are differenced only within one synchronous work segment. User-space bytes and kernel-accounted storage bytes measure different things. Nested scopes overlap; summing them double-counts time.
* The summary CSV gives each metric’s minimum, median and maximum across trials within one estimator, version, order and scenario. The median of per-run p95s weights each run equally. The maximum of the per-run maxima is the worst individual frame.
* The crash test stops a subprocess inside the group transaction, immediately after commit and after two source deletions. It restarts the ordinary importer in another process, checks geometry and historical receipts from an empty second save, and uses SQLite triggers to count duplicate slot writes. The cold reader test clones a checkpointed database, compares the real worker with a bypassed gate, and records the SQLite extended error and statement. The external-busy test holds a real exclusive lock across first geometry, then exercises a clear from another process. The batch test covers cancel, rapid resume, clear, an occupied legacy mutex, the race with retirement of the entire legacy root, and the older V2 API. The menu, presentation and identity fixtures cover the corresponding game-side decisions using host stand-ins.

## On Windows

Use identical save copies, UAT cache bytes, game build, camera, equipment and timing. Run the original UAT as the legacy scan reference and both older V2 pairs plus the candidate for the migration comparison. For each pair run an untraced control first. Capture both orders with a quiet disk and under the same recorded disk load. Distinguish a new process from a cold filesystem cache. Record the first actually presented complete frame and all affected frame times with the real renderer. Repeat with a visible prior outfit, a pawn without a prior result, rapid headwear changes, a queued load, a discarded load and a canceled clear. Reopen a second save, verify exact keys, fitted float streams and historical receipt arrays; change real solver input or IsoRim MVID to test invalidation.

Generate comparable migration overlays with the candidate's script and pass each **individual pair's** source directories. Omit `--migration-only` on the candidate for the full presentation and host draw scopes. Never time an instrumented build against an uninstrumented one.

```sh
python3 core/tools/fit-cache-validation/trace_sources.py --core core --caller caller --migration-only --out migration-overlay --smoke trace-smoke.json
```

Build the overlay in disposable QA checkouts through the normal Windows workflow. Record `Stereoisomer-ApparelFit` events and CLR JIT/GC with the collection command in [PRESENTATION.md](PRESENTATION.md#windows-capture). Pair these with Windows CPU scheduling, File I/O, Disk I/O and graphics present events on one clock. Use the thread emitting `Menu.tick`, `Sheet.offer` and `Writer.admit` for owner costs, and `V1.readVerify`, `V1.mutexWait`, `SQLite.writerAcquire`, `SQLite.commit` and `Codec.pack` for background activity. Track `SQLite.workerOpenWait`, `SQLite.openSchema`, `SQLite.probe` and `SQLite.returnReader` to distinguish connection startup, querying the stored result and returning the spare handle. Capture CLR contention events and OS context switches to identify actual waits. A span around a commit measures elapsed host time. Attribute physical-media waits, CPU preemption or IPC using the corresponding kernel or host events. Retain DB/WAL/SHM peak and idle allocation on NTFS. Managed traces cover neither winsqlite3 nor actual displayed pixels.

On cores with catalogue-aware encoding, `Codec.geometryPack` covers candidate geometry construction and `SQLite.writeGeometry` covers the containing API call. `SQLite.importGeometryGroup` marks the opt-in background legacy migration. A direct legacy import uses `SQLite.importGroup` and its existing codec path. These spans can nest. The overlay smoke checks both import entries and reopens live sheet fits in a fresh process.
