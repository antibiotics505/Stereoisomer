"""Build one small mixed schema-5 install using matched independently solved geometry and the public writer."""
import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import random
import shutil
import sqlite3
import subprocess
import sys

from audit_growth import audit
from outfit_scale import address
from run import build
from scale_compare import connect, logical_rows
from storage_corpus import build_entry

HERE = Path(__file__).resolve().parent


def dump(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def geometry_file(folder, name):
    rel = Path(name)
    if rel.parent != Path('blobs') or rel.suffix != '.bin':
        raise ValueError('Unexpected corpus geometry path')
    path = folder / rel
    if hashlib.sha256(path.read_bytes()).hexdigest().upper() != rel.stem.upper():
        raise ValueError('Published geometry oracle differs')
    return path


def fixture_rows(manifest, dest, pairs, seed):
    if pairs < 2 or pairs % 2:
        raise ValueError('Use a positive even number of pairs')
    corpus = json.loads(manifest.read_text())['rows']
    if len({r['key'] for r in corpus}) != len(corpus):
        raise ValueError('Expected independent full keys for the source sweep')
    rng = random.Random(seed)
    out = []
    for fmt in (5, 15):
        population = sorted((r for r in corpus if r['format'] == fmt), key=lambda r:r['slotId'])
        for orig in rng.sample(population, pairs // 2):
            for field in ('source', 'body'):
                source = geometry_file(manifest.parent, orig[field])
                target = dest / orig[field]
                if not target.exists():
                    shutil.copyfile(source, target)
            # The same signed receipt body cannot belong to two distinct legal slots. Give the
            # two measured rows equal-width contexts, and randomize which physical row gets which.
            labels = list('ABCD')
            rng.shuffle(labels)
            key = orig['key']
            inline = hashlib.sha256(b'inline-fixture-v1' + bytes.fromhex(key)).hexdigest().upper()
            group = []
            for i, label in enumerate(labels):
                ctx = orig['context'] + '/' + label
                addr = address(orig['shape'], '\n'.join(orig['outfit']), orig['target'], ctx, orig['index'])
                group.append(dict(orig, context=ctx, slotId=addr[1:].hex().upper(), key=inline if i == 0 else key))
            out.append(group)
    rng.shuffle(out)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('core', 'caller', 'manifest', 'work', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--dotnet', default='dotnet')
    parser.add_argument('--pairs', type=int, default=512)
    args = parser.parse_args()
    args.core = args.core.resolve()
    args.caller = args.caller.resolve()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=False)
    data = work / 'cases'
    (data / 'blobs').mkdir(parents=True)
    groups = fixture_rows(args.manifest.resolve(), data, args.pairs, 20261207)
    rows = [row for g in groups for row in g]
    if len({row['slotId'] for row in rows}) != len(rows) or len({row['key'] for row in rows}) != 2*len(groups):
        raise ValueError('Fixture identities collided')
    shuffled = rows.copy()
    random.Random(90482).shuffle(shuffled)
    dump(data / 'manifest.json', {'rows':shuffled})
    runner = work / 'runner'
    runner.mkdir()
    exe = build(args, runner)
    build_entry(args, exe, 'CorpusReplay')
    original = work / 'seed'
    install = original / 'install' / 'ClothingFitCache59'
    original.mkdir()

    def read(root, action, cases):
        dump(data / 'manifest.json', {'rows':cases})
        result = subprocess.run([args.dotnet, exe, root, action, data], capture_output=True, text=True)
        if result.returncode or int(result.stdout.splitlines()[-1]) != len(cases):
            raise ValueError('Provider failed '+action+': '+result.stdout+result.stderr)

    read(original, 'seed-snapshot', shuffled)
    before = audit(install / 'fits.sqlite3')
    subprocess.run([sys.executable, HERE.parent/'fit-cache-maintenance/compact_store.py',
                    install/'fits.sqlite3', '--layout', 'templates'], check=True, capture_output=True)
    read(original, 'read-packets', shuffled)
    after = audit(install / 'fits.sqlite3')
    if before['rowsSha256'] != after['rowsSha256'] or before['catalogueSha256'] != after['catalogueSha256']:
        raise ValueError('Maintenance changed full rows or packet bytes')
    samples = []
    summary = Counter()
    with closing(connect(install/'fits.sqlite3')) as db:
        data_rows = {a[1:].hex().upper():(key.hex().upper(),fmt,p,b,h,receipt,stamp)
                     for a,key,fmt,p,b,h,receipt,stamp in logical_rows(db)}
        modes = dict(db.execute('SELECT hex(substr(addr,2)),typeof(k) FROM fits'))
        hashes = dict(db.execute('SELECT id,hex(hash) FROM objects'))
        for inline, template, *_ in groups:
            match = {}
            for kind, row, storage in [('inline',inline,'blob'), ('template',template,'integer')]:
                slot = row['slotId']
                key,fmt,p,b,h,receipt,stamp = data_rows[slot]
                if modes[slot] != storage or key != row['key'] or fmt != row['format']:
                    raise ValueError('Layout, full key or format mismatch')
                match[kind] = dict(Slot=slot, Key=key, Format=fmt, Payload=hashes[p], Basis=hashes.get(b))
            ia, ta = (data_rows[row['slotId']] for row in (inline,template))
            if ia[0] == ta[0] or ia[1:5] != ta[1:5] or ia[4] is None or ia[6] == ta[6]:
                raise ValueError('Geometry/history addresses differ or row authorization aliased')
            if len(ia[5]) != len(ta[5]) or sum(a!=b for a,b in zip(ia[5],ta[5])) != 1:
                raise ValueError('Matched receipt bytes differ beyond one equal-width context character')
            summary[f'format{ia[1]}Basis{int(ia[3] is not None)}'] += 1
            samples.append(match)
    # Negative: the other member has precisely the same geometry, basis, epoch, history
    # and supported signature. Its full key still has no right to this address.
    swapped = [dict(a, key=b['key']) for g in groups for a,b in ((g[0],g[1]),(g[1],g[0]))]
    read(original, 'wrong-key', swapped)
    fault = work / 'fault'
    fault_db = fault/'install/ClothingFitCache59/fits.sqlite3'
    fault_db.parent.mkdir(parents=True)
    shutil.copyfile(install/'fits.sqlite3', fault_db)
    victims = [groups[0][0],groups[1][1]]
    twins = [groups[0][1],groups[1][0]]
    history_victim = groups[2][0] if len(groups) >= 3 else groups[0][2]
    with closing(sqlite3.connect(fault_db)) as db:
        with db:
            addr = lambda row: b'\x01'+bytes.fromhex(row['slotId'])
            for row,twin in zip(victims,twins):
                changed = db.execute('UPDATE fits SET stamp=(SELECT stamp FROM fits WHERE addr=?) WHERE addr=?',
                                     (addr(twin),addr(row))).rowcount
                if changed != 1:
                    raise ValueError('Wrong corruption target')
            # The other ordered history is valid and already in this store.
            before_h, after_h = (db.execute('SELECT h FROM fits WHERE addr=?',(addr(r),)).fetchone()[0]
                                 for r in (history_victim,groups[1][0]))
            if before_h == after_h:
                raise ValueError('Selected histories did not differ')
            db.execute('UPDATE fits SET h=? WHERE addr=?',(after_h,addr(history_victim)))
    read(fault, 'bad-stamp', victims+[history_victim])
    good = twins
    read(fault, 'read', good)
    # Deliberately ask the denied-read assertion to accept two intact rows as misses.
    dump(data/'manifest.json', {'rows':good})
    guard = subprocess.run([args.dotnet, exe, fault, 'bad-stamp', data], capture_output=True, text=True)
    if not guard.returncode or 'Unexpected fit hit on denied identity' not in guard.stderr:
        raise ValueError('Denied-read control did not detect intact rows')
    dump(data/'manifest.json', {'rows':shuffled})
    dump(work/'pairs.json', samples)
    destination = work/'ClothingFitCache59'
    destination.mkdir()
    shutil.copyfile(install/'fits.sqlite3', destination/'fits.sqlite3')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    dump(args.output, dict(pairs=len(samples), schema=5, rows=len(rows), pairKinds=dict(summary),
        seedOrder=90482, chosenSeed=20261207, eligibleSweepRows=len(json.loads(args.manifest.read_text())['rows']),
        samePacketIdsAcrossEveryPair=True, sameHistoryPacketIdAcrossEveryPair=True, matchingReceiptExceptContextByte=True,
        rowsHaveIndependentStamps=True, allProviderBodiesHistoriesChecked=len(rows),
        swappedFullKeysRejected=len(swapped), otherValidStampsRejected=len(victims), changedHistoryRejected=1, intactTwinsAfterCorruption=len(good),
        everyDecodedBodyMatchesSolver=True, everyReferencedBasisMatchesSolver=True, wrongEpochAndFormatRejected=len(rows),
        intactRowsFailDeliberateDenial=True, before=before, after=after,
        sampleSha256=hashlib.sha256((work/'pairs.json').read_bytes()).hexdigest(),
        dbSha256=hashlib.sha256((destination/'fits.sqlite3').read_bytes()).hexdigest()))


if __name__ == '__main__':
    main()
