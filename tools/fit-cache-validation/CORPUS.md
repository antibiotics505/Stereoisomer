# Public solver corpus and storage accounting

Use a complete clone of each authorized repository, Python 3.12 or later with SQLite `dbstat`, and the .NET SDK used by the other runners. From a directory containing the two checkouts, run

```sh
python3 core/tools/fit-cache-validation/storage_corpus.py \
  --core core --caller caller --dotnet dotnet \
  --output-dir /path/on/ext4/fit-corpus-fresh --candidate --complete-outfits
```

Use a new output directory for every run. The runner archives the published solver/provider pair at `a74a8de47c26db3edc95cc3553789c74340cca23` and `4ece315c25fd0fd006dba9a02fa39e930ad2c497`. It also builds the original UAT writer at `fdf4a97b6d4ebdb55750febb2e572f7ccc9a2b70` and `28897972895844a982899e5947fd648567548b44`. With `--candidate` it builds the current checkout as a third participant. The generated SQLite stores and meshes stay under the output directory.

## Evidence available in the public snapshots

`ledger.json` contains an inventory of every path in every ancestor tree reachable from the requested UAT, prior baseline and current HEAD, with extension counts and the list of XML/JSON files. At the two UAT commits there were five reachable revisions each. The core UAT tree contained 11 C# files, two contract JSON files, the UAT receipt and two Markdown files. The provider had 188 C# files, four translation XML files, the receipt and two Markdown files. Both receipts explicitly exclude mod assets and game assemblies. In `Source/AutomaticClothingFit59.cs`, profile registration opens the installed garment-specific source, labels and downed-source files via the per-shape paths in the profile. Those referenced files are absent from the inventories. These histories supply solver source, constraints, fit types and a few named apparel selections. The installed asset bundle, bodies, garment geometry, actual authoring profiles and player samples needed to measure real game outfits are absent.

`Source/PreviewPawnOwner.cs` supplies two distinct named preview wardrobes for Ratkin with the Thin body, each wearing one garment, `RK_WorkerWear` or `RK_KO_AcademicUniform`. Two worker looks differ in hair. The corpus counts that garment outfit once. `Source/Appearance54.cs` maps three named size classes to Thin, HulkChest and FatChest. Other code references Child, cardigan, and segmented plate apparel. The preview rows retain the actual body/garment names. All input vertices, normals, triangles, support dimensions, panel rules and material settings are constructed in the fixture. No actual race mesh or second species is available.

## Workload and row identity

The main run attempts 86 ordered, single- and multi-layer wardrobes over four named and two extra synthetic body forms. It uses generated torso/waist/hip envelopes, asymmetric pleats, variable hem width and multiple mesh resolutions. Six shapes per garment allow shared source meshes and distinct solved output. Standing is the only sampled placement. There are no repeated runs of an outfit disguised as extra rows.

Soft garments run through the published `AutomaticClothingFit59.Fit`, `GarmentEnvelope59`, contact solver, fit wire encoder and store. Inner layers are fitted first, and each complete preceding output becomes contact input for the next garment. Rigid garments use the public `PanelFitKernel59`, two labelled panels, their real joint/overlap solver and the same fixture's no-rotation constraints. The fixture supplies plain managed vectors and CPU mesh arrays in place of Unity objects. Each group starts its own provider session. An exact fit receipt is built from the declared synthetic input identities as a stand-in for a game's installed asset signature. Actual provider slot addressing, per-row recent capture, persistence, hashing, encode and decode are exercised. The runner stops trying outer layers after a contact rejection and records the reason.

`manifest.json` includes fit key, stable slot ID, shape, ordered garment names, layer index, context, pose, receipt signature/history, changed positions/normals and SHA-256 filenames. The source and result blobs contain all XYZ positions then all XYZ normals, as little-endian float32. The body file is the actual V5 data or normalized V15 payload, with its variable prefix and geometry. Bit equality includes normal data and signed zero. Body and source equality need separate checks even when vertex positions look unchanged. Fixture module identity contributes to V15 keys. A single export supplies every comparison arm. Look up stable templates by slot ID across builds.

Group by shape and ordered outfit. `completeOutfit` identifies groups that delivered every layer, `namedPreview` identifies the two published preview selections, and `rejections` reports every unsuccessful wardrobe. At default resolution 55 complete wardrobes produce 79 fits, seven partial wardrobes produce 13 successful inner fits, and 24 fail on the first layer. In total, 92 successful fits span 128–1,728 vertices, 50 soft and 42 rigid outputs, 10 different input garments and 45 distinct raw outputs. All successful inner fits are legitimate persisted records. Restrict to complete groups to extrapolate successful outfits.

Under `sweep/`, continuous changes to support dimensions, angular asymmetry and panel contact depth generate a separate novelty sample. The default performs 192 attempts per solver. It yields 348 successful fits, 338 distinct raw payloads and 336 fits with changed positions. The 36 remaining soft attempts report solver rejections. Sizes, rejection fractions and novelty ratios in both sets describe generated geometry. Real installation inputs and distributions require separate capture.

## Accounting

`ledger.json` includes per-variant fit counts, unique objects and their roles, compressed bytes per fit and per distinct raw payload, SQLite table/index payload and page slack, page size, total pages, freelist and file allocation. Every direct write and V1 migration checks bit-exact reads and exact per-receipt history. The mixed-core run verifies that the current provider paired with the previous core produces the previous row, body, basis, stamp, receipt and history bytes, and that the paired candidate reads them. It also compares the original packets and receipts after all 92 targeted single-file reads and after a background migration using the older core. Near-identical geometry is still distinct unless the entire stored packet matches.

