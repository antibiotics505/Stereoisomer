# Low-reuse allocation and foreground timing

Build with .NET 9 and Python 3 on Linux. The bare UAT entry pins the two December apparel-integration commits. The port control is the same integrated UAT plus the previous cache changes, before changing fingerprint allocation. The public port commits are core `756257cd4884f773794bf51d49e8658726d3c7a6` and caller `bda3249efd6f4c6be6aa9fc55d3bed89a9ed28ed`. The measurement captured those directly compiled input files before the timing run. The two presentation/integration files CartonCompatibility59.cs and Clothing59.cs are outside this owner driver and are covered by the separate suite.
~~~sh
git -C core worktree add --detach "$PORT_CORE" 756257cd4884f773794bf51d49e8658726d3c7a6
git -C caller worktree add --detach "$PORT_CALLER" bda3249efd6f4c6be6aa9fc55d3bed89a9ed28ed
~~~

Start in the directory containing the candidate core and caller checkouts. Select a fresh work directory and a manifest directory on the measured filesystem. Generate the actual public solver witnesses, then benchmark them. The stimulus contains generated meshes; no installed player assets, saves, GPU uploads or native frame presentation are involved.

~~~sh
T=core/tools/fit-cache-validation
ARGS=(--core core --caller caller --dotnet dotnet --manifest "$WORK/contours/manifest.json" --work "$WORK/bench" --output "$WORK/owner.json")
python3 "$T/allocation_handoff.py" "${ARGS[@]}" --prepare-contours 192
python3 "$T/allocation_handoff.py" "${ARGS[@]}" \
  --port-core "$PORT_CORE" --port-caller "$PORT_CALLER" \
  --background "$MIXED_V2" --opt-in "$MIXED_PREFIX" --repeats 3
python3 "$T/allocation_summary.py" "$WORK/owner.json" "$WORK/owner-summary.json"
python3 "$T/fingerprint_check.py" --caller caller --dotnet dotnet --output "$WORK/wires.json"
~~~

The V2 and optional prefix catalogues must be equivalent, stopped and checkpointed. Each provider runs its actual seed producer. The baseline UAT stores its own original cache files at the player's data root. The 96 low-reuse soft geometries in every measured process must match the exact bytes from the public solver witnesses and the required hit/miss counts. The million mixed histories are background entries for SQLite-capable arms. The baseline does not understand this catalogue. Compare the pre-change port and current candidate on the same V2 background to isolate the fingerprint change; the optional fourth arm runs the current binary on the explicitly converted index. Original UAT uses its legacy frame probes and synchronous storage path. All arms include the public receiver, fitted mesh constructor, generated fixtures and managed redraw boundary. The candidate and port use the same instrumentation.

Each arm restarts CLR in every condition. Cold and warm hits use the same installation and same player's SaveDataFolderPath. OS file residency is checked with mincore before launch. Device cache and CLR code pages remain outside that control. The empty condition requires 96 real solves in a new installation. Both candidate labels create the default schema 2 there; only the retained-store conditions distinguish the optional index. A separate foreign-profile condition changes the player data root as well as starting a new process. The legacy UAT recomputes there. Switching saves within one player's normal installation preserves the original player root; the foreign-profile result is a different scenario. Output includes individual frame durations, process-wide GC overlap, owner CPU and JIT, first ready, backlog and working set. The RSS peak is process-wide and includes fixture setup, tracing and teardown. The frame interval includes the harness cadence. It ends before native graphics submission.

A separate untimed run measures inclusive allocations with GetAllocatedBytesForCurrentThread across real production call boundaries; nested totals overlap. After handoff, drainage and geometry digest verification, it tracks the 96 returned results, fitted parts and envelopes through weak references, promotes surviving objects using a forced collection, clears only the fixture's owner result table, and collects again. This is a diagnostic intervention after timing. It attributes reachability to the result table under the tested conditions. ArrayPool implementation internals, CLR GC initiation policy, allocations by the driver and final host rendering can also affect a GC pause. The original 126 ms event has no allocation stack or heap snapshot, so matching this workload cannot retrospectively identify one particular triggering object.

## Solved lower layer and game lifetime

Run the same harness again with a fresh work directory and `--layered`. This adds the public caller's actual outer `SelectFitBasis` dispatcher and overlapping-lower `SelectLocalFitBasis` to each successful installation before the first-ready marker. Bounds intersection uses the fixture's managed AABB implementation. One shared outer with a supplied alternate shape and 96 distinct newly installed lower meshes enter the dispatcher. Neither outer encloses the wider lower, so the public dispatcher follows its actual bounds checks into local surface probing. The post-selector checks require the otherwise unseen lower's envelope to already exist. The driver calls the outfit’s fit-basis entry once per installed lower. The complete pawn outfit scan, Unity renderer and native draw require game validation.

~~~sh
ARGS=(--core core --caller caller --dotnet dotnet --manifest "$WORK/contours/manifest.json" --work "$WORK/layered" --output "$WORK/lifetime.json")
python3 "$T/allocation_handoff.py" "${ARGS[@]}" --layered --port-core "$PORT_CORE" --port-caller "$PORT_CALLER" --background "$MIXED_V2" --repeats 3
python3 "$T/allocation_summary.py" "$WORK/lifetime.json" "$WORK/lifetime-summary.json"
python3 "$T/layer_controls.py" --work "$WORK/layered" --caller caller --port-caller "$PORT_CALLER" --output "$WORK/mutant.json" --dotnet dotnet
~~~

The lifetime intervention runs after timing, write drainage and bit verification. Observe the 96 actual lower `Part` keys and the envelopes just built by the selector. Check identity via the caller's own shared lookup. Re-enter the same simulated host Game, then replace the Game object through the public UAT's verbatim `SyncGame`. Its `ClearFittedParts` executes the production clear of both result collections. The host state and menu stop are adapters in this probe. Cancellation is exercised separately by the presentation/menu suite. One retained installed part models an active display owner at the transition. Drop that last owner, then count the weak witnesses again. The independent negative control restores the former strong dictionary in the otherwise identical final binary and requires the adverse 96/96 retention to reappear twice. Natural reclamation depends on the next GC; forced collections are confined to diagnostic processes.
