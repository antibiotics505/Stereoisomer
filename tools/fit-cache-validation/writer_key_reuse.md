# First-party input and slot identity across saves

This functional experiment compiles the public providers and uses generated input meshes from the existing CORPUS fixtures. It takes no installed data or game assemblies. Run with two public checkouts and a .NET 9 SDK. Use a fresh scratch directory.

~~~sh
python3 "$CORE/tools/fit-cache-validation/writer_key_reuse.py" --core "$CORE" --caller "$CALLER" \
  --dotnet "$DOTNET" --work "$WORK/writer-key" --output "$RESULT/writers.json"
~~~

For panels the harness calls the unmodified lazy FitInput.Key, which executes the private ComputeKey, then the production FitStore and the real PanelFitKernel59.Solve on misses. The panel request itself is constructed in the fixture using a fixed authored policy and fixed mesh and support geometry. For sheets it calls the unmodified AutomaticClothingFit59.Fit entry with its synchronous completion contract and checks the result origin reported by the real provider. Both workloads require an output different from the source, a successful initial store and byte-identical fitted positions and normals. The probe uses the actual compiled provider sources again after removing the frame harness's optional stopwatch hooks.

Each new-process trial receives its own closed copy of the seed and an empty save directory. It changes only one input. Appending an outer cosmetic label changes OrderedDefs, which also changes the public slot address. The receipt signature is held constant. The signature-only case keeps the original slot, garment and full outfit. The slot-only case changes FitSlot.Context while keeping its index, target, outfit, geometry and signature fixed. Every trial checks a wrong key and checks the original key at both addresses before invoking the provider. It then reopens from an independent process and save directory and verifies exact geometry without another publication. All geometry comparisons operate on the raw float32 vector bytes.

Separate, deliberately damaged binaries remove the outfit-label and signature components from the panel key, or the slot and signature components from the sheet key. Each must produce a real erroneous hit after changing the signature on the same slot. The report retains both observed outcomes and the failed guard; only the validation copies contain these changes. A hit on the wrong signature is an identity failure even when this controlled experiment holds the resulting geometry constant.
