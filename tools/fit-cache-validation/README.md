# Apparel fit storage validation

Run the driver from paired source checkouts with Git, Python 3.9+ and a .NET 8+ SDK. The candidate uses the operating system's SQLite library. The baseline must be reachable in each local Git repository. The two revisions pinned in `run.py` are the original public UAT exports.

```sh
python3 tools/fit-cache-validation/run.py --core . --caller ../1-Isorimyl-7-3D-neoratkinane --output /tmp/fit-results.json
python3 tools/fit-cache-validation/scale.py --core . --caller ../1-Isorimyl-7-3D-neoratkinane --rows 1000 10000 --scenario sparse
```

On Windows, use `py -3` and a local output path. Pass `--dotnet` if needed. The driver builds in a new temporary directory with package sources disabled. It links the actual storage, codec and detached fit worker. A stand-in supplies the type of the game installation root to the compiler. Tests pass their own install and save paths. No game assets, saves or third-party game assemblies are required for these tests.

## Measurements

Each size comparison writes the same fits to the baseline and candidate. All three workloads use slotted records and 256 vertices per mesh by default. One workload reuses each fitted result across 16 keys. The dense workload gives each key independent positions and normals. The sparse workload changes two float components in a shared mesh for every key. The number and sizes of unique outputs, bases and receipts all affect disk usage.

The timing process opens the store after the seeding process exits. On supported systems the driver requests file cache eviction. The first pass measures a fresh process visiting each row once. Three further passes measure warm hits. Timings include obtaining the current generation, finding the row, verifying it and decoding the geometry. The report records the process working set after collection and peak working set. These include the CLR and test fixtures. Filesystem allocated bytes and logical lengths are separate fields. Filesystem eviction hints do not guarantee physical-media reads.

`scale.py` writes every row through the candidate producer and checks the resulting database counts. Use a clean stopped-game database to obtain the same breakdown for a real installation.

```sh
python3 tools/fit-cache-validation/inspect_store.py /path/to/ClothingFitCache59/fits.sqlite3
```

The inspection is read-only. It reports aggregate byte and reference counts. For an estimate, multiply measured bytes per persisted fit by the **number of persisted fits**. An outfit combination can generate several fits or none. Report the actual ratio on the evaluated configuration. At 5, 10 and 30 million persisted records a decimal 4–5 GB budget permits 800–1,000, 400–500 and 133–167 bytes per record respectively. The store has no application-level quota.

## Game acceptance

Use the paired candidate builds on a writable copy of the mod installation. Record the exact game, provider and core fingerprints. Compare miss and hit mesh positions and normals bit for bit, then inspect standing, downed and layered outfits in the renderer. Warm an outfit at the title screen and equip it in two separate saves. Change a source mesh, lower layer, profile or solver revision under the same slot and verify a miss. Exercise load, clear and cancel while a result is ready to publish.

Collect disk allocation and working set on the intended filesystem and cold/warm p95 on the actual runtime. Check a read-only installation, interrupted migration, and removing the install directory after migration. During migration, keep older builds closed. Remove an unreadable database only while the game is stopped and after confirming its installation-local cache path. Keep local results and player data out of source control.

## Comparing frame delivery and durability

`frames.py` compiles the original UAT pair, the previous storage optimization (core `8d52f2d`, provider `e971d15`), and the paired working trees. Both earlier commits must be available in the supplied Git checkouts. Run this separately from scale tests so benchmark jobs do not compete with each other.

```sh
python3 tools/fit-cache-validation/frames.py --core . --caller ../1-Isorimyl-7-3D-neoratkinane --rows 96 --vertices 256 --period-ms 8 --burst 4 --output /tmp/fit-frame-results.json
```

The executable calls the provider's actual `AutomaticClothingFit59.Fit`, shared soft solver, owner sheet pump, panel worker and persistent store. The synthetic garment and body have fixed radial envelopes. The game adapter supplies managed mesh, vector and bounds types. The panel test uses a deterministic detached kernel to isolate scheduling and I/O. The suite checks geometry bytes across all three builds and verifies persisted hits from a second process. These timings exclude Waylith, graphics upload, game composition and physical display.

Four unique inputs are scheduled every eight milliseconds by default. The source order and scheduled arrival times are identical across versions, including when an owner frame runs late. The harness services at most one burst per update, carries explicitly rejected requests forward, and paces each iteration to at least the requested period. It records the time from scheduled arrival to installed, readable geometry, the end of the first frame that could present a result, active owner-frame work, actual frame intervals and the number of updates spent draining persistence. A cold first call includes JIT and binding. Separate scenarios prime the same process for new keys and replay resident fits. All percentile fields use nearest rank; distributions with few frames should be read together with their sample count and maximum.

