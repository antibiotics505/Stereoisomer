// Actual ClothingWarmMenu59/Tick, FitWork and database; test-only adapters for the engine,
// catalog/kernel inputs, Harmony callback registration and owner clock. No rendered pixels.
using System.Collections.Concurrent;
using System.Collections.Immutable;
using System.Diagnostics;
using System.Numerics;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using RatkinFacePlaybackTest;
using RatkinFacePlaybackTest.ClothingCache;
using SharedFigureRuntime.Contracts;
using Verse;

namespace UnityEngine {
    public static class Time {
        public static int frameCount;
        static readonly Stopwatch Clock = Stopwatch.StartNew();
        public static float Advance;
        public static float realtimeSinceStartup => (float)Clock.Elapsed.TotalSeconds+Advance;
    }
}
namespace Verse {
    public sealed class StaticConstructorOnStartupAttribute : Attribute { }
    public class Def { public string defName = ""; }
    public sealed class BodyDef : Def { }
    public sealed class ThingDef : Def { public bool IsApparel = true; public string shape = ""; }
    public static class DefDatabase<T> where T : Def {
        public static readonly List<T> AllDefsListForReading = new();
        public static T? GetNamedSilentFail(string name) => AllDefsListForReading.FirstOrDefault(d => d.defName == name);
    }
    public enum ProgramState { Entry, Playing }
    public static class Current { public static ProgramState ProgramState; public static Game? Game; }
    public static class Root_Entry { public static void Update() => HarmonyLib.Harmony.Tick(); }
    public sealed class Game { public void UpdatePlay() => HarmonyLib.Harmony.Tick(); }
    public static class GameDataSaveLoader { public static void LoadFixture() { } }
    public static class LongEventHandler {
        public static bool AnyEventNowOrWaiting;
        public static void QueueLongEvent(Action op,string target,string title,bool async,Action<Exception>? error,bool a,bool b) {
            IDisposable? state = null;
            try {
                HarmonyLib.Harmony.Enter(op,target,title,ref state);
                AnyEventNowOrWaiting = true;
                HarmonyLib.Harmony.Queued(state,true);
            } finally { HarmonyLib.Harmony.Exit(ref state); }
        }
    }
    public static class Translation {
        public static string Translate(this string key,params object[] args) =>
            args.Length == 0 ? key : key + "(" + string.Join(",",args) + ")";
    }
    public sealed class Listing_Standard {
        public void Gap() { }
        public void Label(string value) { }
        public bool ButtonText(string value) => false;
    }
}
namespace RimWorld {
    public static class ApparelUtility {
        public static bool CanWearTogether(ThingDef a,ThingDef b,BodyDef body) => true;
    }
}
namespace HarmonyLib {
    public static class AccessTools {
        public static MethodInfo DeclaredMethod(Type type,string name,Type[] types) => type.GetMethod(name,types)!;
        public static MethodInfo Method(Type type,string name) => type.GetMethod(name)!;
    }
    public sealed class HarmonyMethod(Type type,string name) {
        internal readonly MethodInfo Method = type.GetMethod(name,BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Static)!;
    }
    public sealed class Harmony(string name) {
        public delegate void Prefix(Action op,string target,string title,ref IDisposable? state);
        public delegate void Finalizer(ref IDisposable? state);
        public static Action Tick = null!;
        public static Prefix Enter = null!;
        public static Finalizer Exit = null!;
        public static Action<IDisposable?,bool> Queued = null!;
        public void Patch(MethodInfo target,HarmonyMethod? prefix=null,HarmonyMethod? postfix=null,HarmonyMethod? finalizer=null) {
            if (target.DeclaringType == typeof(LongEventHandler)) {
                Enter = prefix!.Method.CreateDelegate<Prefix>();
                Queued = postfix!.Method.CreateDelegate<Action<IDisposable?,bool>>();
                Exit = finalizer!.Method.CreateDelegate<Finalizer>();
            } else Tick = postfix!.Method.CreateDelegate<Action>();
        }
    }
}
namespace RatkinFacePlaybackTest {
    static class ClothingFitCache59 { public static FitStore Store = null!; }
    static class AutomaticClothingFit59 {
        public static void ClearFittedParts() { }
        public static void CancelSheets() { }
        public static void PumpSheets() { }
    }
}

