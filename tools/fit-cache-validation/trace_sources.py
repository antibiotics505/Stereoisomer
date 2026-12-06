"""Create an optional paired source overlay for on-device EventPipe or ETW collection."""
import argparse
import json
import os
import subprocess
from pathlib import Path
import re
import shutil
import tempfile


HERE=Path(__file__).resolve().parent
TRACE="global::SharedFigureRuntime.Diagnostics.FitTraceSource"
# Mark boundaries in the public provider. Nested spans share a monotonically increasing
# time base. An undifferentiated host call is not evidence of IPC, upload or presentation.
SPANS=[
    ("core","FitCacheDatabaseV2","byte[]? ReadSnapshot(", "SQLite.probe", "key"),
    ("core","FitCacheDatabaseV2","bool WriteWithHistory(", "SQLite.write", "key"),
    ("core","FitCacheDatabaseV2","void Publish(FitSqlite", "SQLite.publish", ""),
    ("core","FitPayloadCodecV2"," Pack(byte[] payload,", "Codec.pack", ""),
    ("core","FitPayloadCodecV2"," Unpack(byte[] data,", "Codec.unpack", ""),
    ("caller","Clothing59","static Outfit Get(Pawn p)", "Outfit.resolve", '"",p.thingIDNumber'),
    ("caller","Clothing59","void Build(Pawn p,", "Outfit.build", '"",p.thingIDNumber'),
    ("caller","Clothing59","void Draw(FigureFrame f,", "Outfit.draw", '"",f.Pawn.thingIDNumber'),
    ("caller","AutomaticClothingFit59","Result Fit(string def,", "Fit.request", ""),
    ("caller","ClothingFitCache59","string Key(string def,", "Fit.key", ""),
    ("caller","ClothingFitCache59","string Fingerprint(Part part)", "Mesh.fingerprint", ""),
    ("caller","FitStore","string EncodeId(FitSlot slot)", "Fit.slot", ""),
    ("caller","ReferenceCatalog59","FitReceipt Receipt(OutfitKey outfit,", "Fit.receipt", ""),
    ("caller","ReferenceAdapter59","Result InstallPanelFit(", "Panel.install", ""),
    ("caller","SheetFitWork59"," Epoch) TryReadSheet(", "Sheet.read", "input.Key"),
    ("caller","SheetFitWork59","SheetData DecodeSheet(", "Sheet.decode", "key"),
    ("caller","SheetFitWork59","SheetAnswer WithEnvelope(", "Sheet.envelope", "input.Key"),
    ("caller","SheetFitWork59","SheetAnswer ComputeSheet(", "Sheet.solve", "input.Key"),
    ("caller","SheetFitWork59","Result InstallSheet(", "Sheet.install", "input.Key"),
    ("caller","SheetFitWork59","void PumpSheets()", "Sheet.pump", ""),
    ("caller","FitStore","byte[]? ReadSheet(string key,FitSlot?", "Sheet.storeRead", "key"),
    ("caller","Playback","internal Part(Part source,Vector3[] fitted,Vector3[] fittedNormals,", "Part.create", ""),
    ("caller","Playback","void DrawOwnedFigure(FigureFrame frame)", "Figure.draw", '"",frame.Pawn.thingIDNumber'),
]
# Host API calls only; do not interpret the return as GPU completion.
DRAW_FILES=("ElasticMotion52","EquipmentMount59","Playback")