One durability probe is emitted immediately after the production payload-commit counter increments. Additional timing scopes instrument the existing worker, storage, codec and transaction bodies only in the benchmark build. Store commit times include failed and duplicate attempts. Submission-to-durable spans include only successful new publications. The owner, worker and persistence distributions overlap and cannot be added together. Whole-process RSS includes the CLR, fixture geometry and measurement objects.

The contention control holds the authentic UAT named mutex or an independent SQLite write transaction for 600 milliseconds. One case reads existing results. Another alternates existing and absent rows, keeps the candidate's owner pump running until persistence and replay settle, then reopens in a fresh process and checks each hit. A separate fixed-size file on the same volume supplies repeated 64 KiB writes and fsyncs. The measured operation count reports how much I/O the host actually performed. The test does not emulate a particular player's disk or frame rate.

The raw-storage series separately measures first and repeated writes, process-first and warm verified reads, overwriting existing slots, read-through migration and bulk legacy import. UAT already owns its original records and only reads them in the legacy cases. An additional pass opens a database created by the previous branch and checks that reads preserve schema 1 and the next new write upgrades it. Run the storage regression driver for torn WAL transactions, reference reclamation, load-transition arbitration, writer admission, historical receipt windows and recovery.

Use `--raw` to include the individual samples and `--reverse` for a separate trial with candidate, previous and UAT execution order. Redraw callbacks are processed before new arrivals without consuming a new-arrival slot. Both redraw and new work count toward owner-frame cost. The raw backlog tuples contain frame index, unadmitted requests, in-progress requests, cumulative installed/consumed results, pending writes and charged writer bytes. Fixture preparation and JIT priming finish before the measured hot/RAM phase starts. The compatibility scenario also exercises the synchronous no-callback entry. A separate intersecting cylinder fixture requires nonzero vertex movement and compares the resulting coordinates and normals across the three implementations. Panel fixtures run the production prepare/install adapter and retain a managed stand-in for the installed mesh.

Post-delivery updates continue until weak write replay and the writer queue have both settled. Two quiet updates confirm that state. `drainedMs` therefore includes the observation interval; successful publication times are recorded directly at the store commit counter. No display scan-out or native GPU upload is present. The detached prewarm series feeds independent eligible inputs to `FitWork`; the separate menu test covers title-screen ranking, lower-layer dependencies and menu completion.

### Main-menu warm lifecycle

Run the actual `ClothingWarmMenu59` hooks, ranking, three dependent layers per outfit, worker and disk store for all three versions:

```sh
python tools/fit-cache-validation/menu.py --core . --caller ../caller --output menu-results.json
```

The harness supplies test-only game types, Harmony callback registration, a synthetic catalog and kernel. It measures the owner update plus status draw proxy, layer handoff to the next plan step, new durable commits, and the menu’s final success count and elapsed time. It checks fresh and reopened stores, an intentionally failing second layer, a stalled publication gate, cancellation, clear and a queued save load. Two rounds with different outfit hints check every row’s `Recent` data, including import from UAT and upgrade from the previous schema. The latter stored only a shared hint list, so only its legacy rows use that fallback. Real renderer frames, game patches and assets require host testing. Defaults exercise 8 outfits × 3 layers at a 4 ms target poll interval; the report includes the observed intervals.

## Foreground reads during maintenance and public geometry checks

Run the supplemental suites one at a time so their CPU and I/O loads do not overlap. Use the same paired checkouts as for the frame matrix.

```sh
python3 tools/fit-cache-validation/maintenance.py --core . --caller ../1-Isorimyl-7-3D-neoratkinane --output maintenance.json
python3 tools/fit-cache-validation/envelope.py --core . --caller ../1-Isorimyl-7-3D-neoratkinane --rows 96 --vertices 256 --period-ms 8 --burst 4 --repeats 3 --output envelope.json
python3 tools/fit-cache-validation/rigid.py --core . --caller ../1-Isorimyl-7-3D-neoratkinane --output rigid.json
```