internal static class MenuChecks {
    const int LayerCount = 3;
    static readonly ConcurrentDictionary<string,long> Requested = new(), Committed = new();
    static readonly List<double> Ready = new(), Owner = new(), FinishedOutfits = new();
    static readonly ManualResetEventSlim SolveRelease = new();
    static long firstSolve;
    static int solveCount, diskLayers,signatureChecks;
    static readonly List<string> States = new();
    static string mode = "";
    static Geometry model = null!;

    internal static void Published(string key) => Committed.TryAdd(key,Stopwatch.GetTimestamp());
    static double Ms(long from,long to) => (to-from)*1000.0/Stopwatch.Frequency;
    static void Require(bool ok,string why) { if (!ok) throw new Exception(why); }
    static string Hash(string name) => Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(name)));
    sealed class Kernel : IFitKernel {
        public string CacheContract => "menu-kernel-v1";
        public FitOutput Solve(FitInput input,CancellationToken token) {
            Interlocked.Increment(ref solveCount);
            Interlocked.CompareExchange(ref firstSolve,Stopwatch.GetTimestamp(),0);
            if (mode == "load") SolveRelease.Wait(token);
            int layer = input.Lower.Length;
            if (mode == "partial" && layer == 1 && input.Outfit.Shape == "shape0") return new(false,[],[]);
            float delta = .25f + (layer == 0 ? 0 : input.Lower[^1].Positions[0].X);
            var pts = input.Source.Positions.Select(p => new Vector3(p.X+delta,p.Y,p.Z)).ToImmutableArray();
            return new(true,pts,input.Source.Normals);
        }
    }
    sealed class Catalog : IClothingWarmCatalog59 {
        readonly BodyDef body = new();
        public bool Ready => true;
        public string? Signature(FitSlot slot) {
            signatureChecks++;
            return Hash(slot.Target);
        }
        public IEnumerable<Garment> DescribeLoaded(ThingDef def) {
            yield return new(def.defName,def.shape,1,1,new(Vector3.Zero,Vector3.One),30);
        }
        public BodyDef BodyFor(string shape) => body;
        public IClothingWarmPlan59 Plan(OutfitKey key) => new Plan(key);
    }
    sealed class Plan(OutfitKey outfit) : IClothingWarmPlan59 {
        readonly List<Geometry> lower = new();
        string? pending;
        public FitInput? Next(WorkResult? previous) {
            if (pending != null) {
                var result = previous?.Output ?? throw new Exception("Plan advanced without completed lower layer");
                long now = Stopwatch.GetTimestamp();
                MenuChecks.Ready.Add(Ms(Requested[pending],now));
                States.Add(outfit.Shape+"/"+lower.Count+"/"+previous!.Value.State);
                if (previous!.Value.State == WorkState.Disk) diskLayers++;
                float x = .25f*(lower.Count+1);
                for (int i=0;i<model.Positions.Length;i++) {
                    var p = model.Positions[i];
                    Require(result.Positions[i] == new Vector3(p.X+x,p.Y,p.Z) && result.Normals[i] == model.Normals[i],
                        "Different fitted geometry supplied to dependent layer");
                }
                lower.Add(new(result.Positions,result.Normals,model.Indices,"lower-"+pending));
            }
            if (lower.Count == LayerCount) { FinishedOutfits.Add(Ms(start,Stopwatch.GetTimestamp())); return null; }
            var target = "layer" + lower.Count;
            var input = new FitInput("menu-kernel-v1","fixture","policy",outfit,model,model,lower.ToImmutableArray()) {
                Receipt = new(new(outfit,target,"standing",lower.Count),Hash(target))
            };
            pending = input.Key;
            Requested.TryAdd(pending,Stopwatch.GetTimestamp());
            return input;
        }
    }
    static long start;
    static object Stats(IEnumerable<double> values) {
        var a=values.Order().ToArray();
        double? Quantile(double q) => a.Length == 0 ? null : a[Math.Max(0,(int)Math.Ceiling(q*a.Length)-1)];
        return new { n=a.Length,p50=Quantile(.5),p95=Quantile(.95),p99=Quantile(.99),max=Quantile(1) };
    }
    static string Tick() {
        long t=Stopwatch.GetTimestamp();
        UnityEngine.Time.frameCount++;
        if(Current.ProgramState==ProgramState.Entry) Root_Entry.Update(); else Current.Game!.UpdatePlay();
        var status=ClothingWarmMenu59.BookStatus();
        Owner.Add(Ms(t,Stopwatch.GetTimestamp()));
        return status;
    }
