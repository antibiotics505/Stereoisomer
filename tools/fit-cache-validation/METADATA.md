# Receipt storage and first-frame comparisons

The paired source baseline is Stereoisomer `1070cde389925970edeab80b52c786ef33500730` with the caller `54a4a6de225d9a012ff1f5b8de5957ad77ab1bed`. Keep both Git histories. The commands below assume their working trees are named `core` and `caller`. Use an empty work directory on the volume being measured, Python 3.12+, SQLite with dbstat, libbrotli and a .NET 9 SDK. The source comparisons run offline. [CORPUS.md](CORPUS.md) describes the available public geometry fixtures, solver kernels and missing installed game assets.

## What the provider writes

The caller owns the receipt format. A stored receipt keeps the full signature, supported-format flag, shape, ordered garments, context and signed slot index. When the target is exactly one of the ordered names, a short index can represent it. If the slot index identifies that same occurrence, one index serves both purposes. A second form preserves an arbitrary signed index and names the matching member separately. The writer uses the shorter form only when it saves bytes. Targets outside the list use the original descriptor. The reader checks the reconstructed slot against its full SHA-256 address. The core still treats the descriptor as opaque bytes and authenticates them in the row stamp. Read-time reconstruction is needed for receipt enumeration. The geometry hit path continues to authenticate the stored descriptor in place.

Existing V2 hits retain their bytes. V1 imports keep the original descriptor to restore a missing schema-1 history using its exact metadata. Each receipt retains its own ordered history. Install ownership, reset epochs, engine identity, public methods and storage schema are unchanged. A second caller change skips sorting visual rules when none of the worn items can hide anything. When a hiding rule is present, the original resolver selects the visible items. The validation includes duplicates, order, priorities, hidden chains and independent output arrays.

The older caller can still load geometry with a short descriptor. Its menu skips short descriptors. Upgrading again restores their visibility. For a rollback that also requires the old menu, create a new legacy-readable copy from a **stopped**, checkpointed provider database. This offline tool reads the source, checks every decoded row with the current caller, expands receipts on a private copy, then uses the previous caller to verify all row keys, decoded geometry, receipts and ordered histories before exposing the output file. Existing output names are refused.

~~~sh
T=core/tools/fit-cache-validation
python3 "$T/export_previous_receipts.py" --core core --caller caller \
  --source /path/to/stopped/ClothingFitCache59/fits.sqlite3 --output /path/to/new-copy.sqlite3
~~~

## Real writer and compatibility checks

~~~sh
W="$PWD/receipt-study"
T=core/tools/fit-cache-validation
mkdir -p "$W"
python3 "$T/storage_corpus.py" --core core --caller caller --candidate --complete-outfits --sweep 192 --output-dir "$W/corpus"
python3 "$T/storage_corpus.py" --core core --caller caller --candidate --sweep 2240 --output-dir "$W/large"
python3 "$T/metadata_replay.py" --core core --caller caller --work "$W/replay" --output "$W/production.json" \
  --sample complete="$W/corpus/complete" --sample wardrobe="$W/corpus" \
  --sample smallContours="$W/corpus/sweep" --sample contours="$W/large/sweep"
python3 "$T/solver_parity.py" --core core --caller caller --sweep 2240 --work "$W/paired-solves" --output "$W/solvers.json"
python3 "$T/receipt_compat.py" --core core --caller caller --output "$W/compat.json"
python3 "$T/presentation.py" --core core --caller caller --output "$W/presentation.json"
python3 "$T/visibility_rules.py" --caller caller > "$W/visibility.json"
python3 "$T/migration_crash.py" --core core --caller caller --output "$W/crash.json"
python3 "$T/run.py" --core core --caller caller --task regression --output "$W/regression.json"
~~~

The paired solver run uses identical generated mesh inputs and a common engine marker. It compares every accepted vector stream, slot, signature, ordered history and rejection record. The replay uses public soft/rigid solver outputs and real V2 writes, authentic UAT V1 files and the automatic importer. Its reopens use a fresh process and save-data root. Duplicate publications in the small direct cohorts must leave file contents and modification time unchanged. `receipt_compat.py` includes old-reader downgrade followed by upgrade, arbitrary signed indices, unsupported receipts, and the targeted and bulk schema-1 history repairs. The presentation harness checks the retained outfit and rejection of late results across cancellation and load. Windows renderer acceptance remains a separate test.

## Scale and reuse

Use identical complete solver inputs in each arm. Both sides already use compact geometry and histories. Only the candidate uses the new receipt. The partial matrix varies history cadence, displayed-name reuse and shared versus observed solver output independently. The larger capacities reuse underlying solver templates. The changing-history run creates a new ordered snapshot per outfit. The held-history run models batch pre-solving with the same history snapshot throughout. These are separate workload hypotheses.

