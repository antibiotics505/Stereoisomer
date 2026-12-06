"""Replay public sheet/contact code and decompose each owner frame using CLR/OS counters."""
import argparse
import copy
import hashlib
import io
import json
import math
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
import tempfile

import envelope
import frames
import run

HERE = Path(__file__).resolve().parent
LAST_CORE = "0595f324c7db3fbe64c6df9b73d07ee444aca186"
LAST_CALLER = "94cd7cbb3beacb9f222418ff9a38eb7827100b41"


def snapshot(repo, sha, sub, dest):
    archive = subprocess.check_output(["git", "-C", repo, "archive", sha, sub])
    dest.mkdir()
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(dest, filter="data")


def replace(path, marker, repl):
    path.write_text(envelope.substitute(path.read_text(), marker, repl))


def scope(path, marker, label):
    body=path.read_text()
    if body.count(marker)!=1:
        raise ValueError("Method probe moved: "+marker)
    pos=body.index("{",body.index(marker))+1
    path.write_text(body[:pos]+'\nusing var diagProbe=global::FramePerf.Observe("'+label+'");\n'+body[pos:])


def around(path, statement, label):
    replace(path,statement,'using(global::FramePerf.Observe("'+label+'")){'+statement+'}')


def source(repo, ref, path):
    return (repo / path).read_text() if ref is None else run.git_text(repo,ref,path)


def production_part(src, caller, ref):
    # Test the actual managed mesh constructor including allocation, array clones,
    # attribute assignments, submesh restoration and RecalculateBounds call.
    playback=source(caller,ref,"Source/Playback.cs")
    ctor=playback[playback.index(" public Part(Part source,Vector3[] fitted,"):playback.index(" internal int[][] Topology")]
    fixture=src/"GameFixture.cs"
    code=fixture.read_text()
    begin=code.index("        public Part(Part source,Vector3[] p,Vector3[] n,string name)")
    end=code.index("int[][]? topology;",begin)
    code=code[:begin]+"public object? module; public Vector3[] points=[],currentNormals=[];\n"+ctor+code[end:]
    # C# shims only hold already published data. No native upload, RPC or GPU submission.
    code=code.replace("public int subMeshCount => 1;", """public int subMeshCount {get;set;}=1;
        public UnityEngine.Rendering.IndexFormat indexFormat;
        public Vector3[] vertices=[],normals=[];
        public void SetTriangles(int[] t,int sub){triangles=t;}
        public void RecalculateBounds(){if(vertices.Length==0)return;
            var a=vertices[0];var b=a;
            foreach(var v in vertices){a=new(MathF.Min(a.x,v.x),MathF.Min(a.y,v.y),MathF.Min(a.z,v.z));
                b=new(MathF.Max(b.x,v.x),MathF.Max(b.y,v.y),MathF.Max(b.z,v.z));}
            bounds=new(){size=b-a};}""")
    code=code.replace("int[][]? topology; public int[][] Topology => topology ??= new[]{mesh.triangles};",
                      "int[][] triangles; public int[][] Topology => triangles;")
    code=code.replace('bounds=new(){size=new(radius*2,1,radius*2)}};','bounds=new(){size=new(radius*2,1,radius*2)}}; triangles=new[]{mesh.triangles};')
    code+="\nnamespace UnityEngine.Rendering {public enum IndexFormat{UInt32}}\n"
    fixture.write_text(code)
    scope(fixture,"internal Part(Part source,Vector3[] fitted,","partManagedCtor")
    around(fixture,"mesh.RecalculateBounds();","boundsManagedShim")
    return hashlib.sha256(ctor.encode()).hexdigest()


