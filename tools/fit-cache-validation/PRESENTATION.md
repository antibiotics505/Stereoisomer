# Appearance, engine identity and Windows capture

The paired provider commit is [2bbc5c3](https://github.com/antibiotics505/1-Isorimyl-7-3D-neoratkinane/commit/2bbc5c3dc566fd1e612e212404677a69dde1ab38). Run the commands from the directory containing checkouts named `core` and `caller`. Fetch the original UAT commits and the earlier performance revisions if using shallow clones. Keep each timing run on its own. Use Python 3.12 and a .NET 8+ SDK for the combined suite. The recorded runs used SDK 9.0.100.

## Managed tests

```sh
python3 core/tools/fit-cache-validation/presentation.py --core core --caller caller --output presentation.json
python3 core/tools/fit-cache-validation/identity.py --core core --caller caller --output identity.json
python3 core/tools/fit-cache-validation/slow_frames.py --core core --caller caller --output actual-receipt.json
python3 core/tools/fit-cache-validation/slow_frames.py --core core --caller caller --receipt prebuilt --output prebuilt-receipt.json
python3 core/tools/fit-cache-validation/slow_frames.py --core core --caller caller --variants previous candidate --first-read-path --output first-read-path.json
python3 core/tools/fit-cache-validation/slow_frames.py --core core --caller caller --pose-checks-only --output pose-wire.json
python3 core/tools/fit-cache-validation/frames.py --core core --caller caller --last-presentation-baseline --raw --output frame-matrix.json
python3 core/tools/fit-cache-validation/maintenance.py --core core --caller caller --last-presentation-baseline --output maintenance.json
python3 core/tools/fit-cache-validation/menu.py --core core --caller caller --output menu.json
python3 core/tools/fit-cache-validation/run.py --core core --caller caller --task regression --output regression.json
```

The presentation test compiles public game-side decisions, including figure ownership, outfit publication, native filters, headwear selection, equipment ownership and the garment loop through final tint selection. Typed stand-ins supply the host frame, fit results and graphics. Its old control uses the 0595f32 / 94cd7cb pair. The test deliberately delays body and head results independently, reorders notifications, changes the current game, destroys a retained mesh and clears a queue without a completion. Each targeted protection is then removed separately and must fail its specific assertion. The per-frame output includes garment and shell identities. An actor with a compatible prior appearance must keep it while waiting. An actor without one uses the current native appearance until the first complete result.

The identity test uses a fixed runner and separately loads two builds of a small synthetic IsoRim marker in fresh processes. It normalizes the PE compiler timestamp and verifies every DLL byte outside the actual module GUID is identical. The soft path changes the body support radius at a fixed slot. The rigid path changes the lower-layer support at a fixed slot and also compares its prepared envelope sample. The table per phase records rows already on disk, matching exact keys, verified hits, publications, and digest of the fitted output. Direct byte comparison with an independent cold solve is part of the test. Equivalence for an installed IsoRim revision requires independent evidence. The production key retains its existing module identifier.

The pose-wire regression uses the actual stores from UAT, the preceding candidate and the current provider to write five V15 records each. The candidate reads each set in a new process and compares bytes. Its decoder handles the canonical four-character `null` without loading JSON metadata. Whitespace-wrapped null, an empty array and nested values follow the existing parser. The malformed case must fail decoding even though the storage envelope is intact.

The owner-frame test runs the public contact solver, receipt and managed fitted-part construction on connected synthetic meshes. It returns positions and normals on redraw. GPU upload and first visible pixels require the game. The optional first-read profile follows one delivered key through its workers and owner. Run that probe separately, since enabling more clocks and scopes can change cold JIT and scheduling. In the full frame and maintenance matrices, `lastPresentation` denotes the 0595f32 / 94cd7cb pair and `previous` denotes the original schema-1 storage prototype. See the [measurement definitions](README.md#owner-frame-attribution) for counters and controls.

## Windows capture

Run the uninstrumented UAT, previous and paired candidate with identical game build, data, camera, outfit changes, poses, timing and disk contention. Keep the profile, saves, captures and game assemblies at the installation under test. Start with an old outfit already visible. Record the pawn and garment identities for rapid A → B → C, A → B → A, head-only and body-only waits, cancel, queue clear without completion, a different save, a pawn that first appears without a published outfit, and loss of a previously displayed mesh. Capture actual frames across each transition. Match the first complete C to the equipped item identities and compare its geometry with the original solver. Also run a frame where the native renderer intentionally suppresses the head.

For CPU attribution, generate a separate, paired QA source overlay:

```sh
python3 core/tools/fit-cache-validation/trace_sources.py --core core --caller caller --out apparel-trace-overlay --smoke trace-smoke.json
```

Use a fresh output directory. Copy the emitted files over the corresponding **separate QA build checkouts**, include the generated shared `FitTraceSource.cs`, and build through the normal Windows game packaging workflow. The public export omits the game assemblies, assets and complete build inputs. The smoke test exercises the provider and storage events in a managed process. A game-side capture also exercises figure and renderer events.

On a diagnostics-enabled .NET game process, start the session before reproducing the change. Replace 1234 with the PID hosting the mod code.

```powershell
dotnet-trace collect --process-id 1234 --providers "Stereoisomer-ApparelFit:0xFFFFFFFFFFFFFFFF:4,Microsoft-Windows-DotNETRuntime:0x11:5" --output outfit.nettrace
```

Read `Measured(stage,key,actor,startTicks,endTicks,tickFrequency)` with the emitting thread ID. Durations in milliseconds are `1000 * (endTicks-startTicks) / tickFrequency`. Correlate queued/read/solve/envelope/install by fit key and outfit/mode/draw by actor and enclosing frame. A zero-duration mark identifies the decision to hold, select native, or publish. Nested elapsed spans overlap. The host draw span covers CPU entry to return of the public `Graphics.DrawMesh` call. Use the host graphics profiler or ETW present events and a frame capture to establish upload, render-queue submission, first presented frame and visible pixels. Attribute IPC only with corresponding send/receive or wait events. Collect the game and any separate renderer process on the same clock. Record an uninstrumented control to quantify tracing overhead.

For the disk matrix, keep NTFS logical size and allocated size, DB/WAL/SHM peaks, post-drain size, verified hits and first-result time as separate columns. Record warm/empty and process-cold/OS-cold conditions, occupied writer duration, read/write queues and RSS. Preserve `ReadReceipts().Recent` per slot through reopen, changed load order and old-schema migration.

## Comparison with an offline mesh candidate

Replay the same ordered inputs, source meshes, topology, body/lower-layer supports, policy and engine build through both implementations. Carry all attempted inputs and failure reasons forward. For the common successes, report solved count, non-identity count, unique payloads, allocated bytes including indexes, and maximum position/normal error. Compare the complete float32 streams on cold solve and verified disk hit. Also measure the per-entry resident index against the same empty-process baseline. Record offline locked-read times separately from in-game owner frames, cross-save first pixels and the real writer backlog.
