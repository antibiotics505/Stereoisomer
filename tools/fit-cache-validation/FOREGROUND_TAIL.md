# Foreground handoff on changing-history stores

Use Python 3.12, .NET 9, Linux with thread schedstat and mincore, and two public Git clones called core and caller. Put work and profiles on the measured filesystem. The preceding candidate is pinned by both full SHAs. The accepted subset uses three source garment grids, 96 different support shapes and 96 nonidentity low-reuse outputs. Rejected solves and general player distributions are outside this cohort. An end-to-end trial starts an independent process and a new save-data directory. The probes use public code for slot/receipt selection, the asynchronous read, soft solve, envelope, managed mesh construction, completion and redraw. Host meshes and draw callbacks use doubles. Frame work excludes the simulated update sleep, process creation, preloaded asset construction and GPU presentation.

Produce the 2,240-per-solver contour corpus as described in METADATA.md, retaining the sweep manifest **and its vector blobs**. Set PREVIOUS_DB and CANDIDATE_DB to separately prepared, closed, equivalent million-outfit changing-history databases. The catalogue construction is in SPACE.md. For the current physical-layout comparison the previous database is the schema-2 compact-receipt catalogue and the candidate is its logically identical compacted copy. Set WORK to an empty directory on the volume and EVIDENCE to a report directory. Use an otherwise idle machine during timing.

~~~bash
T=core/tools/fit-cache-validation
mkdir -p "$WORK" "$EVIDENCE"
args=(--core core --caller caller --work "$WORK/owner" --dotnet dotnet)
python3 "$T/cold_owner.py" "${args[@]}" --baseline-refs \
  bb484c5c511eb3c5daf34ce7e34e992861171f1e aad3616c2c5942fbe758f4b494d993c6b77348a8 --build-only
large=(--build "$WORK/owner" --work "$WORK/million" --previous "$PREVIOUS_DB" --candidate "$CANDIDATE_DB" \
  --manifest "$CONTOUR_MANIFEST" --output "$EVIDENCE/million.json" --dotnet dotnet)
python3 "$T/foreground_tail.py" "${large[@]}" --prepare baseline candidate
python3 "$T/foreground_tail.py" "${large[@]}" --repeats 3
python3 "$T/cold_owner.py" "${args[@]}" --reuse-build --historical --controls primary \
  --scenarios automatic cold cross --repeats 3 --orders both --output "$EVIDENCE/historical.json"
python3 "$T/cold_owner.py" "${args[@]}" --reuse-build --full-migration --controls factorial \
  --scenarios automatic --repeats 3 --orders both --record-hit-shortfall --output "$EVIDENCE/full-migration.json"
python3 "$T/cold_owner.py" "${args[@]}" --reuse-build --public-worker --repeats 3 --output "$EVIDENCE/worker.json"
~~~

The previous historical cross profile exercises 96 independent slots with one repeated mesh pair. The large-store driver exercises those and a disjoint set of 96 independently solved public contour results, 192, 608 or 768 vertices around 1,200-vertex supports. The latter takes 104 evenly spaced witnesses in manifest order after de-duplicating accepted soft result bytes. The last eight condition a different process-local store only for designated prelude trials. The test validates all 96 measured vectors against the corpus blobs as an independent oracle. Registrations reconstruct the identical triangles for both the fixture mesh and managed topology.

Each arm seeds the actual producer into its own small store and its own million-outfit store. A serial seed captures a different encounter history for each low-reuse row. A fresh asynchronous re-open validates the geometry digest, zero writes and independently stored key/receipt/history fields. A stored geometry packet may differ between the two sizes when an existing catalogue offers a shared basis; decoded result bytes are the comparison. Slots in the high- and low-reuse populations are disjoint. No profile retains any cache.