def production_receipt(src, caller, ref):
    # The public catalog normally supplies these two loaded asset rows. Preserve the exact
    # signature, variant, fingerprint, visibility and slot logic, including owner costs.
    catalog=source(caller,ref,"Source/ReferenceCatalog59.cs")
    row=catalog[catalog.index("    sealed record FitRow("):catalog.index("    // Extents only")]
    receipt=catalog[catalog.index("        public FitReceipt Receipt("):catalog.index("        public FitSelection(")]
    visible=source(caller,ref,"Source/ApparelVisibility59.cs")
    visible_method=next(s for s in visible.splitlines() if "string[] VisibleIds(" in s)
    (src/"ApparelVisualRules59.cs").write_text(source(caller,ref,"Source/ApparelVisualRules59.cs"))
    (src/"FixtureReceipt.cs").write_text("""
using RatkinFacePlaybackTest.ClothingCache;
namespace RatkinFacePlaybackTest;
static class ApparelVisibility59 {
    static readonly Dictionary<string,ApparelVisualRules59.Rule> rules=new(StringComparer.Ordinal);
"""+visible_method+"""
}
static class HeadwearRuntime59 { internal static bool Has(string name)=>false; }
sealed class FixtureSelection {
    sealed class Asset {public object? BaseModel,Mount;public bool? CoveredTailRoot;}
    sealed class FitBasis {public string Id="";public bool? CoveredTailRoot;}
    static Part FitBaseModel(Asset asset,Part body)=>throw new NotSupportedException();
"""+row+"""
    readonly Part Body;
    readonly FitRow[] Rows,Ordered;
    public FixtureSelection(string target,Part body){
        Body=body;Rows=Ordered=new[]{new FitRow(0,"layer",new(),null,body,0),
                                   new FitRow(1,target,new(),null,null,1)};
    }
    internal FitReceipt For(OutfitKey outfit)=>Receipt(outfit,Rows[1]);
"""+receipt.replace("public FitReceipt Receipt(","private FitReceipt Receipt(")+"}\n")
    return hashlib.sha256((row+receipt+visible_method).encode()).hexdigest()


def instrument(src,args,ref):
    perf=src/"FramePerf.cs"
    shutil.copy2(HERE/"SlowFrameCounters.cs",src)
    replace(perf,'while(count<n){\n            double t=Now();','while(count<n){\n            BeginRuntimeCounters();double t=Now();')
    replace(perf,'while(quiet<2){\n            double t=Now();\n            using(Observe("ownerSheetPump"))',
            'while(quiet<2){\n            BeginRuntimeCounters();double t=Now();\n            using(Observe("ownerSheetPump"))')
    replace(perf,'var now=Now();\n#if MAINTENANCE','var now=Now();EndRuntimeCounters(frameStart,now);\n#if MAINTENANCE')
    replace(perf,'baseAlloc=GC.GetTotalAllocatedBytes(true);','_=RuntimeCounters.Read();\n        baseAlloc=GC.GetTotalAllocatedBytes(true);')
    replace(perf,'mode,rows=n,vertices=verts,periodMs=period,burst,digest,count,','runtime=RuntimeReport(),mode,rows=n,vertices=verts,periodMs=period,burst,digest,count,')
    replace(perf,'var pending=new Queue<int>();var inFlight=new HashSet<int>();','''var selections=Environment.GetEnvironmentVariable("FIT_RECEIPT")=="public"?
            Enumerable.Range(0,n).Select(i=>new FixtureSelection($"cloth{Def(i)}",body)).ToArray():null;
        var pending=new Queue<int>();var inFlight=new HashSet<int>();''')
    replace(perf,'receipt:()=>receipt);','receipt:()=>selections==null?receipt:selections[id].For(receipt.Slot.Outfit));')
    auto=src/"AutomaticClothingFit59.cs"
    scope(auto,"public static Result Fit(","fitMethod")
    cache=src/"ClothingFitCache59.cs"
    scope(cache,"public static string Key(","baseKey")
    scope(cache,"public static string Fingerprint(","partFingerprint")
    replace(auto,'var sheetReceipt=p.mode=="drape"?receipt?.Invoke():null;',
        'ClothingCache.FitReceipt sheetReceipt;using(global::FramePerf.Observe("receiptCapture"))sheetReceipt=p.mode=="drape"?receipt?.Invoke():null;')
    statement=next(x.strip() for x in auto.read_text().splitlines() if x.strip().startswith('if(p.mode=="drape")key='))
    around(auto,statement,"receiptKeyAndSlotId")
    store=src/"FitStore.cs"
    line=next(s.strip() for s in store.read_text().splitlines() if s.strip().startswith("public string Id=>"))
    replace(store,line,'public string Id {get{using var scope=global::FramePerf.Observe("slotId");return '+line[len("public string Id=>"):-1]+';}}')
    if "void WriteId(Utf8JsonWriter writer)" in store.read_text():
        shutil.copy2(HERE/"SlotIdChecks.cs",src)
        replace(perf,"runtime=RuntimeReport(),mode,","slotEncodingChecks=SlotIdChecks.Run(),runtime=RuntimeReport(),mode,")
    sheet=src/"SheetFitWork59.cs"
    if sheet.is_file():
        for marker,name in [('static Result FitSheet(', 'captureAndSchedule'),('static Result InstallSheet(', 'installSheet'),
                            ('static void FinishSheet(', 'finishSheet'),('static void OfferSheet(', 'offerPersistence'),
                            ('internal SheetSurface(Part part)', 'captureSurface')]:
            scope(sheet,marker,name)
        around(sheet,"job.Running=RunSheet(input,disk,token);","scheduleWorker")
        around(sheet,"foreach(var notify in job.Listeners)notify();","notifyRedraw")
    return production_part(src,args.caller,ref),production_receipt(src,args.caller,ref)


