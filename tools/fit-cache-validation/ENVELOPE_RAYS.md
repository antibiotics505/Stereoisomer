# Envelope table parity and complete caller timing

The `GarmentEnvelope59` constructor samples the same fixed angles for every intersection. The candidate stores those directions once, using the existing float expression. This experiment compares two public builds on the same runtime. It checks construction, table bytes and the installed workload. Repeat the parity checks on the Windows runtime used by the game.

Use the manifest and frozen mixed-history V2 catalogue from [ALLOCATION_HANDOFF.md](ALLOCATION_HANDOFF.md). The measured candidate caller is `fcd833cb3d1a7c7bffd9377680bfdf58eb361e92`. Check out the caller before the direction table change as the second tree. Both executables must use the complete layered owner path. Run from the parent directory of core and caller, with absolute paths for the working directories.

~~~sh
git -C caller worktree add --detach "$E_CALLER" 4ac110c8ff01758e4267e2d4ef534d0e2e670cc9
T=core/tools/fit-cache-validation
B=(--core core --dotnet dotnet --manifest "$WORK/contours/manifest.json" --layered --build-only)
python3 "$T/allocation_handoff.py" "${B[@]}" --caller "$E_CALLER" --work "$WORK/rays-e" --output "$WORK/e.json"
python3 "$T/allocation_handoff.py" "${B[@]}" --caller caller --work "$WORK/rays-f" --output "$WORK/f.json"
python3 "$T/envelope_rays.py" --before-caller "$E_CALLER" --caller caller \
  --before "$WORK/rays-e/variants/candidate/bin/Release/net9.0/Runner.dll" \
  --after "$WORK/rays-f/variants/candidate/bin/Release/net9.0/Runner.dll" \
  --work "$WORK/ray-comparison" --manifest "$WORK/contours/manifest.json" \
  --background "$MIXED_V2" --output "$WORK/ray-paired.json" --repeats 3 --dotnet dotnet
~~~

For the table, mutation and disassembly checks alone, add `--check-only` and omit the background and output. Use a fresh work directory. The verifier confirms that the timed projects include their claimed production constructor plus the common allocation probe. It constructs both versions from two planar meshes defined verbatim in the public game integration code, 96 distinct solver results from the manifest, 32 seeded random meshes and five boundary cases. The planar equipment-card and emote meshes are public code fixtures, not installed clothing. Each input exercises four configurations of explicit cover, inferred cover, rear barrier, surface sampling or opacity masks. Compare presence and bytes of all three 64×64 arrays plus fitted height/step, exit and barrier fields. Replacing unit ray 1 with (1,0) must be detected.

For timing, each of six orders per arm uses a fresh process, the same 96 nonidentity lower layers, a live overlapping upper basis and a million-outfit mixed-history background. The fitted output bytes must match the independent solver manifest. The separate untimed controls require the solved lower's envelope to disappear after its last owner releases it. `paired.json` (or the selected output path) records raw per-frame counters, individual redraw/install/durable times and file residency. Summary also includes owner CPU, RSS and GC, first-ready and first-redraw opportunities, AB/BA tails and the local selection stage. Native RimWorld frames and installed assets require the Windows session.