Three AB and three BA trials measure each arm in each condition. The high-reuse condition uses the unchanged uninstrumented gate executable (its original runtime counters remain). Its warm-page crossover exchanges the underlying installations while keeping provider binaries independently frozen; this separates physical packing from runtime changes on an identical target set. Low-reuse trials run the actual new or old provider through the probe build. Warm versus evicted pages are controlled and verified before launch. Warming does not clear or govern the device cache, CLR image pages or host load. Same-process priming executes eight independent solves followed by eight verified hits before opening the measured store. It changes JIT, thread-pool and runtime state together. A busy-disk condition runs a same-volume fsync peer only during the measured process. The empty-install condition verifies 96 new solves and commits and 96 asynchronous hits on a subsequent fresh save with zero extra commits.

The full-provider automatic archive comparison offers the same 48 hits and 48 misses while importing 256 actual V1 files; it requires complete independent re-open and exact receipts and historical snapshots. Per-frame archive segment intersections, first genuine read/write operations, worker and owner CPU and runnable waits, process/owner JIT, GC and launch/finish are in the raw reports. Source-driven timing cannot establish Windows winsqlite3, physical NTFS allocation or final on-screen frame times.

## Optional schema-3 and false-miss controls

Make a private copy of the schema-2 million store with the stock provider subpath, then run the stopped-store maintenance command to opt into the prefix layout. Use that verified copy as CANDIDATE_DB in a fresh large work directory. `--prepare candidate` creates the schema-3 public-producer seed. At measurement time set `--baseline-seed "$WORK/million/baseline" --prefix-subset --skip-layout-crossover`; the baseline executable uses that unchanged private schema-2 store and the candidate executable uses its own converted store. The script verifies fixture and database hashes before reporting. Both arms re-open an independent game profile for each run. The subset covers original warm pages and distinct warm, distinct evicted, primed warm, and same-disk fsync.

The full-provider migration experiment also accepts `--candidate-prefix --record-hit-shortfall --controls primary`. It converts only the candidate 48-hit template before controlling file residency and starting the timed process. Probe output records the actual version experiment and whether each trial achieved its specified hit/miss mix. `--record-hit-shortfall` preserves an unexpected recomputation as a failed hit-mix check and still requires all durable rows, exact post-load geometry and per-row history. The default guard stops on the first shortfall. The million-store all-hit handoff requires all 96 disk hits. The opt-in shortfall control in the cold-owner experiment retains an unexpected recomputation during first re-open and checks a second fresh profile independently.

On the stopped version-2 store, use `python3 core/tools/fit-cache-maintenance/compact_store.py "$CANDIDATE_DB" --layout prefix`. The tiny full-provider migration cases perform this conversion on their own temporary copies. The mixed full-provider warm-page test uses three AB and three BA pairs. The primary historical light migration and the diagnostic full-envelope series have different instrumentation and inputs; retain both estimators.

## Concurrent public contour targets on the large catalogue

The combined case offers the 96 verified low-reuse contour witnesses with even rows already persisted and odd rows absent. It starts the real automatic migration entrance on the initial update and provides 256 V1 archive rows in the fresh save. Set PREFIX_DB to the explicitly converted, closed database. The program captures the history actually submitted for every newly persisted live record and checks every original history remains intact before re-opening the store. There are separate counters for wrong hit/miss counts, lack of an observed intersecting frame, untracked/pending writes and first reopening failures; inspect those alongside the timings. Changes to live history scheduling can change how many distinct snapshots the 48 new rows share.

~~~bash
combined=(--build "$WORK/owner" --work "$WORK/combined" --previous "$PREVIOUS_DB" --candidate "$PREFIX_DB"
  --manifest "$CONTOUR_MANIFEST" --output "$EVIDENCE/combined.json" --dotnet dotnet)
python3 "$T/contour_migration.py" "${combined[@]}" --prepare
python3 "$T/contour_migration.py" "${combined[@]}" --repeats 2
~~~

