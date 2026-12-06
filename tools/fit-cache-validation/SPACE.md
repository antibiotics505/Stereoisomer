# Apparel cache capacity and foreground validation

Use the paired `perf/apparel-fit-cache-storage` branches. The performance baseline is Stereoisomer `a74a8de47c26db3edc95cc3553789c74340cca23` with provider `4ece315c25fd0fd006dba9a02fa39e930ad2c497`. The UAT source and writer pins, asset inventory, solver inputs and failure counts are documented in [CORPUS.md](CORPUS.md).

## Measure storage

Run from the parent of the two repository directories. Pick an unused directory on the volume under test. The Linux scale driver needs Python 3.12+, standard SQLite with `dbstat`, and libbrotlienc. The managed runners use the .NET SDK, with no NuGet downloads.

```bash
T=core/tools/fit-cache-validation
W="$PWD/space-verification"
python3 "$T/storage_corpus.py" --core core --caller caller --dotnet dotnet --output-dir "$W/corpus" --candidate
python3 "$T/geometry_layout.py" --core core --corpus "$W/corpus" --dotnet dotnet --output "$W/layout.json"
for version in prior candidate; do
  compact=()
  if [[ $version == candidate ]]; then compact=(--compact-history); fi
  python3 "$T/outfit_scale.py" --manifest "$W/corpus/manifest.json" \
    --source-db "$W/corpus/replay/$version/direct/install/ClothingFitCache59/fits.sqlite3" \
    --work "$W/$version" --output "$W/$version.json" "${compact[@]}"
  python3 "$T/outfit_scale_verify.py" --core core --caller caller --dotnet dotnet \
    --store "$W/$version" --report "$W/$version.json" --corpus "$W/corpus"
  python3 "$T/installed_ledger.py" --store "$version=$W/$version/fits.sqlite3" > "$W/slots-$version.json"
done
```

The expansion cycles through fully solved layered wardrobes from the same manifest. Each round selects a garment alias from eight names and adds two non-solving outer cosmetics from two 512-name vocabularies. A permutation visits distinct name triples for each template. Names are finite and shared across outfits. The other layers and pose stay fixed. Aliases have controlled key/signature derivations and share the measured source/result geometry. No input in this expansion impersonates another installed species. Per-outfit receipt snapshots carry the last twelve encountered outfits; the shared menu retains the last 64. The stored bodies come directly from each provider's committed output. Geometry packets are interned once. Per-row addresses, stamps, references, histories and the provider's schema are materialized in SQLite. Data is inserted in batches for capacity measurement. The work queue, durable per-operation latency and Unity frame scheduling are measured separately.

At each tier the tool truncates the WAL before reporting logical size, allocated bytes, B-tree pages, page slack and freelist. Its WAL high-water samples are taken at batch commits. Use the 2 ms file sampling around actual production direct writes and V1 imports from `storage_corpus.py` for gameplay-path journal peaks. An independent process subsequently verifies selected fits and receipts through unmodified production methods. The installed ledger counts distinct saved outfit descriptors and fingerprints the ordered addresses, keys, formats and receipts. That fingerprint measures matching inputs and receipt metadata. The production decoder compares geometry and per-row history separately.

## Measure foreground and background work

Run the timing programs separately from bulk capacity generation on an idle volume. A forward and reverse order with three repeats yields six processes per arm and scenario.

```bash
python3 "$T/provider_ab.py" --core core --caller caller --repeats 3 --output "$W/provider.json"
python3 "$T/migration_frames.py" --core core --caller caller --versions batched candidate --repeats 3 --orders both --light-auto --output "$W/automatic.json"
python3 "$T/migration_frames.py" --core core --caller caller --versions batched candidate --repeats 3 --orders both --original-direct --output "$W/direct.json"
python3 "$T/migration_crash.py" --core core --caller caller --output "$W/crash.json"
```

The frame harness runs public store, fitting, migration and managed handoff code. It observes when a complete part can be installed, owner-thread elapsed/CPU time and background work. The policy of retaining the last legal visible outfit, exact input/engine identity, guarded epochs and installation-local storage still applies.

## Measure a stopped Windows install

For each controlled cohort on the owner's machine, close RimWorld cleanly. Measure the installation-local `ClothingFitCache59/fits.sqlite3` from each arm with the same outfit sequence, body/pose, assets and save transitions. Windows uses allocated file bytes from `GetFileInformationByHandleEx`. The script emits aggregate counts and a workload fingerprint without names, paths or meshes. Labels are supplied by the operator. A single shared store contains no general record of species in its slot descriptor; group by actual controlled test cohorts.

