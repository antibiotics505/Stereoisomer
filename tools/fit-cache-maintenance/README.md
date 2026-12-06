# Pack a stopped fit cache

Quit the game before running this optional maintenance command. Use Python 3 with SQLite and supply the database inside the mod installation.

```sh
python compact_store.py "/path/to/mod/ClothingFitCache59/fits.sqlite3"
```

The command uses SQLite's native transactional `VACUUM` to pack the existing tables and full SHA-256 index. Randomly ordered slot and checksum inserts can leave space within live pages even when the freelist is empty. The command reports the file size before and after. On platforms exposing allocated block counts it also reports allocated bytes. Later inserts can split dense pages again.

Every authenticated row, object identifier, geometry packet, receipt and historical snapshot uses the same representation after compaction. Default packing preserves the current schema version and the writer’s existing indexed lookup. Run this maintenance command explicitly while the game is stopped. Normal reads, writes and automatic legacy import continue to use the installed store during play.

Plan for scratch space next to the database. With WAL active the original, a temporary rebuild and the journal can briefly coexist. The command checks exclusive access, SQLite identity and integrity, requires same-directory temporary-file support, uses full synchronization and checkpoints before and after the transaction. A busy installation, unsupported SQLite build or insufficient disk space can cause an error. After an interruption, keep the database and any SQLite sidecars together so SQLite can recover. The command can then be run again. Use the system's normal file permissions for the installation.

The independent Linux regression exercises a public solver database, a genuine version-1 writer, contention, wrong application identity and a process killed while SQLite is writing its WAL. It streams every logical column and checks the older reader. Use an empty scratch directory on the volume being studied.

```sh
python core/tools/fit-cache-validation/compact_store_checks.py \
  --core core --caller caller --store /path/to/stopped/ClothingFitCache59/fits.sqlite3 \
  --work /path/to/empty/checks --output /path/to/report.json
```

## Optional shorter index for changing histories

`--layout prefix` first converts a stopped version-2 store into opt-in schema 3. Its object index stores the first eight bytes of each content digest. Every object keeps the complete 32-byte digest, positive references and original payload; the candidate uses the prefix to find a small set and tests full equality. Indexed database triggers also enforce full-digest uniqueness on insert or change. This saves index bytes as new histories accumulate. A normal game install still creates schema 2. The switch needs the paired candidate core.

**Before downgrading the core**, run the same tool with `--layout full` on the stopped schema-3 store. This recreates schema 2 and its normal full-digest unique index. Older cores reject schema 3; their cached rows become available again after rollback. The bb484c5/aad3616 pair can reopen the restored full-index store directly. For still older callers that require expanded slot receipts, restore the full index before using the existing export_previous_receipts.py utility. Both catalogue switches are transactions. An interruption before the switch commit retains the previous version. An interruption between the switch commit and the subsequent VACUUM retains the selected version; rerun the utility to reclaim space. The converter leaves extended catalogue schemas alone and refuses a schema-1 index switch; normal schema-1 maintenance still works.

```sh
python compact_store.py "/path/to/mod/ClothingFitCache59/fits.sqlite3" --layout prefix
python compact_store.py "/path/to/mod/ClothingFitCache59/fits.sqlite3" --layout full
```

## Four-byte index

With the game stopped, choose `--layout prefix4` for schema 4. This uses a four-byte membership index; every object and every successful lookup still retains and compares its full 32-byte digest. The same-prefix objects share an index bucket and SQLite compares each candidate, including when enforcing uniqueness in the insert/update triggers. For uniformly distributed digests, an unrelated object matches a given four-byte prefix with probability 1/2³². Greater object counts, or concentrated prefixes, increase these comparisons. There is no limit on the number of objects. Existing installations keep their current layout until explicitly converted. Before using an older core, select `--layout prefix` if that core supports schema 3, or `--layout full` for schema 2. Index switches use an exclusive transaction with a restartable VACUUM after commit.

To reproduce the history comparison from paired public checkouts, create a stopped changing-history store using the complete-outfit corpus and `outfit_scale.py` in the validation guide. Set `SOURCE` to its database. To measure independent low-reuse input instead, select the candidate-direct database produced by the contour sweep. A four-byte vs eight-byte physical comparison starts from two byte-identical copies of this source on the same test volume.

