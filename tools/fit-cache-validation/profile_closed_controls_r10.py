"""Check index-only reuse counts and UAT's real filename/address rules on disposable inputs."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile

from profile_closed_cache import sqlite_profile, uat_profile


def index_fixture(path, version):
    keys=[bytes([i])*32 for i in range(1,4)]
    suffix=0
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA application_id=0x53464954")
        db.execute(f"PRAGMA user_version={version}")
        db.execute("CREATE TABLE fits(addr BLOB PRIMARY KEY,k BLOB,receipt BLOB) WITHOUT ROWID")
        db.execute("CREATE TABLE fit_templates(id INTEGER PRIMARY KEY,k BLOB,prefix BLOB,refs INTEGER)")
        prefix=b'p'*96
        def slot(key, receipt):
            nonlocal suffix
            suffix+=1
            db.execute("INSERT INTO fits VALUES (?,?,?)",(b'\x01'+suffix.to_bytes(32,'big'),key,receipt))
        # Counting the unscoped address in the compactor's four-slot group would
        # incorrectly cross the minimum stored-byte saving.
        for i in range(4):
            slot(keys[0],bytes([i]))
        for key in keys[:2]:
            db.execute("INSERT INTO fits VALUES (?,?,?)",(b'\x00'+key,None,None))
        if version==5:
            db.execute("INSERT INTO fit_templates VALUES(7,?,?,3)",(keys[1],prefix))
        for receipt in (b'a',b'b',None):
            slot(7 if version==5 else keys[1],receipt if version==5 or receipt is None else prefix+receipt)
        slot(keys[2],None)
        db.commit()


def expect_error(path, sql):
    with closing(sqlite3.connect(path)) as db:
        db.execute(sql)
        db.commit()
    try:
        sqlite_profile(path)
    except ValueError as e:
        if 'Unsupported address or unresolved full key' not in str(e):
            raise
        return str(e)
    raise AssertionError('Invalid catalogue accepted')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--uat-cache',type=Path,required=True,help='UAT seed directory containing real ref-*.fit files')
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    report={}
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp)
        for version in (4,5):
            path=root/f'v{version}.sqlite3'
            index_fixture(path,version)
            r=sqlite_profile(path)
            assert (r['rows'],r['distinctFullKeys'],r['excessRepeatFraction'],r['rowsWithNonUniqueKeyFraction'])==(10,3,0.7,0.9)
            assert r['templateEligibleFraction']==0.3 and r['eligiblePrefixBytesPerLinkedRow']==64
            assert r['eligiblePrefixLengthByRows']=={0:1,96:2}
            assert r['physicallyLinkedRows']==(3 if version==5 else 0)
            report['indexV'+str(version)]=r
        for key,sql in [('danglingTemplate',"UPDATE fits SET k=999 WHERE typeof(k)='integer'"),
                        ('unexpectedSlotNull',"UPDATE fits SET k=NULL WHERE typeof(k)='integer'"),
                        ('badLooseAddress',"UPDATE fits SET addr=x'00' WHERE k IS NULL AND substr(addr,2,1)=x'01'")]:
            trial=root/(key+'.sqlite3')
            shutil.copyfile(root/'v5.sqlite3',trial)
            report[key]=expect_error(trial,sql)
        src=next(a.uat_cache.glob('ref-*.fit'))
        uat=root/'uat'
        uat.mkdir()
        shutil.copyfile(src,uat/src.name)
        with src.open('rb') as f:
            f.seek(45)
            key=f.read(64).decode('ascii')
        shutil.copyfile(src,uat/(key+'.fit'))
        baseline=uat_profile(uat)
        assert baseline['rows']==2 and baseline['distinctFullKeys']==1
        shutil.copyfile(src,uat/'backup.fit')
        assert uat_profile(uat)==baseline
        wrong=('1' if key[0]=='0' else '0')+key[1:]
        shutil.copyfile(src,uat/(wrong+'.fit'))
        after=uat_profile(uat)
        assert after['rows']==2 and after['excludedDigestVersionEpochOrKey']==1
        report['uat']=dict(validBareAndSlot=baseline,backupCopyIgnored=True,mismatchedBareAddress=after)
    a.output.write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':main()
