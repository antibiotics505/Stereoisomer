# Empty installation, cancellation and first compositor pixels

## Managed controls

Start with the 96-result layered runner and its solver manifest from [the owner harness](ALLOCATION_HANDOFF.md). Build the runner with `--layered --build-only` using the core and caller under test. Every condition below starts a new process, new installation and new player directory. A sample must produce the 96 expected fitted vectors and normals, 96 solves and 96 commits. The measured first-ready clock starts at the first offered frame after the fixture loads the source meshes and obtains the store object. It excludes RimWorld startup, full scene initialization and native mesh presentation.

~~~sh
T=core/tools/fit-cache-validation
RUNNER="$WORK/layered/variants/candidate/bin/Release/net9.0/Runner.dll"
python3 "$T/first_install.py" --runner "$RUNNER" --manifest "$WORK/contours/manifest.json" --work "$WORK/first" --output "$WORK/first.json" --repeats 3
python3 "$T/first_install_summary.py" "$WORK/first.json" "$WORK/first-summary.json"
python3 "$T/handoff_cancel.py" --runner "$RUNNER" --caller caller --work "$WORK/cancel" --output "$WORK/cancel.json"
python3 "$T/presentation.py" --core core --caller caller --uat --output "$WORK/presentation.json"
~~~

`plain` uses the untouched owner benchmark DLL. `instrumented` is the unforced control for five separate perturbations. `prepare-methods` prepares non-generic managed methods and constructors in the selected owner/fit/store/queue types before opening the target store. Reflection, code compilation and CLR state affect this intervention. It does not warm target records. `no-collections` requests a 384 MiB no-GC region, checks zero collections throughout the interval and ends the region after drainage. `forced-gc` performs a real blocking compacting Gen2 in frame zero and requires the collection counter to register it. `writer-control` waits in the first actual worker persistence callback until a complete owner frame, adds 80 ms there, and then executes the real write. `geometry-control` spends 30 ms of owner work inside the first real fitted-part constructor. All controls run the actual solve, install and persist operations. The injected timings and reserved GC budget are laboratory interventions. Use `--normal-only` with a second independently built runner for an unforced candidate replay.

The held-answer test withholds a completed B solve on its real worker, initiates C and pumps its actual new answer before releasing B. The session case executes the public caller's `SyncGame`, `EndMenuWork`, actual `CancelSheets` and result-table clear. Typed adapters supply the outer Game/menu/detached work. The display owner in this probe records the last accepted installed Part. The presentation suite separately executes the original outfit publication, slot/order/native and retained-frame decisions through the managed draw path. Removing cancellation of the old jobs must reinstall B, invoke its old listener and add a real disk commit.

## Windows compositor pilot

Use a local test installation, a fixed camera and an unobstructed pawn. Use an unrotated physical output and select a small rectangle entirely within the game client. The visual recipient is the Windows compositor. Native GPU submission and physical display scanout are different boundaries. Cross-platform tests cover decoding, wrong pixels, stale publications, gaps, protection and occlusion. Native DXGI acquisition requires Windows 10+ and the Windows SDK.

1. Generate the observer into a fresh folder and build these two files into a separate copy of the paired caller with the user's normal game build. The generated `Clothing59.cs` replaces that file in the QA source checkout, and `PixelWitness.cs` is additional. Optional `--core core --smoke smoke.json` compiles its real Get/publication hooks against the managed presentation host. The observer writes TSV on a dedicated worker. Set `FIT_PIXEL_WITNESS` before launching the game to a fresh **absolute** local TSV filename outside the capture directory. Keep the game running for another second after capturing so a later host watermark can flush. The TSV contains only process-local IDs, wear order and QPC times.

   ~~~sh
   python3 pixel_witness.py --caller PATH_TO_CALLER --out NEW_QA_SOURCE_FOLDER
   ~~~

