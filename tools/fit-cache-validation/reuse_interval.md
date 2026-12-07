# Fixed-history capacity experiment

Measure two independent sources of header reuse while holding the input database's finite geometry, address set, complete history snapshots, object graph and menu constant. The scripts operate only on separately generated closed fixtures. Use the public corpus instructions in [CORPUS.md](CORPUS.md) and the validation README to prepare a closed schema-4 outfit-scale database, packed with the four-byte lookup index, its scale report, the complete solver corpus, and matching core/caller checkouts. Use the same source and family catalogue for every arm. Peak space includes SQLite sort files and, when possible, two complete databases. A 10m case can require more than 12 GB of working space beyond the input. Python requires SQLite with dbstat. Provider verification requires the .NET 9 SDK.

~~~sh
T=core/tools/fit-cache-validation
db="$V4/ClothingFitCache59/fits.sqlite3"
python3 "$T/audit_growth.py" --store "$db" --output "$W/source-audit.json"
python3 "$T/reuse_interval.py" --source "$db" --catalogue "$W/families.json" --make-catalogue
for pair in '87.5 100' '84.375 100' '0 0' '100 80' '100 70' '100 100' '100 0'; do
  set -- $pair
  dest="$W/arm-$1-$2"
  python3 "$T/reuse_interval.py" --source "$db" --catalogue "$W/families.json" \
    --source-audit "$W/source-audit.json" --source-report "$SCALE_REPORT" \
    --key-percent "$1" --prefix-percent "$2" --order outfits \
    --work "$dest" --output "$dest.json"
  packed="$dest/after/ClothingFitCache59"
  python3 "$T/reuse_interval_verify.py" --source "$db" --candidate "$packed/fits.sqlite3" \
    --catalogue "$W/families.json" --key-percent "$1" --prefix-percent "$2" --output "$dest-audit.json"
  python3 "$T/outfit_scale_verify.py" --core core --caller caller --dotnet dotnet \
    --store "$packed" --report "$dest/samples.json" --corpus "$COMPLETE_CORPUS" --output "$dest-provider.json"
  # Archive the metrics and samples, then retire the reproducible private snapshot before the next arm if space is limited.
done
~~~

**Distribution.** Sample whole original full-key groups by a deterministic SHA-256 ranking. Keys of unselected groups become unique 32-byte values derived bijectively from their unique addresses. The overlap check rejects an input if a generated key equals any original key. Independently shuffle the retained groups using another digest domain and select the percentage that keeps its entire real receipt. In every other retained group, replace exactly the 32-byte receipt signature with a bijective function of the address and preserve all other bytes. The common prefix is normally the one-byte type tag. The builder checks the actual longest common prefix in every selected group, including groups that keep the original 38–49 bytes. Equal digest length and changed authentication model input churn while holding all decoded geometry and histories fixed. This experiment does not estimate a player's frequency of changes.

**Metrics.** Report distinct full keys divided by fit rows, duplicate-excess fraction (one original per full key), fraction of fit rows physically represented by a template, and the row-weighted length of the common receipt prefix. For a group the prefix is the longest byte-for-byte prefix of its minimum and maximum complete receipt. The group allocation is by family count, so use the measured, row-weighted percentages. Bytes per outfit divide the closed ext4 allocation by distinct complete history snapshots. A single outfit can produce multiple fit rows. Decimal 5 GB equals 5,000,000,000 bytes.

**Packing.** As-built fits are inserted in original history order with address as tie-breaker. The object catalog, payloads, and state are copied in ID order, and the unchanged object index is bulk-built in each case. This controls object/index page occupancy across arms. The pre-pack size is measured on a complete ordinary database after closure. It does not reproduce the WAL or the fragmentation from a specific player session. The result names the packing method. With room it is whole-file SQLite VACUUM INTO. Under tight space it packs the fit/dictionary B-trees, then appends the same invariant tables to that private file. A second whole-file VACUUM INTO verifies that arrangement when enough space is available. Both figures report complete-file physical allocation, SQLite page payload and slack. For a small independent check use --compare-packers to require the two packing routes to match byte size and each table's entire page ledger. The input and final snapshot remain intact. Scratch stages can be recreated after interruption. No production directory is required.

**Verification.** The independent auditor compares every candidate packet byte with the matching input, recomputes packet digests, counts fit edges and template uses, checks the full modeled key and receipt, authenticates every row, and counts distinct referenced histories. The public provider oracle independently checks sampled geometry, complete receipt encoding and ordered history, wrong-key rejection, and absence of writeback. The scale experiment uses previously computed public solver outputs repeatedly. Report the full independent 4,015-output corpus separately. Neither experiment provides Windows, NTFS or RimWorld frame measurements.

For constrained scratch space, --measure-pack-budget measures the packed fit tree before building the full pre-pack file. The builder uses that measurement to decide whether the complete before/after pair will fit directly. --reserve-mib sets additional free space for the fixture. --fit-stage-only can generate an arm's private fit tree, then the same command without that flag assembles the full database. The tree stage alone is not a capacity result. The panel writer in the caller includes ordered outfit definitions and the receipt signature in its key. The drape writer derives its key from both the intermediate key and the exact sheet slot and signature. Varying signatures independently of keys is a storage sensitivity test, and the 55-outfit generator's deliberately reused keys differ from that drape writer's population.