def keyed_read(src):
    """Add synchronous thread-local observations only to the optional executable."""
    shutil.copy2(HERE/"FirstReadPath.cs",src)
    def method(file,marker,label,key=None):
        path=src/file
        code=path.read_text()
        if code.count(marker)!=1:raise ValueError("Keyed probe moved: "+marker)
        start=code.index(marker)
        pos=code.index("{",start)+1
        if "=>" in code[start:pos]:raise ValueError("Keyed probe expects a block body: "+marker)
        expression=','+key if key else ''
        path.write_text(code[:pos]+'\nusing var readProbe=global::FramePerf.PathStage("'+label+'"'+expression+');\n'+code[pos:])
    sheet="SheetFitWork59.cs"
    db_source=(src/"FitCacheDatabaseV2.cs").read_text()
    worker_gate="FitSqlite? TakeWorkerReader(" in db_source
    for file,marker,label,key in (
        (sheet,'static Result FitSheet(', 'captureAndSchedule','key'),
        (sheet,' TryReadSheet(SheetInput input,','readWorker','input.Key'),
        (sheet,'static SheetAnswer ComputeSheet(', 'solveWorker','input.Key'),
        (sheet,'static SheetAnswer WithEnvelope(', 'withEnvelope','input.Key'),
        (sheet,'static Result InstallSheet(', 'install','input.Key'),
        (sheet,'static SheetData DecodeSheet(', 'decodeSheet','key'),
        ('FitStore.cs','internal byte[]? ReadSheet(string key,','readSheet',None),
        ('FitStore.cs','byte[]? Packed(', 'readPacked',None),
        ('FitStore.cs','static byte[] SheetWire(', 'sheetWire',None),
        ('FitPayloadCodecV2.cs','static byte[] Unpack(', 'codecUnpack',None),
        ('FitPayloadCodecV2.cs','static byte[] Decode(', 'codecDecodePacket',None),
        ('FitCacheDatabaseV2.cs','byte[]? ReadSnapshot(', 'sqliteSnapshot',None),
        ('FitCacheDatabaseV2.cs','FitSqlite? RentIdle(' if worker_gate else 'FitSqlite? TakeReader()', 'sqliteTakeHandle',None),
        ('FitCacheDatabaseV2.cs','byte[]? ProbeCurrent(' if worker_gate else 'public byte[]? ReadCurrent(', 'sqliteProbeCurrent',None),
        ('FitCacheDatabaseV2.cs','void ReturnReader(', 'sqliteReturnHandle',None),
        ('FitCacheDatabaseV2.cs','FitSqlite? Open(bool create)', 'sqliteOpenAndSchema',None),
        ('FitSqlite.cs','internal FitSqlite(string path,','sqliteConnection',None),
        ('FitSqlite.cs','internal byte[]? Blob(', 'sqliteBlobCopy',None),
        ('GarmentEnvelope59.cs','GarmentEnvelope59(Vector3[] v,int[] tri,bool? coveredTailRoot,','buildEnvelope',None),
        ('GameFixture.cs','internal Part(Part source,Vector3[] fitted,','managedPartConstructor',None)):
        if file=="GarmentEnvelope59.cs" and not (src/file).exists():
            continue # Historical maintenance fixture has a known synthetic support radius.
        if file=="GameFixture.cs" and marker not in (src/file).read_text():
            marker="public Part(Part source,Vector3[] p,Vector3[] n,string name)"
        method(file,marker,label,key)
    sq=src/'FitSqlite.cs'
    db=src/'FitCacheDatabaseV2.cs'
    if "FitSqlite? TakeWorkerReader(" in db.read_text():
        method(db.name,"FitSqlite? TakeWorkerReader(","sqliteWorkerRentHandle")
        replace(db,"workerOpen.Wait(token);",'using(global::FramePerf.PathStage("sqliteWorkerOpenGate"))workerOpen.Wait(token);')
    replace(sq,'api = Native.Instance.Value;','using(global::FramePerf.PathStage("sqliteNativeApiLoad"))api = Native.Instance.Value;')
    replace(sq,'int status = api.Open(path','int status;using(global::FramePerf.PathStage("sqlite3_open_v2"))status = api.Open(path')
    replace(sq,'owner.Check(owner.api.Prepare(owner.db,sql,-1,out statement,IntPtr.Zero));',
            'using(global::FramePerf.PathStage("sqlite3_prepare_v2"))owner.Check(owner.api.Prepare(owner.db,sql,-1,out statement,IntPtr.Zero));')
    replace(sq,'int status = owner.api.Step(statement);','int status;using(global::FramePerf.PathStage("sqlite3_step"))status = owner.api.Step(statement);')
    path=src/sheet
    replace(path,'var saved=file==null?null:DecodeSheet(file,input.Key,input.Source.Points.Length);',
            'var saved=file==null?null:DecodeSheet(file,input.Key,input.Source.Points.Length);'
            'if(saved==null)global::FramePerf.ReadIssue(input.Key,file==null?"store read returned null":"invalid decoded sheet");')
    replace(path,'catch(SharedFigureRuntime.Contracts.FitCacheBusyException e){',
            'catch(SharedFigureRuntime.Contracts.FitCacheBusyException e){global::FramePerf.ReadIssue(input.Key,e.ToString());')
    replace(path,'or FormatException){epoch=-1;}', 'or FormatException){global::FramePerf.ReadIssue(input.Key,e.ToString());epoch=-1;}')
    original='var poses=JsonSerializer.Deserialize<object[]>(r.ReadString());'
    if original in path.read_text():
        replace(path,original,'object[] poses;using(global::FramePerf.PathStage("posesJson"))poses=JsonSerializer.Deserialize<object[]>(r.ReadString());')
    else:
        original='var poseJson=r.ReadString();\n   var poses=poseJson=="null"?null:JsonSerializer.Deserialize<object[]>(poseJson);'
        replace(path,original,'object[] poses;using(global::FramePerf.PathStage("posesJson")){'+original.replace('var poses=','poses=')+'}')
    replace(path,'var job=sheetActive[index];','var job=sheetActive[index]; using var finish=global::FramePerf.PathStage("finishOnOwner",job.Input.Key);')
    replace(path,'foreach(var notify in job.Listeners)notify();','using(global::FramePerf.PathStage("notifyRedraw",job.Input.Key))foreach(var notify in job.Listeners)notify();')
    perf=src/'FramePerf.cs'
    replace(perf,'firstFrame=frame;firstMs=Now()-start;', 'firstFrame=frame;firstMs=Now()-start;Volatile.Write(ref pathDone,1);')
    field="runtime=RuntimeReport(),mode," if "runtime=RuntimeReport(),mode," in perf.read_text() else "focus=FocusReport(),maintenance=maintenanceResult,"
    replace(perf,field,"firstReadPath=DescribeFirstPath(),"+field)


