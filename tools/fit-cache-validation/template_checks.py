"""Exercise optional schema-5 opaque key/receipt templates through the real provider."""
import argparse
import copy
from contextlib import closing
import hashlib
import json
import multiprocessing
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

from migration_frames import pinned
from run import build

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'fit-cache-maintenance'))
import compact_store


def program(a,root):
    root.mkdir();exe=build(a,root);src=exe.parents[3]
    shutil.copy(HERE/'TemplateCases.cs',src)
    project=src/'Runner.csproj';project.write_text(project.read_text().replace('>Program</StartupObject>','>TemplateCases</StartupObject>'))
    r=subprocess.run([a.dotnet,'build',project,'--no-restore','-c','Release','-v','quiet','-p:UseSharedCompilation=false'],text=True,capture_output=True)
    if r.returncode:raise RuntimeError(r.stdout+r.stderr)
    return exe


def run(a,exe,mode,path):
    subprocess.run([a.dotnet,exe,mode,path.parent],check=True,capture_output=True)


def interrupted(path,target,boundary,pipe):
    connect=sqlite3.connect
    def trace(*args,**kwargs):
        db=connect(*args,**kwargs)
        def stop(sql):
            if sql==boundary:
                pipe.send(True)
                while True:time.sleep(1)
        db.set_trace_callback(stop);return db
    sqlite3.connect=trace;compact_store.compact(path,target)


def interrupt(path,target,boundary,expected):
    ctx=multiprocessing.get_context('spawn');receive,send=ctx.Pipe(False)
    proc=ctx.Process(target=interrupted,args=(path,target,boundary,send));proc.start()
    try:
        if not receive.poll(20) or not receive.recv():raise RuntimeError('Did not reach DDL boundary')
    finally:
        proc.kill();proc.join(10);receive.close();send.close()
    with closing(sqlite3.connect(path)) as db:assert db.execute('PRAGMA user_version').fetchone()==(expected,)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('core','caller','output'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--dotnet',default='dotnet');a=p.parse_args()
    with tempfile.TemporaryDirectory(prefix='fit-template-') as t:
        root=Path(t);new=program(a,root/'new');prior=copy.copy(a)
        prior.core=root/'old-core';prior.caller=root/'old-caller'
        pinned(a.core,'fe68162','SharedCore/Source',prior.core);pinned(a.caller,'fcd833c','Source',prior.caller)
        old=program(prior,root/'old')
        path=root/'install'/'ClothingFitCache59'/'fits.sqlite3';path.parent.mkdir(parents=True)
        run(a,old,'seed',path);compact_store.compact(path,'prefix4');run(a,new,'read',path)
        malformed=root/'bad-v4'/'fits.sqlite3';malformed.parent.mkdir();shutil.copyfile(path,malformed)
        with closing(sqlite3.connect(malformed)) as db:
            db.execute("UPDATE fits SET k=1 WHERE addr=(SELECT min(addr) FROM fits)");db.commit()
        try:compact_store.compact(malformed,'templates')
        except ValueError:pass
        else:raise AssertionError('An untyped legacy key became a dictionary reference')
        with closing(sqlite3.connect(malformed)) as db:assert db.execute('PRAGMA user_version').fetchone()==(4,)
        for target,orig,dest in [('templates',4,5),('prefix4',5,4)]:
            interrupt(path,target,'PRAGMA user_version='+str(dest),orig);run(a,new,'read',path)
            interrupt(path,target,'VACUUM',dest);run(a,new,'read',path)
            if dest==5:run(a,old,'declines',path)
            else:run(a,old,'read',path)
        compact_store.compact(path,'templates');compact_store.compact(path,'templates');run(a,new,'read',path)
        key=lambda i:hashlib.sha256(('key-'+str(i)).encode()).digest()
        addr=b'\1'+hashlib.sha256(b'slot-0').digest()
        with closing(sqlite3.connect(path)) as db:
            assert [r[0] for r in db.execute('SELECT refs FROM fit_templates')]==[8,8]
        for tag,stmt,values in [('bad-prefix',"UPDATE fit_templates SET prefix=x'00' WHERE k=?",(key(0),)),
                                ('bad-address','UPDATE fits SET k=(SELECT id FROM fit_templates WHERE k=?) WHERE addr=?',(key(1),addr))]:
            other=root/tag/'fits.sqlite3';other.parent.mkdir();shutil.copyfile(path,other)
            with closing(sqlite3.connect(other)) as db:db.execute(stmt,values);db.commit()
            run(a,new,tag,other)
        run(a,new,'mutate',path)
        with closing(sqlite3.connect(path)) as db:
            assert db.execute('SELECT k,refs FROM fit_templates').fetchall()==[(key(1),8)]
            assert db.execute("SELECT count(*) FROM fits WHERE typeof(k)='integer'").fetchone()==(8,)
        compact_store.compact(path,'prefix4');compact_store.compact(path,'templates');run(a,new,'clear',path)
        with closing(sqlite3.connect(path)) as db:
            assert all(db.execute('SELECT count(*) FROM '+name).fetchone()==(0,) for name in ('fit_templates','fits','payloads','objects'))
        compact_store.compact(path,'templates')
        with closing(sqlite3.connect(path)) as db:
            assert db.execute('PRAGMA user_version').fetchone()==(4,)
            assert not db.execute("SELECT 1 FROM sqlite_schema WHERE name='fit_templates'").fetchone()
        a.output.write_text(json.dumps(dict(emptyRetuneRestoresV4=True,opaqueRows=16,sharedPrefixesDistinctKeys=2,interruptedTransitions=4,
            previousDeclines=True,downgradedRealReader=True,damagedPrefixMiss=True,wrongTemplateAtAddressMiss=True,
            ambiguousLegacyIntegerRefused=True,refusedWrongKeys=True,reusedTemplates=True,cancelledAfterPut=True,reclaimedFinalReference=True,
            nullEmptyAndDivergentOpaqueBytes=True,retuned=True,cleared=True),indent=2)+'\n')


if __name__=='__main__':main()
