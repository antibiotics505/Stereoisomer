# Authenticated inline and template point reads in one small V5 store

Use the mixed fixture produced by `matched_fixture.py`. The [fixture and cross-key packet ledger](MATCHED_V5_FIXTURE.md) includes the commands and byte-level checks. Each pair has distinct logical addresses and full keys, a shared exact payload, optional basis and complete history, and independently authenticated rows. The per-slot receipt includes its own context. The driver checks schema, actual storage class, both keys, formats, object IDs and hashes before timing. Each real `ReadCurrentOnWorker` must return the expected epoch and exactly the expected payload and basis digests. The fixture's separate provider audit checks the decoded meshes and ordered histories. Default storage, game scheduling and production sources are untouched.

On Linux with Python 3.11+, a .NET SDK, and cc, set `D` to a **small** generated fixture directory containing `pairs.json` and `ClothingFitCache59/fits.sqlite3`. Set `W` to a fresh working directory. From the directory containing the two checkouts:

~~~bash
T=core/tools/fit-cache-validation
D=r11-work/paired
W=r11-work/mixed
mkdir -p output
python "$T/mixed_v5_points.py" --core core --caller caller --work "$W" --prepare
for mode in normal clock diagnostic
do
  python "$T/mixed_v5_points.py" --core core --caller caller --work "$W" \
    --db "$D/ClothingFitCache59/fits.sqlite3" --pairs "$D/pairs.json" \
    --mode "$mode" --trials 3 --output "output/$mode.json"
done
python "$T/mixed_v5_report.py" --pairs "$D/pairs.json" \
  --raw output/normal.json output/clock.json output/diagnostic.json --output output/summary.json
python "$T/mixed_v5_controls.py" --build "$W" --database "$D/ClothingFitCache59/fits.sqlite3" \
  --pairs "$D/pairs.json" --dotnet dotnet --output output/controls.json
~~~

Each fresh process shuffles the same pair IDs from a recorded seed. Within a pair it reads inline then template or the reverse, alternates the lead across successive pairs, and inverts every pair's lead in the other process with the same seed. Successive trials also reverse the launch order. The first pass requires zero resident target pages at process launch, observed with mincore after fsync and DONTNEED on the stopped file. Later points in that first pass can benefit from earlier reads of the same object pages. The second pass repeats the identical sequence through the same database instance. The report retains each process-first read, both positions, basis absence and template-minus-inline differences from individual pairs. All percentiles use nearest rank.

The normal binary uses untouched production sources. In two separate modes the diagnostic binary marks the twelve stages of the same production method. The clock-only mode records Stopwatch ticks. The OS diagnostic mode samples thread CPU, runnable delay, thread block-read bytes, actual pread count/bytes/wall for the target inode, thread JIT and process GC pause. The metadata interval covers epoch and fitted-row fields including complete reconstructed receipt, hashes and stamp. Row authentication compares the full key and verifies the full row stamp. The payload and basis copies, payload SHA and optional basis SHA have distinct intervals. The return interval includes publication epoch observation. If a row has no basis, its basis intervals cover only the presence branches. The basis is never synthesized. CPU, runnable wait, GC and pread wall can overlap. Consecutive-marker observations and the uninstrumented process timings are reported separately. The runnable, park, hash, lost-marker, and inode controls run after the performance session.

In the 512-pair Linux fixture the packet identities matched across both row kinds, including the 56 pairs without a basis. Six uninstrumented processes yielded 3,072 point clocks per kind/pass. Times below are in milliseconds.

| Sweep and physical representation | p50 | p95 | p99 | Maximum |
|---|---:|---:|---:|---:|
| Target cold at launch, inline | 0.011387 | 0.118848 | 0.409444 | 19.066774 |
| Target cold at launch, template | 0.011868 | 0.113259 | 0.469173 | 17.735270 |
| Same process second pass, inline | 0.010155 | 0.028573 | 0.078818 | 1.128180 |
| Same process second pass, template | 0.010506 | 0.029294 | 0.070956 | 1.235562 |

Warm p95 increased for templates in five of six processes. The within-pair warm difference was +0.261 µs at p50 and +5.538 µs at p95. Position mattered. When the template row led, its paired median difference was +0.851 µs, compared with −0.321 µs when read second. On the cold-at-launch sweep p95 for first/second positions was 0.194/0.050 ms inline and 0.199/0.049 ms template. The true new-process first reads in the three matched seeds were 15.62/17.17, 19.07/17.21 and 15.19/17.74 ms (inline/template). Each starts with an empty target page cache, initial connection setup and runtime compilation.

In a separate clock-only run, the warm SQLite step medians were 3.705/4.016 µs. Managed metadata extraction was 0.771/0.771 µs, full row authentication 0.881/0.881 µs, payload copy 0.180/0.180 µs, basis copy 0.150/0.150 µs, payload SHA 1.423/1.422 µs, and basis SHA 0.761/0.761 µs. The median consecutive timestamp interval was 0.020 µs. The larger native-counter sampler had a 0.932 µs median interval. All warm inode preads in that independent diagnostic were in SQLite step, 4,494 calls and 18,366,642 returned bytes per representation, with zero task block-read bytes. Meanings differ between filesystem reads and physical storage. First passes recorded 5,305/5,381 preads and 7,507,968/8,368,128 task block-read bytes. Runnable delay summed over the 3,072 warm reads was 0.0078/0.0127 ms. The workload measures Linux synchronous storage-worker points in a 2,646,016-byte file; Windows winsqlite3, NTFS and actual game frames remain separate.

A second build and full run used a fresh copy of the same 2,646,016-byte file, the same 512 pairs, and the same three counterbalanced trials. Warm paired template-minus-inline median was +0.260 µs. Warm SQLite step medians were 3.876 and 4.146 µs. The pooled warm p95 was 42.263/46.310 µs (inline/template), with templates higher in four of six processes. The warm maximum reversed to 3.128/1.887 ms. On the cold-at-launch sweep the p95 also reversed to 77.957/83.165 µs. These two runs repeat a small median step difference and show how the tails move between runs. Neither captures the earlier ten-million-store outlier.

The fault controls inject at read 8. They accept four or more pairs and sample up to twelve.