```powershell
python core/tools/fit-cache-validation/installed_ledger.py --store "before=C:\test-before\ClothingFitCache59\fits.sqlite3" --store "candidate=C:\test-after\ClothingFitCache59\fits.sqlite3"
```

For an additional local full, row-by-row comparison of verified keys, decoded geometry, receipts and historical snapshots on clean offline copies, see [the stopped-store comparison](CORPUS.md#compare-stopped-installed-cohorts-locally).

For live Windows timing, use the opt-in trace overlay described in [PRESENTATION.md](PRESENTATION.md) and [MIGRATION.md](MIGRATION.md). Record the first visible correct outfit, real Unity mesh installation/render submission, owner wall/CPU time, GC, background codec and SQLite work, queue depth, RSS and simultaneous WAL/legacy disk allocation. Keep the genuine IsoRim assembly fixed for reuse tests. Include a separate changed-MVID run for invalidation, rapid changes during migration, save switching and a busy disk. The original 46.35 ms frame and 58.18 ms first part require the same estimator and process-cold setup for comparison.

## Capacity observed in the managed source fixture

The two public CPU solvers ran against generated garment/body geometry. Of 86 layered wardrobes, 55 passed all 79 layers, seven retained 13 successful prefix layers, and 24 had no persisted result. Each row below is allocated bytes on ext4 after the writer closed. The larger support-shape sweep attempted 4,480 independent fits, accepted 4,015 and produced 3,869 distinct result buffers.

| Actual provider writes | Previous pair | Candidate | Allocation saved |
| --- | ---: | ---: | ---: |
| 55 complete outfits / 79 layers | 339,968 | 282,624 | 57,344 |
| All 92 committed layers | 368,640 | 311,296 | 57,344 |
| 348 fits with continuously varied supports | 1,736,704 | 1,572,864 | 163,840 |
| 4,015 fits with continuously varied supports | 18,976,768 | 17,162,240 | 1,814,528 |
| UAT automatic import, same 92 rows | 401,408 | 319,488 | 81,920 |
| UAT automatic import, same 348 rows | 2,363,392 | 1,900,544 | 462,848 |

Source-relative word differences and twelve byte lanes are reversible bit operations on the IEEE byte stream. The writer compares complete Brotli packets, including a full, source-free alternative. It looks up authenticated packet candidates by SHA-256 inside one transaction. An existing equivalent encoding wins before allocating a new object. A release mixing active old and new writers can contain both representations. Existing V2 rows are read in place. Background V1 imports can select a smaller absolute representation; the single-file compatibility path retains the previous encoder. An opted-in, previously unseen history may use a smaller standard Brotli packet. The value returned by the provider for each receipt is preserved.

The 55-template expansion physically stored 1,000,000 distinct outfits and 1,436,364 fits. Allocated bytes changed from **729,874,432** to **717,475,840**. The initial geometry-only experiment measured 729,948,160 bytes. The final candidate's million-outfit catalog contained 192,904 bytes of unique geometry and basis packets, 187,196,015 bytes of unique history packets, 184,746,777 bytes of receipt descriptors and 139,327,308 bytes of address/key/authentication columns. Other bytes include object digests, indexes, references, page structures and slack. Page slack is already included in file sizes.

For the same high-reuse workload, 717.48 allocated bytes per outfit projects to **3.59 GB at five million** and **7.17 GB at ten million**, using decimal GB. Storage also depends on the fraction of genuinely new solver outputs. In the 4,015-fit sweep, candidate soft geometry averaged 8,323 encoded bytes per distinct result (p95 11,529); rigid geometry averaged 58 (p95 69). The small templates share source assets. New, larger, less compressible sources, different histories, poses or higher layer counts can raise these values. A cache of every valid result needs more space as distinct information accumulates.

The 92-row automatic migration sampled 1,630,208 bytes of old and new files plus sidecars at peak for the previous provider and 1,474,560 for the candidate. Another independent run measured 1,437,696 and 1,556,480 bytes respectively. The final 348-row run observed 4,685,824 bytes in both arms. A 2 ms directory sampler may miss a shorter peak. Journal pages recycle and old files retire only after durable commit.

## Sensitivity to how an outfit is counted

The first million-outfit run counts the provider's full shape and ordered garment identity. It has 254,546 different garment lists when the shape is dropped. A second million-outfit A/B starts from the 4,015 completed single-layer contour fits above. Its two generated outer cosmetic names are disjoint across otherwise identical garment lists. There are **one million distinct ordered garment lists** in both arms. At one million fits, ext4 allocated **635,174,912 / 624,848,896 bytes** for the previous/candidate pairs. This workload draws from 3,869 measured distinct solver outputs. It does not represent one million independently solved meshes.

To reproduce the second curve, generate the corpus with `--sweep 2240 --candidate` under a fresh directory, set the manifest and source DB paths in the scale command to its `sweep` subdirectory, and add `--distinct-apparel --tiers 10000 100000 1000000` in both arms. Select `--compact-history` for the candidate. All base templates are visited by the first reported tier. Under the observed one-layer reuse pattern, a straight-line extrapolation gives 6.25 GB at ten million outfits. A wider mix of sources, a larger number of solving layers and fewer shared outputs are independent pressures on size.

Synchronous public writers without a source retain the previous single-pass wire encoder. Source-aware and game-queued publications can use the alternative representations. A weak, per-store memo can reuse the most recent set of precomputed geometry packets when input bytes match. SQLite object membership, receipt, key and epoch are checked anew for each transaction.

## Measure receipt representation against the preceding provider

The receipt comparison starts from core `1070cde389925970edeab80b52c786ef33500730` and provider `54a4a6de225d9a012ff1f5b8de5957ad77ab1bed`. Select the same closed source installation and manifest for each arm. Use the 2,240-input-per-solver sweep for the standalone 4,015-fit pool, or the complete layered wardrobes for the changing-history million-outfit comparison. Both arms below use the preceding provider's quality-5 option for eligible histories. Only the receipt representation differs.

```bash
T=core/tools/fit-cache-validation
C="$W/corpus/sweep"
SRC="$C/replay/candidate/direct/install/ClothingFitCache59/fits.sqlite3"
for version in previous candidate; do
  flags=()
  if [[ $version == candidate ]]; then flags=(--compact-receipt); fi
  python3 "$T/reuse_matrix.py" --manifest "$C/manifest.json" --source-db "$SRC" \
    --work "$W/matrix-$version" --output "$W/matrix-$version.json" \
    --compact-history "${flags[@]}" --tiers 10000 100000
  python3 "$T/outfit_scale.py" --manifest "$C/manifest.json" --source-db "$SRC" \
    --work "$W/held-$version" --output "$W/held-$version.json" --distinct-apparel \
    --compact-history "${flags[@]}" --history-cadence 0 --cache-mib 1200 \
    --samples-per-tier 24 --tiers 10000 100000 1000000 3000000 5000000 10000000
  python3 "$T/outfit_scale_verify.py" --core core --caller caller --corpus "$C" \
    --store "$W/held-$version" --report "$W/held-$version.json"
done
python3 "$T/scale_compare.py" --old "$W/held-previous/fits.sqlite3" \
  --new "$W/held-candidate/fits.sqlite3" --old-report "$W/held-previous.json" \
  --new-report "$W/held-candidate.json" --output "$W/held-verified.json"
```

The eight matrix arms vary three independent inputs. Geometry either shares one measured result per source mesh or uses each measured solved result. The recent list either stays fixed throughout a prewarm or changes at each outfit. Garment aliases either share a vocabulary or receive an additional unique 32-hex-character suffix. At the first tier every complete wardrobe contributes its measured results once. Later tiers repeat that geometry pool at distinct outfit addresses. The fixed-history ten-million fixture materializes distinct ordered garment lists while sharing one observed twelve-outfit snapshot. The changing-history fixture records a new snapshot per outfit.

Each tier includes allocated and logical bytes, fit count, receipt bytes, history bytes, address/key/authentication column bytes, B-tree page usage and unfilled space. The table-level figures and the column-level figures describe overlapping allocations. The production-reader verifier checks panel arrays, reconstructed sheet wires including their keys and SHA-256, per-row receipts, history, and zero writes. It also compares each selected physical receipt to the applicable production writer. An optional `--case STORE REPORT` checks several fixtures with the same managed executable. The pair comparison independently checks every row's authentication, all packet bytes, all reference counts, receipt fields and logical input fingerprint. Its identical object ID/order requirement is specific to the matched capacity experiment.

To extend a measured changing-history fixture, make a private copy of its closed database and tier report, then rerun `outfit_scale.py` with the original options, `--resume`, and higher tiers. The loader checks the manifest digest, earlier witnesses, counts and last committed history before appending the next complete outfit. A historical tier report without a manifest digest needs a fresh build for matched comparisons. Two managed solver builds can return identical geometry and receipts while the engine identity changes some input keys. Passing `--pause-file PATH` lets an offline run yield at a committed batch boundary during an independent latency trial.