The V1 trial writes the same manifest through the actual UAT API, then upgrades that directory with the measured provider's migration. The live destination, V1 files, SQLite WAL and shared-memory files are sampled together every two milliseconds plus traversal time. Treat sampled peaks as lower bounds. File allocation uses `st_blocks * 512` and excludes directories. SQLite `dbstat` measurements occur after the writer exits. Python's subsequent read-only inspection can create a shared-memory index and an empty WAL in the retained test directory.

At default resolution a Linux ext4 run produced the following steady allocated bytes.

| Fits | Original UAT files | Prior direct | Candidate direct | Prior background migration | Candidate background migration |
|---|---:|---:|---:|---:|---:|
| 79 fits in 55 complete wardrobes | 1,196,032 | 339,968 | 282,624 | 352,256 | 270,336 |
| 92 fits including partial wardrobes | 1,372,160 | 368,640 | 311,296 | 401,408 | 319,488 |
| 348 novelty fits | 4,624,384 | 1,736,704 | 1,572,864 | 2,363,392 | 1,900,544 |

Prior/candidate direct wardrobe geometry objects occupied 140,229/111,134 B for 45 packets and 123,128/101,056 B for 10 bases, with 7,619/7,397 B for 62 histories. The 4 KiB page counts were 90/76 and the freelists empty. The restored UAT rows carry absolute solver output only. Background migration can encode that output with the candidate's reversible absolute transform. Targeted single-file reads and synchronous public migration preserve the previous encoding cost. In this run, the sampled old-plus-new migration peaks were 1,630,208/1,474,560 B for the 92-fit store, 1,421,312/1,302,528 B for the complete wardrobes, and 4,685,824 B for either 348-fit store. An independent 92-fit repeat measured 1,437,696/1,556,480 B. Allocation and sampling order can change the observed peak in either direction. Seven independently repopulated arms had identical per-row packet, basis, receipt and history digests, including arms whose final files differed by one SQLite page.

For independent offline alternatives, `corpus_ledger.py` decodes every proposed whole DEFLATE, source-relative XOR, float byte-plane XOR and 1/4 KiB block layout and compares with the original bytes. It counts unique stored object bytes, 32-byte digests, four-byte references and optional shared list costs. These are analytical container models. Use the actual SQLite arms for occupied disk bytes and the frame/worker runners for latency. The separate outfit expansion uses the physical SQLite schema and a stated geometry reuse assumption. In a supplemental ext4 run, 2,240 support variations per solver produced 4,015 valid fits and 3,869 distinct outputs. There were 1,629 distinct soft results and 2,240 distinct rigid results. After replaying the full 4,015 rows, allocated bytes fell from 18,976,768 to 17,162,240, with 4,632/4,190 pages and empty freelists. The observed direct-write high-water across main, WAL and shared memory fell from 23,113,728 to 21,340,160 B. Distinct soft packets averaged 9,542/8,323 B, with p95 of 13,259/11,529 B. The planar rigid fixtures averaged 58 B under either encoding. This workload supplies a separate estimate of cost per novel fit. A fixed small catalog cannot establish disk usage for millions of unique solved geometries.

To reuse generated meshes while testing a later commit, copy only the main and sweep `manifest.json` and `blobs/` to a new output directory and pass `--reuse-manifest --candidate`. `--sweep 0` omits the optional sensitivity trial, and `--factor` increases mesh subdivisions. A larger run on ext4 can use `--sweep 2240`. When the sweep exceeds the original 512-entry UAT store limit the report records that constraint and measures the two V2 writers directly. Output distributions, migrations and corpus acceptance at other resolutions are measured again. Windows `winsqlite3`, Unity uploads, genuine mod installations, observed equipped wardrobes and frame times remain in-game validation items.

## Compare stopped installed cohorts locally

With both games closed, the following optional command compares every saved fit in address order. Give it the same controlled, real wardrobe/body cohort from separate prior and candidate installs.

```powershell
python core/tools/fit-cache-validation/installed_verify.py --core core --caller caller --dotnet dotnet --store "C:\test-before\ClothingFitCache59\fits.sqlite3" --store "C:\test-after\ClothingFitCache59\fits.sqlite3"
```

Each arm makes one temporary private copy of a clean database. It rejects a nonempty WAL or rollback journal and a source that changes during the copy. Use `--work-dir` to choose a volume with sufficient space. The managed probe uses verified production reads, the shipping lossless decoder, paged receipt validation and the provider's ordered Recent decoder. Hashes cover exact keys/formats, normalized geometry body bytes (including the sheet prefix and the sign bit of zero), receipt identity and per-row Recent. Older entries without a row history use the production fallback. Unknown or unverifiable receipt formats fail the check. The process retains a page of receipt history and the geometry for the current fit.

The command emits counts, aggregate SHA-256 values and a comparison result. There are no garment names, actor IDs, source paths, coordinates or per-row keys in that output. Unreadable arms or unequal decoded rows return a failure exit code. Include attempted, completed, partial and rejected wardrobe counts from the game separately. Two independent private cohorts can have different body/asset distributions even when the total number of slots matches.