~~~sh
T=core/tools/fit-cache-validation
M=core/tools/fit-cache-maintenance
mkdir -p "$W/4/ClothingFitCache59" "$W/8/ClothingFitCache59"
cp "$SOURCE" "$W/4/ClothingFitCache59/fits.sqlite3"
cp "$SOURCE" "$W/8/ClothingFitCache59/fits.sqlite3"
python3 "$M/compact_store.py" "$W/4/ClothingFitCache59/fits.sqlite3" --layout prefix4
python3 "$M/compact_store.py" "$W/8/ClothingFitCache59/fits.sqlite3" --layout prefix
python3 "$T/scale_compare.py" --old "$SOURCE" --new "$W/4/ClothingFitCache59/fits.sqlite3" --output "$W/compared.json"
python3 "$T/prefix_layout_checks.py" --core core --caller caller --width 4 --output "$W/index-controls.json"
python3 "$T/history_mutations.py" --source "$SOURCE" --work "$W/mutations" --count 8192 --output "$W/writes.json"
~~~

The last command creates standalone history directories and tests live commits, exact duplicates, shared references, replacements that reclaim members and transaction rollback. It interleaves both execution orders three times. Each operation runs with FULL WAL synchronization and each new save reopens every current binding. Original packet digests and bytes must be recovered exactly. The group codec tests 16-member blocks from the earlier offline experiment; it is separate from the game database. Its selective reconstruction of old Brotli streams depends on byte-for-byte encoder compatibility.

For an extended live-insertion capacity study, begin with a stopped, packed schema-4 copy and its matching outfile from `outfit_scale.py`. Resume the changing-history generator in separate processes through each requested tier with `--resume` and the identical seed/encoding parameters. The resumed writer leaves ordinary B-tree splits in place. Run `outfit_scale_verify.py` with the tier's report on each closed database. `audit_growth.py --store "$DB" --output audit.json` streams the resulting dense-ID test fixture and checks every packet checksum, every receipt's authenticated row, the menu digest and every reference count. It needs one catalogue in memory and no second database copy.

### Shared keys and receipt prefixes

`--layout templates` selects schema 5. Stop the game and its writers before running the command. The maintenance transaction groups stored full keys, finds the byte prefix shared by all non-null receipts per key, and factors out a template when its estimated savings cover the dictionary overhead. Distinct keys and unprofitable groups remain inline. When no group qualifies, the tool leaves the four-byte index in schema 4 and creates no template dictionary. The schema accepts arbitrary binary receipts, including null and empty values. Every original row stamp, full key, receipt byte, object hash and historical packet remains independently verifiable. A hit needs at most one integer-primary-key template lookup and reads no peer receipt or historical packet to reconstruct the current header.

Subsequent writes can reuse any matching live template. A new key or a receipt with a different prefix is written inline. Replacing the last template reference or clearing the store removes its dictionary entry in the same transaction. Run `--layout templates` again to retune the dictionary for later writes. New installations still start with schema 2. The prior candidate can open the cache after `--layout prefix4` restores all inline headers; `--layout full` also restores the schema-2 object index. Large maintenance runs need temporary space beside the cache for the old and new fit trees, the grouping sort, SQLite's transaction journal and VACUUM. Run them on a stopped installation with free space. A failed or interrupted schema transaction rolls back, and a completed conversion can be reopened even if VACUUM is interrupted.

This layout is a candidate for offline evaluation. On the ten-million changing-history fixture, stopped allocation after packing fell from 5,920,972,800 to 4,844,802,048 bytes. Those rows reuse 632 full solve keys. The separate 4,015-key solver cohort has no eligible group. Cold cross-profile delivery and concurrent foreground p95 have shown regressions in the managed crossover. The gameplay benchmark and Windows pilot use the paired candidate branch of [the consumer at cabe268](https://github.com/antibiotics505/1-Isorimyl-7-3D-neoratkinane/commit/cabe268b00fb4eef697480640c4c21226441274a). See [native point reads and NTFS allocation](../fit-cache-validation/NATIVE_PILOT.md) and [foreground migration and cancellation](../fit-cache-validation/IMPORT_CAUSALITY.md).