def version(args,tmp,name):
    tmp.mkdir()
    a=copy.copy(args); a.source_hashes={}
    if name=="previous":
        a.core=tmp/"core";a.caller=tmp/"caller"
        snapshot(args.core,LAST_CORE,"SharedCore/Source",a.core)
        snapshot(args.caller,LAST_CALLER,"Source",a.caller)
    baseline=name=="uat"
    exe,envelope_sha,_=envelope.executable(a,tmp,"uat" if baseline else "candidate")
    src=tmp/("src-baseline" if baseline else "src-candidate")
    part_sha,receipt_sha=instrument(src,a,run.BASE_CALLER if baseline else None)
    if getattr(args,"pose_checks_only",False):
        shutil.copy2(HERE/"PoseWireChecks.cs",src)
        replace(src/"FramePerf.cs","string control=Path.GetDirectoryName(install)!;",
                'if(mode.StartsWith("pose-",StringComparison.Ordinal)){int checks=AutomaticClothingFit59.CheckPoseWires(store,mode=="pose-seed");'
                'Console.WriteLine(JsonSerializer.Serialize(new{wireChecks=checks}));return 0;}\n        string control=Path.GetDirectoryName(install)!;')
    if getattr(args,"first_read_path",False):
        if baseline:raise ValueError("The detached sheet reader exists only in previous and candidate")
        keyed_read(src)
    rc=subprocess.run([args.dotnet,"build",src/"Runner.csproj","-c","Release","-v","quiet","--no-restore",
                       "-p:UseSharedCompilation=false"],text=True,capture_output=True)
    if rc.returncode:
        raise RuntimeError("\n".join(s for s in (rc.stdout+rc.stderr).splitlines() if "error " in s)[:3000])
    return exe,{"inputSourceHashes":next(iter(a.source_hashes.values())),"envelopeSha256":envelope_sha,
                "partConstructorsSha256":part_sha,"receiptMethodsSha256":receipt_sha,
                "visualRulesSha256":hashlib.sha256((src/"ApparelVisualRules59.cs").read_bytes()).hexdigest(),
                "exeSha256":hashlib.sha256(exe.read_bytes()).hexdigest()}


