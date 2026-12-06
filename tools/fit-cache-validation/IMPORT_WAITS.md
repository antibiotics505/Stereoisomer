# Import contention across the UAT update

The pinned UAT caller stores V1 files in its save-data root. It has no automatic importer. The native pair executes that caller, its real receipt selection, envelope, solver and managed Part with the same 48 previously persisted outfits, 48 new solves, 256 old V1 entries and a fresh process. Its re-open uses the same global save-data root. The port launches its actual background importer and re-opens the mod installation from a different, initially empty save-data root. Each trial decodes the 256 archived outputs, requires all 96 live keys on first re-open with zero new writes and compares the active geometry digest. The separate ported-pair comparison executes two real importers. Its control uses the frozen UAT port at 756257c / bda3249. Keep the three comparisons distinct when interpreting the time.

The wait diagnostic uses a separately built copy of each source driver. Contended Monitor acquisitions, the named legacy mutex, the semaphore that serializes SQLite reader open, and database publication admission have named spans. SQLite BEGIN IMMEDIATE and COMMIT spans measure the complete native call, including useful work. The diagnostic also samples the owner Linux task state and wait channel approximately every 2 ms. An R observation includes executing and runnable tasks, and a futex wait can originate in a runtime, a monitor, or a different synchronization primitive. The per-frame owner CPU, runnable delay, owner and process JIT and process-wide GC pause fields come from the original controlled driver. Spans, scheduling delay, JIT and GC can overlap. The diagnostic uses a real, deliberately contended Monitor in a separate process to check detection. Spans below 20 µs appear only in the operation totals.

Use two public source checkouts, Python 3.12, a .NET 9 SDK and an otherwise idle Linux filesystem. Run from the checkout parent. WORK must be new for preparation and can be reused for measurements. Seed both million sources using the changing-history workload in METADATA.md and SPACE.md. V3 uses the eight-byte prefix and V4 the optional shorter index. Use a closed, checkpointed template for each arm. MANIFEST is the public contour sweep manifest, with its vector blobs. This driver's filtered 96 garment results must match the independent solver output byte for byte. Capturing at least 104 distinct nonidentity 15-format results is required to select the low-reuse population.

~~~bash
T=core/tools/fit-cache-validation
M=(python3 "$T/migration_waits.py" --work "$WORK/owner" --core core --caller caller --dotnet dotnet)
"${M[@]}" --prepare --output "$RESULT/migration-final.json"
"${M[@]}" --repeats 3 --output "$RESULT/migration-final.json"
"${M[@]}" --repeats 3 --native-pair --output "$RESULT/migration-uat.json"
"${M[@]}" --repeats 2 --probe --output "$RESULT/migration-trace.json"
C=(python3 "$T/contour_migration.py" --build "$WORK/owner" --work "$WORK/million"
  --previous "$V3_DB" --candidate "$V4_DB" --manifest "$MANIFEST"
  --nonidentity-contours --baseline-refs 756257cd4884f773794bf51d49e8658726d3c7a6 bda3249efd6f4c6be6aa9fc55d3bed89a9ed28ed)
"${C[@]}" --prepare --output "$RESULT/migration-million-final.json"
"${C[@]}" --repeats 3 --output "$RESULT/migration-million-final.json"
"${C[@]}" --repeats 2 --probe-waits --output "$RESULT/migration-million-trace.json"
~~~

The duration series without extra wait probes supplies the primary timing. A sampled stall without a matching named wait remains unattributed. Inspect the overlap counts: a launched migration can finish between foreground updates. The default cold_owner guard still requires actual overlap; this new diagnostic retains nonoverlapping trials to avoid silently selecting on scheduling.

## Direct lower-envelope comparison

Use a fresh WORK/lifetime directory and the same prepared, checkpointed V4 half-hit seed used for the port comparison. The driver compiles two genuine consumers from the same generated benchmark project. The preceding provider file (5c36318) supplies the strong-key lookup and the candidate supplies its weak-key variant. Both arms share the identical V4 database bytes, 96 contour targets and 256 archive inputs. The separate `--count` executables count actual calls to AutomaticClothingFit59.Envelope(Part). At the end of each measured run one additional explicit call checks that the counter sees the expected method. These diagnostic executions do not supply the timed distributions.

~~~bash
L=(python3 "$T/envelope_import_ab.py" --build "$WORK/owner" --seed "$WORK/million"
  --work "$WORK/lifetime" --caller caller --dotnet dotnet)
"${L[@]}" --prepare --output "$RESULT/migration-DE.json"
"${L[@]}" --count --output "$RESULT/migration-DE-lookup.json"
"${L[@]}" --repeats 3 --output "$RESULT/migration-DE.json"
~~~