The maintenance suite overlaps live requests with operations on separate records in the same store and process. UAT reads its own existing receipts in the migration control. The envelope suite runs the published triangle-based contact envelope and soft solver on a connected mesh in each build. The rigid suite exercises the public panel kernel on two plates subject to joint clearance with rotation fixed at zero. Both geometry suites compare fitted output across revisions and after a process restart. Native game composition, GPU uploads, transitional rendering and actual player assets still require the game.

For maintenance sampling, the worker and the owner rendezvous once at the first actual archive operation. The batch timer excludes that wait. The overlapping-frame distribution includes only active owner work that actually intersected the batch. A fast UAT receipt scan can finish within a single owner frame. Read the sample count and raw intervals with each percentile. Independent reopen checks cover the foreground stream and every archive record. Reclamation also checks superseded keys miss and all database blob reference counts balance.

### Owner frame attribution

```sh
python3 core/tools/fit-cache-validation/slow_frames.py --core core --caller caller --dotnet dotnet --output owner-frames.json
python3 core/tools/fit-cache-validation/slow_frames.py --core core --caller caller --dotnet dotnet --variants candidate previous --receipt prebuilt --output owner-frames-prebuilt.json
```

Each run offers four fits every 8 ms for 96 synthetic 256-vertex meshes, with three rotated trials per revision. The previous revision here is the public 0595f32 / 94cd7cb pair. The default executes the public receipt calculation, row and visibility rules on a two-layer outfit. The second command uses the precomputed receipt callback from the original envelope benchmark. Both use the actual GarmentEnvelope59, contact solver and managed fitted Part constructors. Mesh properties, bounds, redraw notification and frame cadence use local stand-ins. There is no game renderer, native mesh upload or interprocess messaging in a measured frame.

The JSON retains individual frames, owner/background spans, thread CPU time on Linux, owner and process CLR JIT time, per-generation collections and process GC pause changes. Inclusive child/parent spans overlap. GC and JIT counters also overlap the elapsed spans. Read the active frame sample count with each nearest-rank percentile. The largest value can also be p99 for workloads under 100 frames. First available means the owner retrieved a fitted mesh on redraw. After the empty-store process exits, an independent process verifies all fits from disk. The installed-store variants also reopen the same installation with a second, initially empty save-data directory. The baseline UAT uses its shared save-data directory. The compatibility check compares typed slot UTF-8 bytes against the old serializer for nulls, invalid UTF-16, control characters, supplementary characters, long strings, and signed integer limits after the timed phase.

See [Appearance, engine identity and Windows capture](PRESENTATION.md) for the paired presentation tests, module-only rebuild control and optional game trace.

For a targeted trace of the first consumed fit, run an independent comparison.

```sh
python3 core/tools/fit-cache-validation/slow_frames.py --core core --caller caller --dotnet dotnet --variants previous candidate --first-read-path --output first-read-path.json
```

This optional build binds each read, solve and owner installation to the production sheet key, then retains the spans for the actual first returned row. Each synchronous thread records its own nesting, CPU and CLR JIT time. Subtracting direct children gives exclusive wall duration. The SQLite open, prepare and step probes surround real native calls. Each span still includes the cost of its timing instrumentation. Compare its full-path duration with the independent default runs above. A worker-to-owner gap includes update cadence and scheduler delays. The default build includes none of these additional probes.

```sh
python3 core/tools/fit-cache-validation/slow_frames.py --core core --caller caller --dotnet dotnet --pose-checks-only --output pose-wire.json
```

The pose compatibility fixture seeds real UAT, prior SQLite and current SQLite stores and reopens each in a new candidate process. It checks exact and whitespace-padded JSON null, an empty array, nested pose data and a malformed JSON payload. Accepted wire bytes, pose data and signed-zero geometry must survive unchanged. Invalid pose JSON must miss.

### Migration and owner-frame comparison

```sh
python3 core/tools/fit-cache-validation/migration_frames.py --core core --caller caller --output migration-focus.json
python3 core/tools/fit-cache-validation/migration_frames.py --core core --caller caller --original-direct --output migration-original.json
```

Choose a temporary directory on the filesystem being measured with TMPDIR. Each executable uses the same arrivals and synthetic geometry as the original maintenance comparison, with 96 actor fits of 256 vertices, four arrivals every 8 ms, 48 pre-existing sheet hits and 256 UAT archive files of 1,024 vertices. The external archive and the pre-seeded installation are cloned into fresh isolated directories before every measured process. The OS page cache remains enabled. An independent reopen checks all actor meshes and, following an import, every archive mesh. The earlier pair is 0595f32 / 94cd7cb and the next published pair is d81f557 / 2bbc5c3. Production input hashes also identify the working candidate.