def apply(core,caller,out,migration_only=False):
    sources={"core":core/"SharedCore/Source","caller":caller/"Source"}
    # Validate every marker first. A checkout with a different signature must not
    # produce a plausible but incomplete profiler.
    edits={}
    # A common migration-only overlay also works on the two preceding V2 pairs.
    presentation_files={"Clothing59","Playback"}
    spans=[s for s in SPANS if not migration_only or s[1] not in presentation_files]
    legacy=(sources["caller"]/"FitStore.Legacy.cs").read_text()
    db_source=(sources["core"]/"FitCacheDatabaseV2.cs").read_text()
    if "bool WriteGeometryWithHistory(" in db_source:
        spans.extend([
            ("core","FitGeometryEncoding","static GeometryPackets Create(","Codec.geometryPack",""),
            ("core","FitCacheDatabaseV2","bool WriteGeometryWithHistory(","SQLite.writeGeometry","key")])
    if "int ImportGeometryBatch(" in db_source:
        spans.append(("core","FitCacheDatabaseV2","int ImportGeometryBatch(","SQLite.importGeometryGroup",""))
    if "FitPayloadCodecV2.GeometryPackets GeometryForWrite(" in db_source:
        spans.append(("core","FitCacheDatabaseV2","FitPayloadCodecV2.GeometryPackets GeometryForWrite(","Codec.planLookup",""))
    spans.extend([
        ("core","FitCacheDatabaseV2","FitSqlite? Open(bool create)","SQLite.openSchema",""),
        ("core","FitCacheDatabaseV2","void ReturnReader(FitSqlite db)","SQLite.returnReader",""),
        ("core","FitDiskStorage","static byte[] Verified(","V1.readVerify",""),
        ("caller","ClothingWarmMenu59","static void Tick()","Menu.tick",""),
        ("caller","FitStore.Legacy","void ImportOne(","V1.target","stem"),
        ("caller","SheetFitWork59","void OfferSheet(","Sheet.offer","fitted.CacheKey"),
        ("caller","FitStore.Writer","FitWriteAdmission TryEnqueue(","Writer.admit","key"),
    ])
    if "void PrepareLegacyRow(" in legacy:
        spans.extend([
            ("caller","FitStore.Legacy","Task StartMigration()","Migration.start",""),
            ("caller","FitStore.Legacy","void PauseMigration()","Migration.pause",""),
            ("caller","FitStore.Legacy","void PrepareLegacyRow(","V1.prepare","stem"),
            ("caller","FitStore.Legacy","void PublishLegacy(","V1.publishRetire",""),
            ("core","FitCacheDatabaseV2","int ImportBatch(","SQLite.importGroup",""),
        ])
    else:
        spans.extend([
            ("caller","FitStore.Legacy","void StartMigration()","Migration.start",""),
            ("caller","FitStore.Legacy","void MigrateLegacy()","V1.sweep",""),
        ])
    worker_opens="FitSqlite? TakeWorkerReader(" in (sources["core"]/"FitCacheDatabaseV2.cs").read_text()
    if worker_opens:
        spans.append(("core","FitCacheDatabaseV2","FitSqlite? TakeWorkerReader(","SQLite.rentWorkerReader",""))
    for repo,name,marker,stage,args in spans:
        file=name+".cs";ident=(repo,file)
        text=edits.get(ident) or (sources[repo]/file).read_text()
        if migration_only and stage=="Fit.slot" and marker not in text:
            # The older slot property computes the same ID in its cached value factory.
            pattern=r"public string Id=>([^;{}]+);"
            text,n=re.subn(pattern,lambda m:'public string Id { get { using var fitTraceSlot='+TRACE+
                           '.Measure("Fit.slot"); return '+m[1]+'; } }',text)
            if n!=1:raise ValueError("Cannot trace the older slot getter")
            edits[ident]=text
            continue
        if text.count(marker)!=1:
            raise ValueError(f"Expected exactly one {marker} in {file}")
        start=text.index(marker);brace=text.index("{",start)
        if "=>" in text[start:brace] or ";" in text[start:brace]:
            raise ValueError(f"Unsupported method shape for {marker}")
        args=","+args if args else ""
        edits[ident]=text[:brace+1]+f'\nusing var fitTraceSpan={TRACE}.Measure("{stage}"{args});\n'+text[brace+1:]
    for file,marker,replacement in (
        ("Playback.cs","pawn=>Clothing59.Fallback(pawn)?FigureMode.Card:FigureMode.Human,DrawOwnedFigure",
         'pawn=>{var card=Clothing59.Fallback(pawn);'+TRACE+'.Mark(card?"Mode.card":"Mode.human",pawn.thingIDNumber);'
         'return card?FigureMode.Card:FigureMode.Human;},DrawOwnedFigure'),
        ("Clothing59.cs","owner.Resolve(draft,!draft.WaitingForFit,hold,first,ReleaseOutfit);",
         'owner.Resolve(draft,!draft.WaitingForFit,hold,first,ReleaseOutfit);'+TRACE+
         '.Mark(hold?"Outfit.hold":draft.WaitingForFit?"Outfit.noPrior":"Outfit.complete",p.thingIDNumber);'),
        ("SheetFitWork59.cs","job.Running=RunSheet(input,disk,token);",
         TRACE+'.Mark("Sheet.queued",-1,input.Key); job.Running=RunSheet(input,disk,token);'),
    ):
        ident=("caller",file)
        if migration_only and file in ("Playback.cs","Clothing59.cs"):
            continue
        if edits[ident].count(marker)!=1:
            raise ValueError(f"Expected exactly one presentation marker in {file}")
        edits[ident]=edits[ident].replace(marker,replacement)
    for ident,expression,label in [
        (("core","FitDiskStorage.cs"),"taken=mutex.WaitOne(TimeSpan.FromMilliseconds(150));","V1.mutexWait"),
        (("core","FitCacheDatabaseV2.cs"),'db.Run("BEGIN IMMEDIATE");',"SQLite.writerAcquire"),
        (("core","FitCacheDatabaseV2.cs"),'db.Run("COMMIT");',"SQLite.commit"),
    ]:
        body=edits[ident]
        if expression not in body:raise ValueError("Missing I/O probe: "+expression)
        edits[ident]=body.replace(expression,'using('+TRACE+'.Measure("'+label+'")) '+expression)
    if worker_opens:
        ident=("core","FitCacheDatabaseV2.cs")
        wait="workerOpen.Wait(token);"
        if edits[ident].count(wait)!=1:raise ValueError("Missing reader bootstrap gate")
        edits[ident]=edits[ident].replace(wait,'using('+TRACE+'.Measure("SQLite.workerOpenWait")) '+wait)
    for name in (() if migration_only else DRAW_FILES):
        ident=("caller",name+".cs")
        text=edits.get(ident) or (sources["caller"]/ident[1]).read_text()
        # Each public API invocation already ends in a semicolon. A block retains
        # single-statement if branches and scopes the trace to just this host call.
        changed,n=re.subn(r'\bGraphics\.DrawMesh\([^;{}]+?\);',
            lambda m:'{ using var fitDrawSpan='+TRACE+'.Measure("Host.DrawMesh"); '+m[0]+' }',text)
        if n==0 or n!=text.count("Graphics.DrawMesh("):
            raise ValueError(f"Unrecognized DrawMesh call in {name}")
        edits[ident]=changed
    out=out.resolve()
    if out.exists():
        raise ValueError(f"Choose a new output path: {out}")
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as workspace:
        staged=Path(workspace)/"pair"
        for (repo,file),text in edits.items():
            directory=staged/("Stereoisomer/SharedCore/Source" if repo=="core" else "1-Isorimyl-7-3D-neoratkinane/Source")
            directory.mkdir(parents=True,exist_ok=True)
            (directory/file).write_text(text,encoding="utf8")
        shutil.copyfile(HERE/"FitTraceSource.cs",staged/"Stereoisomer/SharedCore/Source/FitTraceSource.cs")
        staged.rename(out)
    return len(edits)+1