Run the full-provider migration command above first to build its provider-specific driver and templates. Each measured trial copies one million-row seed into a temporary game installation and discards it after verifying results. Allow disk space for both seeds and one additional temporary installation. A 47/49 result is one unnecessary recomputation even if the persisted row was already present, its history is unchanged, and the clean re-open later succeeds. The cold-owner opt-in records a failed first reopen independently of a second clean profile. Geometry mismatches and a second failed verification stop that experiment.

A subsequent read/connection-only hotfix can be exercised on exactly the same on-disk seeds. Build a fresh cold-owner tree from the updated sources first. Pass `--retest-candidate "$OLD_WORK/million/candidate"` to the new large-work directory instead of preparing new rows. The driver builds new consumer executables, verifies the entire closed file and contour manifest hashes, and re-opens all 96 original shared and distinct results without rewriting the file. Pass the original baseline with `--baseline-seed` for the timed run. For the combined experiment run `--retest-seed "$OLD_WORK/combined"` once in a new work directory after preparing its new full-provider driver, then measure there. Every mixed trial takes its own writable snapshot. Both producer and reader identities are retained. Use fresh producer preparation to test changes to the writer or format.

For the corrected worker connection test, keep the preceding B seed directories and start a fresh C build. Set OLD_V2, OLD_V3 and OLD_COMBINED to the matching preserved roots. Set BASELINE_SEED to the public pinned baseline's validated seed directory. The drivers check the previous producer and the new consumer separately.

~~~bash
cowner=(--core core --caller caller --work "$WORK/c-owner" --dotnet dotnet)
python3 "$T/cold_owner.py" "${cowner[@]}" --baseline-refs \
  bb484c5c511eb3c5daf34ce7e34e992861171f1e aad3616c2c5942fbe758f4b494d993c6b77348a8 --build-only
python3 "$T/cold_owner.py" "${cowner[@]}" --reuse-build --full-migration --scenarios automatic --build-only
base=(--build "$WORK/c-owner" --previous "$PREVIOUS_DB" --manifest "$CONTOUR_MANIFEST"
  --baseline-seed "$BASELINE_SEED" --dotnet dotnet)
cv2=("${base[@]}" --work "$WORK/c-v2" --candidate "$CANDIDATE_DB" --output "$EVIDENCE/c-v2.json")
cv3=("${base[@]}" --work "$WORK/c-v3" --candidate "$PREFIX_DB" --output "$EVIDENCE/c-v3.json")
python3 "$T/foreground_tail.py" "${cv2[@]}" --retest-candidate "$OLD_V2/candidate"
python3 "$T/foreground_tail.py" "${cv3[@]}" --retest-candidate "$OLD_V3/candidate"
python3 "$T/foreground_tail.py" "${cv2[@]}" --repeats 3
python3 "$T/foreground_tail.py" "${cv3[@]}" --repeats 3 --prefix-subset --skip-layout-crossover
cc=(--build "$WORK/c-owner" --work "$WORK/c-combined" --previous "$PREVIOUS_DB"
 --candidate "$PREFIX_DB" --manifest "$CONTOUR_MANIFEST" --output "$EVIDENCE/c-combined.json" --dotnet dotnet)
python3 "$T/contour_migration.py" "${cc[@]}" --retest-seed "$OLD_COMBINED"
python3 "$T/contour_migration.py" "${cc[@]}" --repeats 3
co=("${cowner[@]}" --reuse-build --orders both --repeats 3 --record-hit-shortfall)
python3 "$T/cold_owner.py" "${co[@]}" --full-migration --scenarios automatic --controls factorial --output "$EVIDENCE/c-migration.json"
python3 "$T/cold_owner.py" "${co[@]}" --full-migration --scenarios automatic --controls primary --candidate-prefix --output "$EVIDENCE/c-v3-migration.json"
python3 "$T/cold_owner.py" "${co[@]}" --historical --controls primary --scenarios cross automatic cold --output "$EVIDENCE/c-historical.json"
python3 "$T/cold_owner.py" "${co[@]}" --public-worker --output "$EVIDENCE/c-worker.json"
~~~
