# Low-reuse write-tail pilot

The delivered small Windows kit runs on x64 Windows, NTFS, Python 3.11+ and the x64 .NET 9 runtime. From its extracted directory, the storage stage can be run directly with the command below. Give it a new directory on the selected non-C volume. The kit and work directories are checked against the C volume, including its volume GUID; temporary directories for child .NET processes live under work. Each stopped seed is copied only to the corresponding disposable mock install, and that copy is released after independent readback. The Windows launch wrapper additionally handles the separately supplied real-game observations.

~~~powershell
py -3 write_tail.py --platform windows --work E:\FitWrite01
~~~

The kit contains 32 successful independent panel outputs and 32 independent sheet outputs, sampled with seed 17229 from the public low-reuse CPU solver sweep. All 64 full keys and slots are distinct. Original source geometry, body, receipt signatures and ordered histories are hashed in write-kit.json. These generated assets allow the public production writer and reader to operate in isolation. They represent a controlled distribution, with no player frequency or installed art assumed.

The three arms are an initially empty normal installation, a 3,951-row stopped schema-4 install with 4,096-byte pages, and a stopped copy of the same logical store with 1,024-byte pages. The last layout is a timing comparison. These physical layouts are supplied as closed synthetic QA files. Each arm appends the 64 held-out true first writes, re-offers all 64 from a fresh process, and reopens the complete store in another process and save root. The 3,951 original keys are disjoint from the 64 writes. AB/BA alternates both the layout launch order and the held-out sequence across paired rounds. The inputs are prepared before timing, including exact addresses, source vectors and the sheet publication. The owner performs bursts of eight regular offers, with the coordinator waiting for settlement between bursts. This pacing tests a defined load and is not a simulation of the game update loop.

For each owner offer, record its slot, full key, format, run ID, process ID and Stopwatch frequency. In a Windows process these integer ticks use QPC. `issueTick` and `returnTick` bracket the deferred storage offer (panel FitStore.QueuePanel, sheet SheetPublication.Submit); `workerStartTick` is taken at the queue's Persist entry. The successful data transaction in FitCacheDatabaseV2.Publish is timestamped immediately before and after the actual SQLite COMMIT, after its generation/cancellation gate. FitSqlite configures synchronous=FULL on writer connections. `persistReturnTick` follows persistence; `completionTick` observes the queue just before it settles its Task. All events carry managed thread IDs. Worker work up to COMMIT includes encoding, SQLite row writes and any queue wait when measured from issue. A returned FULL COMMIT plus cross-process readback is the observable storage boundary. This pilot does not instrument a drive controller or a power cut. Probe calls do not wrap the entire runtime or a game frame.

Drop-marker deliberately omits the successful data-COMMIT return recording; this run must reject the trace. Bad-history substitutes a different expected ordered history in an otherwise correct new-process readback. In the held-worker control, the first worker reaches an actual transaction's pre-COMMIT point and waits, the foreground accepts a different pending job, and a request for the same outstanding identity joins the original task. The second job is cancelled before release. The source and history of the single legitimate row survive another process, the cancelled row misses, and the queue ends empty. Expected failures exit normally with a nonzero status. Every ordinary arm checks wrong-key misses, exact panel float32 or full sheet-wire bytes, signatures and each new row's entire ordered Recent, zero repeat commits and empty final queues. SQLite must load the real System32 winsqlite3.dll on Windows.

The summary and per-process JSON are under the work directory. Each includes raw offer, worker, commit and queue-completion clocks, per-arm p50/p95/p99/max, backlog and process memory. All headless firstPixelTick fields are null. A game's QPC request, render submission and first independently identifiable desktop pixel belong to that game's own trace and process. Neither worker completion nor this test process's clock can supply that observation.

Builders with the public sweep may run the following from outside the checkouts. Use the seed-free form for an empty-install pilot, or include two stopped, disjoint QA stores with the same authenticated row/packet fingerprints.

~~~sh
T=core/tools/fit-cache-validation
python "$T/build_write_tail.py" --core core --caller caller --manifest "$SWEEP/manifest.json" \
    --kit "$NEW_KIT" --seed "$BASE_4K" --seed "$EXPERIMENTAL_1K"
~~~

The builder records production source hashes and compiled hashes of the temporary probe-bearing copies. It modifies no production source, game directory or retained player files. The candidate test reports Linux/ext4 separately; Windows timings and real first pixels await actual Windows runs.