def smoke(core,caller,overlay,dotnet):
    """Build an EventListener with the production cache overlay; run in two separate processes."""
    from run import build, roots, run
    with tempfile.TemporaryDirectory(prefix="apparel-trace-smoke-") as tmp:
        root=Path(tmp)
        pair=argparse.Namespace(core=root/"core", caller=root/"caller", dotnet=dotnet)
        for original,sub,patched,target in (
            (core,"SharedCore/Source","Stereoisomer",pair.core),
            (caller,"Source","1-Isorimyl-7-3D-neoratkinane",pair.caller)):
            shutil.copytree(original/sub,target/sub)
            shutil.copytree(overlay/patched/sub,target/sub,dirs_exist_ok=True)
        exe=build(pair,root,frames=True)
        src=exe.parents[3]
        p=src/"FramePerf.cs"
        text=p.read_text()
        first="string mode=args[0];"
        last="return 0;\n    }"
        if text.count(first)!=1 or text.count(last)!=1:
            raise ValueError("Could not attach test listener to the frame harness")
        p.write_text(text.replace(first,'using var listener = new TraceChecks(); '+first+
                     ' if(mode is "drain-legacy" or "drain-auto"){int result=Program.Main(args);'
                     ' listener.Save(Environment.GetEnvironmentVariable("FIT_TRACE_COUNT")!);return result;}')
                     .replace(last,'listener.Save(Environment.GetEnvironmentVariable("FIT_TRACE_COUNT")!); '+last))
        shutil.copyfile(HERE/"TraceChecks.cs",src/"TraceChecks.cs")
        compile=subprocess.run([dotnet,"build",src/"Runner.csproj","-c","Release","--no-restore","-v","quiet"],
                               capture_output=True,text=True)
        if compile.returncode:raise RuntimeError(compile.stdout+compile.stderr)
        where=roots(root,"store")
        result={}
        for phase in ("cold","reopen"):
            counts=root/(phase+".json")
            env=dict(os.environ,FIT_TRACE_COUNT=str(counts))
            proc=subprocess.run([str(v) for v in (dotnet,exe,"sheet-contact",*where,4,256,8,4)],
                                capture_output=True,text=True,env=env,timeout=90)
            if proc.returncode:raise RuntimeError(proc.stdout+proc.stderr)
            found=json.loads(counts.read_text())
            ran=json.loads(proc.stdout.strip().splitlines()[-1])
            expected={"Fit.request","Mesh.fingerprint","Fit.key","Fit.slot","Sheet.queued","Sheet.read","Sheet.storeRead",
                      "Sheet.envelope","Sheet.install","Sheet.pump","SQLite.probe"}
            geometry_writer=("WriteGeometryWithHistory" in (core/"SharedCore/Source/FitCacheDatabaseV2.cs").read_text()
                             and "WriteGeometryWithHistory" in (caller/"Source/FitStore.cs").read_text())
            codec_write,sql_write=("Codec.geometryPack","SQLite.writeGeometry") if geometry_writer else ("Codec.pack","SQLite.write")
            expected.update({"Sheet.solve",codec_write,"SQLite.publish",sql_write} if phase=="cold" else {"Codec.unpack","Sheet.decode"})
            if "FitSqlite? TakeWorkerReader(" in (core/"SharedCore/Source/FitCacheDatabaseV2.cs").read_text():
                expected.update({"SQLite.rentWorkerReader","SQLite.workerOpenWait","SQLite.openSchema","SQLite.returnReader"})
            if expected-set(found) or ran["diskHits"]!=(0 if phase=="cold" else 4):
                raise RuntimeError(f"Missing phases or incorrect hits: {expected-set(found)}, {ran['diskHits']}")
            result[phase]=dict(stages=found,diskHits=ran["diskHits"],geometry=ran["digest"])
        assert result["cold"]["geometry"]==result["reopen"]["geometry"]
        # Exercise V1 disk/digest, writer admission and durable retirement, not only ordinary V2 writes.
        seed=build(argparse.Namespace(core=core,caller=caller,dotnet=dotnet),root,baseline=True)
        legacy_where=roots(root,"legacy")
        run(pair,seed,"seed",legacy_where,rows=12,vertices=32,variants=2)
        counts=root/"migration-counts.json"
        proc=subprocess.run([str(v) for v in (dotnet,exe,"drain-legacy",*legacy_where,12,32,2)],
                            capture_output=True,text=True,env=dict(os.environ,FIT_TRACE_COUNT=str(counts)),timeout=90)
        if proc.returncode:raise RuntimeError(proc.stdout+proc.stderr)
        found=json.loads(counts.read_text())
        expected={"V1.mutexWait","V1.readVerify","Codec.pack","SQLite.writerAcquire","SQLite.commit"}
        if "void PrepareLegacyRow(" in (caller/"Source/FitStore.Legacy.cs").read_text():
            expected.update({"V1.prepare","V1.publishRetire","SQLite.importGroup"})
        else:
            expected.update({"V1.sweep","V1.target"})
        if expected-set(found) or list(legacy_where[1].rglob("*.fit")):
            raise RuntimeError(f"Missing import evidence: {expected-set(found)}")
        result["migration"]=dict(stages=found,legacyFilesRetired=12)
        if "ImportGeometryBatch" in (caller/"Source/FitStore.Legacy.cs").read_text():
            auto=roots(root,"automatic")
            run(pair,seed,"seed",auto,rows=12,vertices=32,variants=2)
            proc=subprocess.run([str(v) for v in (dotnet,exe,"drain-auto",*auto,12,32,2)],
                capture_output=True,text=True,env=dict(os.environ,FIT_TRACE_COUNT=str(counts)),timeout=90)
            if proc.returncode:raise RuntimeError(proc.stdout+proc.stderr)
            found=json.loads(counts.read_text())
            needed={"Migration.start","V1.readVerify","V1.prepare","V1.publishRetire","Codec.geometryPack",
                    "SQLite.importGeometryGroup","SQLite.writerAcquire","SQLite.commit"}
            if needed-set(found) or list(auto[1].rglob("*.fit")):
                raise RuntimeError(f"Missing startup geometry import events: {needed-set(found)}")
            result["automaticMigration"]=dict(stages=found,legacyFilesRetired=12)
        return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core",type=Path,required=True)
    parser.add_argument("--caller",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--migration-only",action="store_true",help="Comparable migration scopes for the three V2 pairs")
    parser.add_argument("--smoke",type=Path,help="Also verify cache-side events under a managed fixture and write JSON")
    parser.add_argument("--dotnet",default="dotnet")
    a=parser.parse_args()
    print(f"Wrote {apply(a.core,a.caller,a.out,a.migration_only)} instrumented source files in {a.out}")
    if a.smoke:
        a.smoke.write_text(json.dumps(smoke(a.core,a.caller,a.out,a.dotnet),indent=2)+"\n",encoding="utf8")
