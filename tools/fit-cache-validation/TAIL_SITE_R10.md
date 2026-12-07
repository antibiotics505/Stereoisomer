# Empty-install foreground timing on Linux

Use the 96-result layered runners created by the public ALLOCATION_HANDOFF.md and FIRST_INSTALL.md instructions. The previous pair is core fe68162 / caller fcd833c, and the tested R9 pair is 066732e / cabe268. The prior and R9 runners must use identical fixture and engine identities. Build the R9 runner against the prior runner's engine marker using first_install_pair.py --build-only. The tailor script creates an instrumented copy in a fresh working directory. Its changes only compile in that copy.

~~~sh
T=core/tools/fit-cache-validation
prior="$WORK/layered/variants/candidate/bin/Release/net9.0/Runner.dll"
cur="$WORK/final-first/variants/candidate/bin/Release/net9.0/Runner.dll"
out="$WORK/tail-results"
mkdir -p "$out"
for mode in setup normal setup-controls controls; do
  python3 "$T/tail_site_r10.py" --runner "$cur" --prior-runner "$prior" \
    --manifest "$WORK/contours/manifest.json" --work "$WORK/tail-site" \
    --output "$out/$mode.json" --mode "$mode" --pairs 3
done
python3 "$T/tail_site_report_r10.py" "$out/normal.json" "$out/summary.json"
~~~

The normal sequence is prior, R9, instrumented R9, then its reverse. Every arm opens a new empty install and save directory and a fresh CLR. The probe clock starts after the benchmark allocates and verifies its input meshes. The driver requires 96 matching solver outputs, 96 real commits and 96 outer-basis selections. A first redraw opportunity ends with the active managed frame. GPU presentation requires the separate Windows procedure.

The nested site measurements cover the original ConcurrentQueue.Enqueue instrument, the preparation, acquisition and mutation of the recent-outfit list, fit/return paths, dictionary and replay work, the outer mesh selector and owner-side native SQLite open/step. Nested wall times overlap. The report partitions each gap, attributing an interval to the innermost measured site. Included thread CPU uses CLOCK_THREAD_CPUTIME_ID. Frame snapshots read a preopened Linux owner-task schedstat and io and call getrusage(RUSAGE_THREAD). Runnable delay counts time waiting to run after becoming runnable. Voluntary switches, blocked wall time, runqueue and physical block I/O are separate observations. Syscall counts include the observer's own proc sampling. Physical read/write counters count kernel accounting on the owner and can exclude OS-cached work or work owned by another thread. Relative clock overhead is visible in R9 plain compared with instrumented R9.

The separate fault binary waits for the first live Fit to complete in an admission burst of at least two. Its audit requires the entire injected interval to fall strictly between the old timer end and the next old timer start in the same active frame. The separate controls impose 25 ms of thread CPU on either the existing ConcurrentQueue trace append or the next Remember call, 35 ms of sleep or one actual 256 KiB write and FSYNC at Remember. The blind variant still incurs the full injected work and deliberately suppresses its event. It must fail the enqueue-site coverage assertion. Raw sample clocks, task counters, source/binary hashes, regular frames, original tracer output, results and assertion messages are retained. Fault injection is excluded from normal performance distributions.

A separate --mode runnable passes identical 25 ms of foreground CPU work through Remember. The process and two external control processes share one permitted logical CPU. The controls either sleep or compete, in both orders. Successful detection requires at least 10 ms of recorded owner runnable delay in the pressured injection frame. This is a process-wide affinity intervention. Its quantiles do not enter the natural comparison.

Use the same arguments to run --mode first-site-controls for the preliminary controls that act on the first eligible site in the frame. These preliminary events need not fall between two Fit scopes. For the two-competitor controls, rerun --mode runnable after setup-controls. Pass each output JSON to tail_site_report_r10.py to extract fault sites, original inter-Fit gaps, task CPU and I/O.
