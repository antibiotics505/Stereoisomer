"""Measure clean SQLite growth at larger cardinalities using the same source-aware producer as run.py."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from run import build, roots, run

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--core", type=Path, required=True)
parser.add_argument("--caller", type=Path, required=True)
parser.add_argument("--dotnet", default="dotnet")
parser.add_argument("--rows", type=int, nargs="+", default=[1000, 10000])
parser.add_argument("--vertices", type=int, default=256)
parser.add_argument("--scenario", choices=["shared", "unique", "sparse"], default="sparse")
parser.add_argument("--revision", choices=["previous", "candidate"], default="candidate",
                    help="measure the pinned previous optimization or the current paired checkout")
args = parser.parse_args()
if min(*args.rows, args.vertices) <= 0:
    parser.error("Rows and vertices must be positive")

with tempfile.TemporaryDirectory(prefix="fit-cache-size-") as root:
    tmp = Path(root)
    exe = build(args, tmp, False, previous=args.revision == "previous")
    for n in dict.fromkeys(args.rows):
        where = roots(tmp, str(n))
        variants = max(1, n // 16) if args.scenario == "shared" else n
        run(args, exe, "seed", where, n, args.vertices, variants, scenario=args.scenario)
        db, = where[0].rglob("fits.sqlite3")
        inspect = Path(__file__).with_name("inspect_store.py")
        summary = json.loads(subprocess.check_output([sys.executable, str(inspect), str(db)]))
        if summary["fit_records"] != n:
            raise RuntimeError("Committed fit count does not match the workload")
        print(json.dumps(dict(revision=args.revision, scenario=args.scenario, vertices=args.vertices, **summary)), flush=True)