The default runs three repetitions in each order. Forward traverses earlier, current and candidate. Reverse traverses candidate, current and earlier. The three modes rotate between repetitions and reverse with the variant order. Direct migration starts on the original dedicated worker with its rendezvous at the first archive operation. Startup migration calls the real StartMigration from the first measured owner update, observes the actual background task, and includes that call in the owner budget. The control leaves the same archive files in place and skips bulk migration. The historical flag runs only the original direct workload and its original executable probes.

Active-frame statistics include every owner update up to the last available actor. Separate fields retain frame zero, later active updates, the first 24 update opportunities, work inside the initial 384 ms and intervals that actually overlapped migration. The instrumented owner continues pumping past visible delivery until migration and writes finish and at least 48 updates have run. This extra observation time appears in drained time. Per-record availability and write publications remain separately timed. Linux thread CPU and runnable queue counters separate active computation from observed CPU contention. Wall time minus thread CPU can also include blocked time. CLR JIT and GC counters overlap the timed call spans. Nested method times are inclusive unless labelled exclusive.

Migration records per-thread deltas from Linux /proc/thread-self/io. The logical byte counters include a small amount of probe I/O. Kernel read_bytes and write_bytes describe storage I/O charged to the thread. A zero read_bytes value can occur with a warm filesystem cache. Batch scopes cover synchronous iterator operations and exclude asynchronous pacing intervals. The old synchronous worker has one continuous scope. All timings use the public managed worker, store and owner delivery paths. Native mesh upload, GPU rendering and actual game update costs require an installed game.

The [migration comparison](MIGRATION.md) reproduces the overlap p95, worker I/O, cancellation and crash recovery on the two prior V2 pairs and the current candidate.

The concurrent restart and a serialized restart use distinct copies of the same closed measured store. Every concurrent miss is reported with its resulting geometry digest, solve count and commits. The serialized check must retrieve all 96 exact meshes from disk with the same bit digest. A concurrent fallback remains visible and cannot repair the serial check. The matrix retains failures with durabilityPass and concurrentReopenPass fields. A genuine missing slot also writes a closed database copy and the worker counters beside the report.

```sh
python3 core/tools/fit-cache-validation/migration_frames.py --core core --caller caller --modes automatic control --orders both --repeats 1 --disk-pressure --output migration-peer-fsync.json
```

The optional pressure run rotates 64 KiB writes through a separate 2 MiB file and calls fsync on the benchmark filesystem while the measured child process runs. The JSON reports the actual fsync count in each case. It stops before catalogue checks and independent restart verification.

`--light-auto` measures the same startup migration and control with no spans in production methods or individual owner calls. It timestamps each whole update, the call to StartMigration and completion of its actual task. The foreground keeps pumping while publication or import is outstanding. Queue snapshots, periodic RSS sampling and frame pacing follow the end timestamp. No per-thread CPU, JIT, scheduler or procfs probes run within the measured frame. The compressed store, archive and rendered geometry checks use the same independent copies as the detailed comparison.

```sh
python3 core/tools/fit-cache-validation/migration_frames.py --core core --caller caller --versions current candidate --repeats 1 --first-read-path --output migration-first-result.json
```

This separate run matches the actual consumed fit key from request through worker, sqlite3_open_v2, prepare, step, compressed payload, sheet decode, owner install and redraw. Its wall, CPU and CLR JIT values come from the same executing thread. Nested spans overlap. It keeps the historical maintenance workload's simplified envelope and managed mesh stand-in. The separate slow_frames.py benchmark exercises the real public envelope under its contact workload.

### Paired provider comparison after batched migration

Use Python 3.11+ and a .NET SDK on the test host. Set `TMPDIR` to the filesystem to measure and run the commands below from the parent of the public checkouts.

```sh
T=core/tools/fit-cache-validation
python3 "$T/provider_ab.py" --core core --caller caller --repeat-binary --output provider-pair.json
python3 "$T/parallel_writes.py" --core core --caller caller --output simultaneous-writes.json
python3 "$T/migration_frames.py" --core core --caller caller --versions batched candidate --light-auto --output migration-pair-light.json
python3 "$T/migration_frames.py" --core core --caller caller --versions batched candidate --original-direct --output migration-pair-direct.json
```