#if !BASELINE && !PREVIOUS
    static FitSlot ProbeSlot(int index)=>new(OutfitKey.Of("menu",["probe"+index]),"piece"+index,"standing",0);
    static void PutReceipt(FitStore store,FitSlot slot,bool stale,int change=0){
        var receipt=new FitReceipt(slot,Hash(stale?"outdated":slot.Target));
        var data=new FitOutput(true,model.Positions,model.Normals);
        Require(store.Write(Hash(slot.Id+change),data,model.Positions.Length,store.Epoch,default,receipt),"fixture receipt not saved");
    }
    static string WaitMenu(Func<string,bool> condition){
        var wait=Stopwatch.StartNew();string status="";
        while(wait.Elapsed.TotalSeconds<8){
            status=Tick();
            if(condition(status))return status;
            Thread.Sleep(1);
        }
        throw new Exception("Menu state timed out: "+status+" checks="+signatureChecks);
    }
    static object MigrationLifecycle(FitStore store,string saves){
        const string warning="Ratkin3D_FitCacheChanged";
        string legacy=Path.Combine(saves,"ClothingFitCache59");
        int old=Directory.GetFiles(legacy,"*.fit").Length;
        Require(old>0,"UAT cache missing");
        var slot=ProbeSlot(1);PutReceipt(store,slot,true);
        var release=new ManualResetEventSlim();using var acquired=new ManualResetEventSlim();
        var previous=Task.Factory.StartNew(()=>{
            using var gate=new Mutex(false,FitCacheStorageV1.MutexName(legacy,"RatkinFit59_"));
            gate.WaitOne();acquired.Set();
            try{release.Wait();}finally{gate.ReleaseMutex();}
        },CancellationToken.None,TaskCreationOptions.LongRunning,TaskScheduler.Default);
        acquired.Wait();
        try{
            ClothingWarmMenu59.Bind(new Catalog(),new Kernel());
            WaitMenu(status=>status.Contains(warning));
            Require(!store.MigrationComplete,"mutex did not fence migration");
            int checkedBefore=signatureChecks;
            PutReceipt(store,slot,false,1);
            WaitMenu(_=>signatureChecks>checkedBefore);
            for(int k=0;k<8;k++)Require(Tick().Contains(warning),"unfinished legacy walk withdrew a proven warning");
            long t=Stopwatch.GetTimestamp();
            LongEventHandler.QueueLongEvent(GameDataSaveLoader.LoadFixture,"Play","LoadingLongEvent",false,null,false,false);
            double loadMs=Ms(t,Stopwatch.GetTimestamp());
            Require(!ClothingWarmMenu59.AtMenu,"load was not accepted");
            Current.ProgramState=ProgramState.Playing;Current.Game=new Game();
            Tick();release.Set();previous.GetAwaiter().GetResult();
            // The game's clock advances through its startup settle interval. No settings reads in play.
            UnityEngine.Time.Advance+=10;
            WaitMenu(_=>store.MigrationComplete);
            Require(!Directory.Exists(legacy),"legacy directory survived gameplay migration");
            Current.ProgramState=ProgramState.Entry;Current.Game=null;LongEventHandler.AnyEventNowOrWaiting=false;
            WaitMenu(status=>!status.Contains(warning));
            Require(store.ReadReceipts().Count==old+1,"imported receipts missing");
            return new {old,receiptChecks=signatureChecks,loadMs,ownerMs=Stats(Owner),partialWarningPreserved=true,
                retiredDuringPlay=true,warningClearedAfterCompleteSweep=true};
        }finally{release.Set();previous.GetAwaiter().GetResult();release.Dispose();}
    }
    static readonly ManualResetEventSlim ClearEntered=new(),ReleaseClear=new();
    internal static void EnterClear(){
        if(mode!="clear-live")return;
        ClearEntered.Set();ReleaseClear.Wait();
    }
    static object ClearAcrossLoad(FitStore store){
        ClothingWarmMenu59.Bind(new Catalog(),new Kernel());
        ClothingWarmMenu59.RequestClear();
        Require(ClearEntered.Wait(3000),"clear worker did not start");
        try{
            LongEventHandler.QueueLongEvent(GameDataSaveLoader.LoadFixture,"Play","LoadingLongEvent",false,null,false,false);
            Current.ProgramState=ProgramState.Playing;Current.Game=new Game();Tick();
            var outfit=OutfitKey.Of("live",["live"]);
            var input=new FitInput("menu-kernel-v1","fixture","policy",outfit,model,model,[]);
            WorkResult? ready=null;
            long start=Stopwatch.GetTimestamp();
            var admission=ClothingWarmMenu59.EnqueueRuntime(input,r=>ready=r);
            Require(admission==WorkState.Queued,"new game's request rejected by retiring title clear");
            WaitMenu(_=>ready?.Output?.Passed==true);
            Require(!ReleaseClear.IsSet&&ready!.Value.Output!.Positions.Length==model.Positions.Length,
                "new-game callback did not run ahead of old clear");
            double readyMs=Ms(start,Stopwatch.GetTimestamp());
            ReleaseClear.Set();
            var field=typeof(ClothingWarmMenu59).GetField("clearing",BindingFlags.NonPublic|BindingFlags.Static)!;
            WaitMenu(_=>field.GetValue(null)==null&&store.Writer.WhenIdle().IsCompleted);
            Require(store.Epoch==0&&store.Read(input.Key,model.Positions.Length,0)?.Passed==true,
                "retired clear erased the new game's durable result");
            return new {state=ready.Value.State.ToString(),readyAheadOfClear=true,
                requestToReadyMs=readyMs,oldClearFenced=true,ownerMs=Stats(Owner)};
        }finally{ReleaseClear.Set();}
    }
    static object ReceiptChurn(FitStore store){
        var slots=Enumerable.Range(0,140).Select(ProbeSlot).OrderBy(s=>s.Id,StringComparer.Ordinal).ToArray();
        for(int i=0;i<slots.Length;i++)PutReceipt(store,slots[i],i==slots.Length-1);
        ClothingWarmMenu59.Bind(new Catalog(),new Kernel());
        int changes=0,at=0;
        WaitMenu(status=>{
            if(signatureChecks>=at+32&&changes<12){
                at=signatureChecks;PutReceipt(store,slots[0],false,++changes);
            }
            return status.Contains("Ratkin3D_FitCacheChanged");
        });
        Require(signatureChecks>=slots.Length&&signatureChecks<=slots.Length+2&&changes>=4,"receipt walk restarted before reaching its last page");
        return new {rows=slots.Length,updatesDuringWalk=changes,examined=signatureChecks,ownerMs=Stats(Owner)};
    }