~~~bash
for arm in prior candidate; do
  receipt=()
  if [[ $arm == candidate ]]; then receipt+=(--compact-receipt); fi
  input="$W/replay/complete/$arm-direct/install/ClothingFitCache59/fits.sqlite3"
  large="$W/replay/contours/$arm-direct/install/ClothingFitCache59/fits.sqlite3"
  python3 "$T/outfit_scale.py" --manifest "$W/corpus/complete/manifest.json" --source-db "$input" \
    --compact-history "${receipt[@]}" --tiers 10000 100000 1000000 --samples-per-tier 32 \
    --work "$W/$arm-changing" --output "$W/$arm-changing.json"
  python3 "$T/outfit_scale.py" --manifest "$W/large/sweep/manifest.json" --source-db "$large" \
    --compact-history "${receipt[@]}" --distinct-apparel --history-cadence 0 --samples-per-tier 32 \
    --tiers 10000 100000 1000000 3000000 5000000 10000000 --work "$W/$arm-held" --output "$W/$arm-held.json"
  python3 "$T/reuse_matrix.py" --manifest "$W/large/sweep/manifest.json" --source-db "$large" \
    --compact-history "${receipt[@]}" --work "$W/$arm-matrix" --output "$W/$arm-matrix.json"
  python3 "$T/outfit_scale_verify.py" --core core --caller caller --store "$W/$arm-changing" \
    --report "$W/$arm-changing.json" --corpus "$W/corpus/complete"
  python3 "$T/outfit_scale_verify.py" --core core --caller caller --store "$W/$arm-held" \
    --report "$W/$arm-held.json" --corpus "$W/large/sweep"
done
python3 "$T/index_layout.py" --store "$W/prior-changing/fits.sqlite3" --work "$W/index" --output "$W/index.json"
python3 "$T/history_layouts.py" --database changing "$W/prior-changing/fits.sqlite3" \
  --database observed "$W/replay/contours/prior-direct/install/ClothingFitCache59/fits.sqlite3" --output "$W/history.json"
~~~

The index comparison materializes complete object catalogues with 32-, 8- and 4-byte lookup keys. It retains full digest equality and forces prefix collisions and misses. Compare the plan for an unmodified old writer as well as physical allocation. The history experiment measures individually reversible encodings of the same snapshots; run it separately from frame measurements.

## End-to-end latency

Keep the measured volume and CPU free of capacity builds during timing. In the historical series a fresh process requests 96 sheets of 256 vertices with four arrivals per eight milliseconds. A cross-save process must hit the install database on all 96 target rows. The automatic importer consumes 256 UAT files while foreground work reads 48 installed hits and computes 48 missing fits. The baseline and candidate each build their own store and use their own full provider, with one identical IsoRim marker. The harness verifies geometry and per-row receipt results on reopen.

~~~sh
python3 "$T/cold_owner.py" --core core --caller caller --work "$W/owner" --historical \
  --controls primary --orders both --repeats 3 --output "$W/owner-original.json"
python3 "$T/cold_owner.py" --core core --caller caller --work "$W/owner" --reuse-build \
  --controls factorial --orders both --repeats 3 --output "$W/owner-controls.json"
mkdir -p "$W/tmp"
TMPDIR="$W/tmp" python3 "$T/migration_frames.py" --core core --caller caller --versions receiptBaseline candidate \
  --original-direct --orders both --repeats 3 --output "$W/migration-direct.json"
python3 "$T/large_owner.py" --build "$W/owner" --work "$W/large-owner" \
  --previous "$W/prior-changing/fits.sqlite3" --candidate "$W/candidate-changing/fits.sqlite3" --output "$W/large-owner.json"
python3 "$T/large_owner.py" --build "$W/owner" --work "$W/large-owner" --use-prepared --disk-pressure --pages evict --repeats 2 \
  --previous "$W/prior-changing/fits.sqlite3" --candidate "$W/candidate-changing/fits.sqlite3" --output "$W/large-owner-pressure.json"
~~~

See [COLD_OWNER.md](COLD_OWNER.md) for the full-envelope migration run, isolated visibility-selector test, identical-binary control and standalone writer. The factorial series independently varies the process prelude and file-page residency. Priming runs complete fits, then hits, against disposable assets and a separate install in the same process. The timed target starts with new assets and a new store. Mincore observes the OS page-cache treatment when available. A fresh process can still use warm runtime and device pages. Read the unprimed first owner update and first complete managed delivery alongside pooled active frames, per-run percentiles, fixed first 24 frames and individual migration batches overlapping those frames. The larger-store handoff seeds the same 96 genuine target requests through the ordinary caller into copies of the scale databases. No profile contains a cache. The real Windows acceptance test must additionally capture NTFS allocation, winsqlite3, on-screen Waylith/Vulkan delivery, actual frame times and installed wardrobe distributions.