2. From an x64 Visual Studio Developer PowerShell, choose the game process ID and the rectangle in physical pixels relative to its selected output. The capture waits for the game to receive focus. Keep other windows, overlays, tooltips and cursor away from the region. Check paused or reproducible actor poses; use independently collected clean references from the same size and zoom. Record actual rapid A–B–C, canceled B, changed save and absent-then-3D cases. Also deliberately cover the pawn, display the wrong apparel, and repeat with an obsolete request; these runs should fail. Continue recording at least one frame after the target is wholly present.

   ~~~powershell
   .\capture_first_pixel.ps1 -OutputDirectory C:\FitQA\rapid01 -GameProcessId 1234 -Adapter 0 -Display 0 -X 850 -Y 450 -Width 160 -Height 200 -Seconds 15
   ~~~

3. The recorder uses DXGI Desktop Duplication. Each row has the compositor's last-present QPC and accumulated-frame count. It checks the requested process's foreground window, client bounds and intersections from higher Z-order windows before and after acquisition. Pointer-only updates do not count as new pixels. The auditor rejects missing/duplicate presentation timestamps, accumulated frames, protected surfaces, occlusion, incomplete streams, unexpected/ambiguous pixels and missing witness coverage. Content drawn internally by overlays, hardware composition outside Desktop Duplication, and changes between visibility checks remain limitations. The F8 marker is an operator timestamp; use the actual game request for a verified result.

4. Install Python 3 with Pillow and NumPy. Extract clean reference frames and a foreground mask. The default strict comparison uses the entire supplied mask with zero channel tolerance. Use the full ROI for both head and body, or supply a predeclared mask covering both. References can be a list of independently captured clean variants for each legal pose. Freeze references and mask before auditing the run. A missing wrong-equipment reference will normally classify as unknown.

   ~~~powershell
   py -3 first_pixel.py --capture C:\FitQA\old-reference --extract 5 --output old3d.png
   py -3 first_pixel.py --capture C:\FitQA\target-reference --extract 8 --output target3d.png
   py -3 first_pixel.py --capture C:\FitQA\native-reference --extract 3 --output native.png
   py -3 first_pixel.py --capture C:\FitQA\late-reference --extract 2 --output late.png
   py -3 first_pixel.py --capture C:\FitQA\rapid01 --full-mask --output mask.png
   py -3 first_pixel.py --self-test --output controls.json
   ~~~

5. Place the reference PNGs, the completed local witness TSV and an audit specification together. Select actual request IDs from the TSV and verify the expected pawn and worn item instance IDs independently in the game. In the example, request 12 begins the observation, 17 is the input whose completed appearance should win, and frame 84 ends the window. For an absent first frame, use `["native"]` under `allowedBefore`. For a retained result, use only the previously legal 3D state. Keep the endpoint within the intended transition.

   ~~~json
   {"witness":"outfits.tsv","mask":"mask.png","channelTolerance":0,
    "references":{"old3d":"old3d.png","target3d":"target3d.png","native":"native.png","late":"late.png"},
    "phases":[{"name":"rapid","request":12,"targetRequest":17,"actor":228,"expectedItems":[403,427],
               "endFrame":84,"allowedBefore":["old3d"],"target":"target3d"}]}
   ~~~

   ~~~powershell
   py -3 first_pixel.py --capture C:\FitQA\rapid01 --spec audit.json --output audited.json
   ~~~

A verified transition requires a pre-event frame showing a legal old/native state, a new matching publication by this process/session/actor/epoch/wear revision with the expected current item instances, and a later host watermark. After first completion, a later return to old/native fails. The report distinguishes the first target-specific changed pixel and the first complete matching appearance. Equal-looking states without discriminatory pixels are inconclusive. The compositor cannot distinguish two visually identical old and new meshes on its own. `--pixels-only` permits analysis of an uninstrumented run using `eventQpc` in the phase, but sets the verified verdict to null. An actual Windows record is necessary to report real visible milliseconds.

For a normal crossover after a core or caller change, use the same released F DLL as the reference. The script rebuilds the candidate from the selected checkouts with the reference's exact engine marker and verifies the compiled witnesses, source snapshot and every output. Four pairs alternate F/current and current/F in fresh processes.

~~~sh
python3 "$T/first_install_pair.py" --baseline-runner "$RUNNER" --core core --caller caller \
  --manifest "$WORK/contours/manifest.json" --work "$WORK/final-first" --output "$WORK/final-pair.json" --pairs 4
~~~

For a Windows operator's two-step calibration and real acquisition, see [the Windows capture guide](WINDOWS_FIRST_PIXEL.md).