#endif
    static void Main(string[] argv) {
        mode = argv[0];
        int outfits=int.Parse(argv[3]), vertices=int.Parse(argv[4]), holdMs=int.Parse(argv[6]);
        double period=double.Parse(argv[5],System.Globalization.CultureInfo.InvariantCulture);
#if BASELINE
        var store = new FitStore(argv[2]);
#else
        var store = new FitStore(argv[1],argv[2]);
#endif
        ClothingFitCache59.Store=store;
        var points=Enumerable.Range(0,vertices).Select(i=>new Vector3(i/16f,i%3,i%5)).ToArray();
        model=new(points,points.Select(_=>Vector3.UnitZ),Enumerable.Range(0,vertices-vertices%3),"menu-base-v1");
#if !BASELINE && !PREVIOUS
        if(mode is "migration-lifecycle" or "receipt-churn" or "clear-live"){
            var result=mode switch{"clear-live"=>ClearAcrossLoad(store),"receipt-churn"=>ReceiptChurn(store),_=>MigrationLifecycle(store,argv[2])};
            Console.WriteLine(JsonSerializer.Serialize(result));return;
        }
#endif
        bool historyCase=mode.EndsWith("history",StringComparison.Ordinal);
        var hintA=OutfitKey.Of("hint",new[]{"priorA"});
        var hintB=OutfitKey.Of("hint",new[]{"priorB"});
        for(int i=0;i<outfits;i++) foreach(var suffix in new[]{"a","b"})
            DefDatabase<ThingDef>.AllDefsListForReading.Add(new(){shape=(historyCase?"another":"shape")+i,defName="d"+i+suffix});
        ClothingWarmMenu59.Bind(new Catalog(),new Kernel());
        ClothingWarmMenu59.RecordWorn(historyCase?hintB:hintA);
        bool held = mode is "publication" or "cancel" or "clear";
        using var acquired=new ManualResetEventSlim();
        using var release=new ManualResetEventSlim();
        var holder = held ? Task.Factory.StartNew(()=>{
            using var permit=FitCacheStorageV1.EnterLoadTransition();
            acquired.Set(); release.Wait();
        },CancellationToken.None,TaskCreationOptions.LongRunning,TaskScheduler.Default) : Task.CompletedTask;
        if(held) Require(acquired.Wait(5000),"Gate holder did not start");
        bool control=false;
        int readyBefore=0, durableBefore=0;
        string status="";
        double? actionMs=null,finish=null;
        long priorFrame=0;
        var frameIntervals=new List<double>();
        try {
            start=Stopwatch.GetTimestamp();
            ClothingWarmMenu59.ToggleWarm();
            Require(ClothingWarmMenu59.IsWarming,"Warm failed to start");
            while(Ms(start,Stopwatch.GetTimestamp())<12000) {
                long frame=Stopwatch.GetTimestamp();
                if(priorFrame!=0)frameIntervals.Add(Ms(priorFrame,frame));
                priorFrame=frame;
                status=Tick();
                long solved=Volatile.Read(ref firstSolve);
                if(!control && solved!=0 && (mode=="load" || held && Ms(solved,Stopwatch.GetTimestamp())>=holdMs)) {
                    readyBefore=Ready.Count; durableBefore=Committed.Count;
                    long action=Stopwatch.GetTimestamp();
                    if(mode=="cancel") ClothingWarmMenu59.ToggleWarm();
                    else if(mode=="clear") ClothingWarmMenu59.RequestClear();
                    else if(mode=="load") {
                        LongEventHandler.QueueLongEvent(GameDataSaveLoader.LoadFixture,"Play","LoadingLongEvent",false,null,false,false);
                        Current.ProgramState=ProgramState.Playing; Current.Game=new Game(); SolveRelease.Set();
                    }
                    actionMs=Ms(action,Stopwatch.GetTimestamp());
                    release.Set();control=true;
                    status=ClothingWarmMenu59.BookStatus();
                }
                if(!ClothingWarmMenu59.IsWarming && (mode!="clear" || status.StartsWith("Ratkin3D_FitCacheCleared"))) {
                    finish=Ms(start,Stopwatch.GetTimestamp());break;
                }
                double wait=period-Ms(frame,Stopwatch.GetTimestamp());
                if(wait>0)Thread.Sleep((int)Math.Ceiling(wait));
            }
        } finally { release.Set(); SolveRelease.Set(); holder.GetAwaiter().GetResult(); }
        var ownerStats=Stats(Owner);
        int exactHistories=0,globalFallbackHistories=0;
        Require(finish.HasValue && !ClothingWarmMenu59.IsWarming,"Menu fixture timed out: "+status);
        if(mode is "cancel" or "clear" or "load") {
            var work=(FitWork)typeof(ClothingWarmMenu59).GetField("work",BindingFlags.NonPublic|BindingFlags.Static)!.GetValue(null)!;
            var running=typeof(FitWork).GetField("running",BindingFlags.NonPublic|BindingFlags.Instance)!;
            for(int i=0;i<250;i++){ Tick(); if(running.GetValue(work)==null)break;Thread.Sleep(2); }
            Require(running.GetValue(work)==null,"Worker did not drain");
#if !BASELINE && !PREVIOUS
            Require(store.Writer.WhenIdle().Wait(3000),"Cancellation left writes retained");
#endif
            Require(control && store.ReadReceipts().Count==0 && Committed.Count==0,"Cancelled work published");
            if(mode=="cancel") Require(status.StartsWith("Ratkin3D_FitCacheCancelled"),"Menu did not display cancellation");
            if(mode=="load") Require(status=="" && !ClothingWarmMenu59.AtMenu,"Queued load left an active menu");
            if(mode=="clear") Require(store.Epoch>0 && status.StartsWith("Ratkin3D_FitCacheCleared"),"Clear did not finish");
        } else {
            int usable=(mode=="partial" ? outfits*LayerCount-2 : outfits*LayerCount);
            int ok=(mode=="partial"?outfits-1:outfits);
            Require(status=="Ratkin3D_FitCacheFinished("+ok+","+outfits+")",
                $"Incorrect menu outcome: {status}, writes={Committed.Count}, rows={store.ReadReceipts().Count}, usable={Ready.Count}, " +
                string.Join(",",States));
            var receipts=store.ReadReceipts();
            Require(Ready.Count==usable && receipts.Count==usable+(historyCase?outfits*LayerCount:0),"Missing fits");
            foreach(var row in receipts) {
                bool old=row.Slot.Outfit.Shape.StartsWith("shape",StringComparison.Ordinal);
                bool fallback=historyCase && mode=="schema-history" && old;
#if PREVIOUS
                fallback=historyCase;
#endif
                var expected=fallback?new[]{hintB,hintA}:new[]{old?hintA:hintB};
                Require(row.Recent.SequenceEqual(expected),"Record snapshot mismatch: "+mode+"/"+row.Slot.Id);
                if(fallback)globalFallbackHistories++;else exactHistories++;
            }
            if(mode=="warm") Require(solveCount==0 && diskLayers==usable,"Reopen did not reuse all layer records");
            else Require(Committed.Count==usable,"UI success preceded durable writes");
            if(mode=="publication"){
                Require(control && durableBefore==0,"Hold did not precede publication");
#if !BASELINE && !PREVIOUS
                Require(readyBefore>=2,"Next layer waited for persistence");
#endif
            }
        }
        var durable=Committed.Select(row=>Ms(Requested[row.Key],row.Value));
        Console.WriteLine(JsonSerializer.Serialize(new { mode, ui=status,uiFinishMs=finish,
            ownerTickAndStatusMs=ownerStats,actualFrameIntervalsMs=Stats(frameIntervals),layerRequestToDependentReadyMs=Stats(Ready),
            layerRequestToNewDurableMs=Stats(durable),outfitPlanCompleteSinceStartMs=Stats(FinishedOutfits),
            exactHistories,globalFallbackHistories,requestedLayers=Requested.Count,usableLayers=Ready.Count,diskLayers,solves=solveCount,
            newDurableLayers=Committed.Count,usableBeforeRelease=readyBefore,durableBeforeRelease=durableBefore,actionMs }));
    }
}