`batched` refers to a74a8de47c26db3edc95cc3553789c74340cca23 and 4ece315c25fd0fd006dba9a02fa39e930ad2c497. Each command runs both execution orders three times. The provider test records first writes, unchanged writes across process restarts, first-pass and warm reads, worker CPU, owner update costs, first delivered geometry and RSS. A duplicate must leave the installation files unchanged in content, size and modification time. The soft fixture uses the public solver and envelope with synthetic contact rings. The panel fixture runs the production queue, install and storage paths with a known kernel that modifies a vertex. The clock stops before each frame's sleep or yield. CPU and JIT counters are collected at the update boundaries.

Both provider builds share an independently compiled engine marker. A new profile reuses the same mod installation, and cross-version reopen checks actual disk-hit counts and the exact positions/normals digest. The historical direct and automatic migration comparisons retain their respective earlier estimators and archive fixture. Capture native Unity upload, presentation and GPU timing in an installed game.

The separate `rigid` result in each paired trial runs the public rigid kernel, FitWork and prepared envelope on up to twelve pairs of overlapping 10×10 plates. Its first-arrival burst, owner timings, CPU, RSS, joint clearance and position/normal/envelope digest are recorded independently of the 96-item queue fixture.

The public-write test holds a genuine SQLite exclusive lock while the caller verifies a duplicate, then releases it before publication or keeps it through the real write. It exercises identical keys, new keys, cancellation and clear. A separate pair of fresh processes races on the same and on distinct slots. The report retains every first-attempt acknowledgement, checks it against actual installed keys, and reopens after replaying any work that explicitly failed.

In a second lock fixture the first caller observes a miss. A peer commits and a third connection holds a WAL write transaction through the first caller's return. The fixture verifies the exact geometry on independent reopen and checks the caller's commit counter. A successful acknowledgement requires identical geometry from the same generation. The other cases give the peer different geometry under the same key, cancel the call, or advance the generation. The optional provider `--repeat-binary` run samples both trial labels against the same executable to quantify ordinary timing variation.

For the installation-space ledger, million-outfit expansion, Windows cohort inspection and paired latency regressions, see [SPACE.md](SPACE.md).

For the paired receipt layout, old-caller rollback, verified high- and low-reuse fixtures, and end-to-end first delivery on million-outfit stores, see [METADATA.md](METADATA.md).

The [foreground handoff protocol](FOREGROUND_TAIL.md) reproduces the million-outfit, changing-history provider comparison in fresh processes, with both execution orders, file-page residency controls, distinct solved garments and automatic import. The [stopped-store maintenance guide](../fit-cache-maintenance/README.md) covers optional packing and the reversible prefix index. Use `history_blocks.py --help` for the separate history grouping experiment. Its files are research outputs and cannot be opened by the game.

## Apparel integration UAT

The cache port is based on Stereoisomer `00096011a00ba23bb57d876812c9c96cce39c1aa` and provider `5126839fd92cb984569fc9a7d41723572f21e9ce`. For a cache-only comparison, the intermediate port commits are `756257cd4884f773794bf51d49e8658726d3c7a6` and `bda3249efd6f4c6be6aa9fc55d3bed89a9ed28ed`. The unchanged UAT stores per-fit files under the player's save-data root. Automatic import exists only on the port and later. Use the same player directory in legacy cross-save trials.

- [Low-reuse foreground and allocation controls](ALLOCATION_HANDOFF.md)
- [Bit-exact garment envelope directions, full layered timing and lifetime controls](ENVELOPE_RAYS.md)
- [Concurrent import, owner waits and positive controls](IMPORT_WAITS.md)
- [Stopped-store index, rollback and changing-history writes](../fit-cache-maintenance/README.md)

The presentation driver includes a real UAT slot-chronology comparison with inverse controls. Run from the common parent of the two checkouts:

~~~sh
python3 core/tools/fit-cache-validation/presentation.py --core core --caller caller --uat --dotnet dotnet --output presentation.json
~~~

For the historical pre-fix visual control, a fresh clone may lack the original feature history after the rebase. Fetch the source tips by SHA once in that case:

~~~sh
git -C core fetch origin 8c81391c6b752acd5218503ea6b3ccd4cc75ac2a
git -C caller fetch origin 1bef4d63f52ecd6ed9534f2047a4eb0bdb08f8f7
~~~

Check the paired package's startup contract against both public baselines with `python3 core/tools/fit-cache-validation/package_pair.py --core core --caller caller --output startup-pair.json`. The former core has the cache methods but predates the UAT wear chronology used by the rebased caller.
