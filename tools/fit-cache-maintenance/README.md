# Pack a stopped fit cache

Quit the game before running this optional maintenance command. Use Python 3 with SQLite and supply the database inside the mod installation.

```sh
python compact_store.py "/path/to/mod/ClothingFitCache59/fits.sqlite3"
```

The command uses SQLite's native transactional `VACUUM` to pack the existing tables and full SHA-256 index. Randomly ordered slot and checksum inserts can leave space within live pages even when the freelist is empty. The command reports the file size before and after. On platforms exposing allocated block counts it also reports allocated bytes. Later inserts can split dense pages again.

Every authenticated row, object identifier, geometry packet, receipt and historical snapshot uses the same representation after compaction. Default packing preserves the current schema version and the writer’s existing indexed lookup. It runs only when explicitly invoked. The game performs no scan, packing or new synchronization at startup or during play.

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