def frame_details(row):
    frames=row["runtime"]["frames"][:row["activeFrames"]]
    names=row["runtime"]["columns"]
    spans=row["runtime"]["spans"]
    ordered=sorted(range(len(frames)),key=lambda i:frames[i][1]-frames[i][0])
    def inspect(index):
        a,b=frames[index][:2]
        summed={}
        for name,owner,start,length in spans:
            if not owner:continue
            overlap=max(0,min(b,start+length)-max(a,start))
            if overlap:summed[name]=summed.get(name,0)+overlap
        outer=sum(summed.get(k,0) for k in ("ownerSheetFit","ownerSheetPump","ownerSheetRedraw"))
        metrics=dict(zip(names,frames[index]))
        return {"frame":index,"wallMs":b-a,"outsideFitPumpRedrawMs":max(0,b-a-outer),
                "mainWallMinusThreadCpuMs":None if metrics["ownerCpuMs"]<0 else b-a-metrics["ownerCpuMs"],
                "runtimeCounters":metrics,"inclusiveOwnerSpansMs":summed}
    row["slowFrames"]={f"p{p}":inspect(ordered[math.ceil(len(frames)*p/100)-1]) for p in (95,99,100)}
    row["slowFrames"]["first"]=inspect(0)
    def summary(values):
        v=sorted(values)
        return {"n":len(v),**({f"p{p}":v[math.ceil(len(v)*p/100)-1] for p in (50,95,99,100)} if v else {})}
    row["afterFirstFrameMs"]=summary(b-a for a,b,*_ in frames[1:])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--core",type=Path,default=HERE.parents[1]);p.add_argument("--caller",type=Path,required=True)
    p.add_argument("--dotnet",default="dotnet");p.add_argument("--output",type=Path,required=True)
    p.add_argument("--variants",nargs="+",choices=["uat","previous","candidate"],default=["uat","previous","candidate"])
    p.add_argument("--repeats",type=int,default=3);p.add_argument("--rows",type=int,default=96)
    p.add_argument("--vertices",type=int,default=256);p.add_argument("--burst",type=int,default=4)
    p.add_argument("--period-ms",type=int,default=8)
    p.add_argument("--receipt",choices=["public","prebuilt"],default="public",
                   help="Public receipt generation for a synthetic two-layer outfit, or earlier precomputed callbacks.")
    p.add_argument("--first-read-path",action="store_true",help="Time per-key first-result read stages on a separate previous/candidate run.")
    p.add_argument("--pose-checks-only",action="store_true",help="Seed UAT, previous and candidate V15 stores, then check all five pose wires in an independent candidate process.")
    a=p.parse_args();os.environ["FIT_FRAME_TRACE"]="1"
    if a.pose_checks_only and (set(a.variants)!={"uat","previous","candidate"} or a.first_read_path):
        p.error("--pose-checks-only requires all three normal variants")
    if a.first_read_path and "uat" in a.variants:p.error("--first-read-path uses --variants previous candidate")
    os.environ["FIT_RECEIPT"]=a.receipt
    result={"platform":platform.platform(),"sdk":run.command([a.dotnet,"--version"],stdout=subprocess.PIPE).stdout.strip(),
            "params":{"rows":a.rows,"vertices":a.vertices,"arrivalBurst":a.burst,"periodMs":a.period_ms,"repeats":a.repeats,"receipt":a.receipt,"firstReadPath":a.first_read_path},
            "revisions":{"uat":[run.BASE_CORE,run.BASE_CALLER],"previous":[LAST_CORE,LAST_CALLER],
                         "candidateCheckoutHeads":[subprocess.check_output(["git","-C",p,"rev-parse","HEAD"],text=True).strip()
                                                   for p in (a.core,a.caller)]},
            "geometryDigest":None,"results":{}}
    with tempfile.TemporaryDirectory(prefix="fit-owner-frame-") as t:
        root=Path(t); built={}
        for name in a.variants:
            built[name],meta=version(a,root/name,name)
            result["results"][name]={**meta,"trials":[]}
        if a.pose_checks_only:
            cases={}
            for name in a.variants:
                where=run.roots(root,"pose-"+name)
                witness=frames.process(a,built[name],"pose-seed",where)
                opened=frames.process(a,built["candidate"],"pose-read",where)
                if witness.get("wireChecks")!=5 or opened.get("wireChecks")!=5:
                    raise RuntimeError("Incomplete wire compatibility check: "+name)
                cases[name]={"seedVerified":witness,"candidateReopen":opened}
            result["poseWireResults"]=cases
            a.output.write_text(json.dumps(result,indent=2)+"\n")
            return
        for trial in range(a.repeats):
            offset=trial%len(a.variants)
            for name in a.variants[offset:]+a.variants[:offset]:
                where=run.roots(root,f"case-{trial}-{name}"); reports={}
                for phase in ("emptyStore","freshProcessReopen",*(() if name=="uat" else ("separateSaveDataRoot",))):
                    active_where=where
                    if phase=="separateSaveDataRoot":
                        fresh=where[1].with_name("other-user-data");fresh.mkdir()
                        active_where=(where[0],fresh)
                    before=None
                    if a.first_read_path and phase!="emptyStore":
                        # Save the closed store. A rejected reopen keeps both file states and the same binary.
                        before=active_where[0].parent/("before-"+phase)
                        shutil.copytree(active_where[0],before)
                    row=frames.process(a,built[name],"sheet-contact",active_where)
                    hits=0 if phase=="emptyStore" else a.rows
                    if not (row["count"]==a.rows and row["changedVertices"]>0 and row["diskHits"]==hits and
                            row["committedThisPhase"]==a.rows-hits and row["untrackedSheetWrites"]==0 and
                            row["actualEnvelopeBuilds"]>=a.rows):
                        evidence=a.output.with_name(a.output.stem+f"-{name}-{trial}-{phase}-rejected.json")
                        evidence.write_text(json.dumps(row,separators=(",",":"))+"\n")
                        if a.first_read_path:
                            incident=evidence.with_suffix("")
                            shutil.copytree(active_where[0].parent,incident/"case",dirs_exist_ok=True)
                            shutil.copytree(built[name].parent,incident/"runner",dirs_exist_ok=True)
                            # Use the same installation, binary and fresh independent process to distinguish
                            # records unavailable once from genuinely absent rows. Preserve both observations.
                            check=frames.process(a,built[name],"sheet-contact",active_where)
                            (incident/"independent-reopen.json").write_text(json.dumps(check,separators=(",",":"))+"\n")
                        observed={k:row[k] for k in ("count","diskHits","solved","committedThisPhase","changedVertices",
                                                    "actualEnvelopeBuilds","untrackedSheetWrites","digest")}
                        raise RuntimeError(f"Output claim failed: {name}/{phase}: {observed}; saved {evidence}")
                    if result["geometryDigest"] not in (None,row["digest"]):
                        raise RuntimeError(f"Bitwise result diverged: {name}/{phase}")
                    frame_details(row)
                    if a.first_read_path:
                        chosen=row["firstReadPath"]
                        required={"readWorker","captureAndSchedule","install","managedPartConstructor","notifyRedraw"}
                        if hits:required.update(("codecUnpack","sqliteSnapshot","readPacked","decodeSheet","buildEnvelope"))
                        if not required.issubset(s["Name"] for s in chosen["spans"]):
                            raise RuntimeError("Incomplete correlated first-result trace")
                        row.pop("raw");row["runtime"].pop("spans");row["runtime"].pop("frames")
                    result["geometryDigest"]=row["digest"];reports[phase]=row
                result["results"][name]["trials"].append(reports)
    a.output.write_text(json.dumps(result,separators=(",",":"))+"\n")


if __name__=="__main__":
    main()
