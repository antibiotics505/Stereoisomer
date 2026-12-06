# Foreground work during automatic V1 migration

Use this on Linux with the .NET SDK and two public source checkouts. Start with the nonidentity 96-target contour installation from [IMPORT_WAITS.md](IMPORT_WAITS.md). The prepared schema-4 installation contains 1,436,364 background fits and 48 additional checked fits. Each measured process receives a private copy of that installation and the same 256 V1 files. The release control in this comparison uses Stereoisomer fe68162 and caller fcd833c. Keep a checkout of that release to produce the initial benchmark project and seed. Use the capture and intervention drivers from the newer candidate checkout.

The normal comparison starts the actual importer through its production entry. In the delayed arm its first iteration awaits a cancellation-aware test event outside locks and transactions. Releasing it when the last of 96 results becomes drawable changes the scheduling of the same work. A live game cannot predict that last event for all future requests. The timing process also checks active updates and the importer on the same monotonic clock. The CPU, JIT, runnable delay and process GC counters can overlap; the per-run worst-frame vector ties them to one observed update. Native call durations include SQLite, filesystem work and possible lock waits. A task-state sample only indicates the state of the thread when sampled.

| Intervention | Independent controls |
|---|---|
| Visibility | Run normally or release after all results are ready; inspect both actual overlap and completion time |
| Disposable JIT prelude | Verify eight separately persisted hits in a different installation before touching the measured installation |
| Native archive transaction | Park the real archive worker immediately before its first SQLite COMMIT. Both arms wait outside the measured frame for that state; the archive resumes 110 ms after owner update zero begins |
| Queue-lock negative | Only the deliberately broken arm holds the production writer queue monitor across that transaction. A real owner queue snapshot at update zero must observe a long named monitor wait |
| Scheduling | In update three, perform 12 ms of owner CPU on one eligible CPU, with three other threads either quiescent or competing on that CPU. Restore owner affinity at the end of the pulse |
| GC | In update three, perform a blocking generation-two collection. Verify the generation counter in that same update, without requiring it to be the largest update |

The normal duration matrix and the controls which add wait tracing use separately built executables. The injected holds, affinity changes and GC are validation code only. They impose no game-thread work in the mod. Negative results can be retained with `--record-negative`; the normal driver still rejects any changed incumbent history.

~~~bash
T="$CORE/tools/fit-cache-validation"
P=(python3 "$T/import_interventions.py" --seed "$WORK/previous/million"
   --build "$WORK/previous/owner" --work "$WORK/interventions")
"${P[@]}" --prepare --output "$RESULT/build-placeholder.json"
"${P[@]}" --pair visible --repeats 3 --output "$RESULT/visible.json"
"${P[@]}" --pair priming --repeats 2 --output "$RESULT/priming.json"
"${P[@]}" --pair transaction --record-negative --repeats 3 --output "$RESULT/transaction.json"
"${P[@]}" --pair runnable --repeats 2 --output "$RESULT/runnable.json"
"${P[@]}" --pair collection --repeats 2 --output "$RESULT/collection.json"
python3 "$T/import_frame_report.py" --input "$RESULT"/{visible,priming,transaction,runnable,collection}.json \
   --output "$RESULT/summary.json"
~~~

The per-key fault regression uses the real public store, worker read retry, duplicate check, queue backoff, unchanged/different geometry, cancellation and persistent contention. It first verifies that the preceding producer loses the original snapshot for a duplicate that becomes busy at both read opportunities. The synchronous API immediately repeats a busy validity probe once. A verified hit returns success and preserves its row. An explicit rejection by the same validator permits publication, including an external sheet validator demanding a refresh of identical bytes. A second busy probe returns false and increments the failure count. The synchronous path adds no sleep and enqueues no work. The deferred producer uses its existing writer retry and cooldown. Both paths are checked after cancellation and reopening from another save. Supply the generated normal contour project from the release installation and the final public caller checkout.

~~~bash
python3 "$T/busy_receipt_history.py" --project "$WORK/previous/million/variants/candidate" \
  --caller "$CALLER" --work "$WORK/history-gate" --output "$RESULT/history-gate.json"
~~~

To separate layout from the consumer update, build a schema-5 background from a closed copy of the schema-4 background using the offline template layout. Both new arms use the same final binary, while the release arm keeps its original program and schema-4 installation. The preparer checks the complete authenticated row stream, packet contents, object references and menu state before timing. Each run verifies all 96 per-outfit histories before first re-open, performs an additional cross-profile, fresh-process re-open on a new, empty save-data root, records its timing and verifies 96 hits, zero writes and the exact geometry digest. Eviction and warm residency use per-file mincore. A resident-page result pertains to Linux file pages. Physical drive caches, Unity upload, native Windows drawing and first visible pixels require separate measurements.

~~~bash
L=(python3 "$T/template_import_pair.py" --core "$CORE" --caller "$CALLER"
   --seed "$WORK/previous/million" --build "$WORK/previous/owner" --work "$WORK/final"
   --background "$WORK/layout-5/ClothingFitCache59/fits.sqlite3")
"${L[@]}" --prepare --output "$RESULT/final-seeds.json"
"${L[@]}" --pages warm --repeats 3 --output "$RESULT/final-warm.json"
"${L[@]}" --pages evict --repeats 2 --output "$RESULT/final-cold.json"
~~~

An optional validation-only trial compares the released scheduling policy with a small, bounded worker yield before archive batches. The bounded arm uses the existing last-live-read timestamp and an advisory volatile read of the writer's pending count; each admission may wait at most 32 ms using cancellable 8 ms delays outside the legacy mutex and SQLite transaction. Both arms use the same low-reuse installation and the candidate writer. This trial does not change the mod's production scheduler.

~~~bash
Q=(python3 "$T/quiet_import_trial.py" --cohorts "$WORK/final" --build "$WORK/previous/owner"
   --work "$WORK/bounded")
"${Q[@]}" --schema V5 --prepare --output "$RESULT/bounded-V5.json"
"${Q[@]}" --schema V5 --repeats 3 --output "$RESULT/bounded-V5.json"
~~~
