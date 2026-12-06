// Executable benchmark only. GameFixture supplies numeric/mesh types and known support surfaces.
using System.Collections.Concurrent;
using System.Collections.Immutable;
using System.Diagnostics;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using RatkinFacePlaybackTest;
using RatkinFacePlaybackTest.ClothingCache;
using V = UnityEngine.Vector3;
using N = System.Numerics.Vector3;

internal static partial class FramePerf {
    static readonly int owner=Environment.CurrentManagedThreadId;
    static readonly long origin=Stopwatch.GetTimestamp();
    static readonly ConcurrentQueue<(string Name,string Key,double Start,double Ms,bool Owner)> samples=new();
    static long baseAlloc;
    static double Now()=>Stopwatch.GetElapsedTime(origin).TotalMilliseconds;
    public struct Probe : IDisposable {
        readonly string name,key;
        readonly double start;
        public Probe(string n,string k){
#if MAINTENANCE
            n=TagMaintenanceProbe(n);
#endif
            name=n;key=k;start=Now();
        }
        public readonly void Dispose()=>samples.Enqueue((name,key,start,Now()-start,Environment.CurrentManagedThreadId==owner));
    }
    public static void Published(string key)=>samples.Enqueue(("durablePublished",key,Now(),0,Environment.CurrentManagedThreadId==owner));
    public static Probe Observe(string name,string key="")=>new(name,key);
    static string Hash(string s)=>Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(s)));
    static object Summary(IEnumerable<double> values){
        var v=values.Order().ToArray();
        double P(double f)=>Math.Round(v[(int)Math.Ceiling(v.Length*f)-1],4);
        return v.Length==0?(object)new{n=0}:new{n=v.Length,p50=P(.50),p95=P(.95),p99=P(.99),max=P(1)};
    }
    static readonly List<double> frameCost=new(), intervals=new(), readyMs=new(),readyFrames=new();
    static readonly List<double> durableMs=new();
    static double[] offered=[];
    static int[] offeredFrame=[];
    static bool[] visible=[];
    static int maxSheetWriteReplay;
    static double activeFramesEnd;
    static int activeFrames;
    static Part? sharedSheet,sharedBody;
    static int frame, count, declines, maxWaiting,maxPending, diskHits, solved;
    static int firstFrame=-1, changedVertices;
    static double firstMs=-1,firstFrameEnd=-1,lastReady,start;
    static bool Raw=>Environment.GetEnvironmentVariable("FIT_FRAME_TRACE")=="1";
    static readonly List<double> installedMs=new();
    static readonly List<int> readyIds=new(),installedIds=new(),durableIds=new();
    static readonly List<long[]> backlogTrace=new();
    static long maxDeferredBytes;
    static FitStore? currentStore;
    static object? finalQueue;
    static object? afterOfferQueue;
    static long peakRss;
    static readonly Dictionary<string,int> ids=new();
    static readonly Dictionary<int,(V[],V[])> sheetValues=new();
    static double lastStart;

    static void Ready(int id){
        if(visible[id])return;
        visible[id]=true;count++;readyIds.Add(id);
        lastReady=Now();readyMs.Add(lastReady-offered[id]);
        readyFrames.Add(frame-offeredFrame[id]);
        if(firstFrame==-1){firstFrame=frame;firstMs=Now()-start;}
    }

    static void Installed(int id){
        installedIds.Add(id);installedMs.Add(Now()-offered[id]);
    }

    static void FinishFrame(double frameStart,int queued,int accepted,int period){
        var now=Now();
#if MAINTENANCE
        maintenance?.RecordFrame(frameStart,now);
#endif
        frameCost.Add(now-frameStart);
        if(firstFrame==frame&&firstFrameEnd<0)firstFrameEnd=now-start;
        if(frame>0)intervals.Add(frameStart-lastStart);
        lastStart=frameStart;
        maxWaiting=Math.Max(maxWaiting,queued);
        maxPending=Math.Max(maxPending,accepted);
        if(Raw){
            long writes=0,bytes=0;
#if !BASELINE && !PREVIOUS
            var snapshot=currentStore!.Writer.Snapshot();writes=snapshot.PendingCount;bytes=snapshot.PendingBytes;
#endif
            backlogTrace.Add(new long[]{frame,queued,accepted,count,writes,bytes});
        }
        if((frame&15)==0){using var proc=Process.GetCurrentProcess();peakRss=Math.Max(peakRss,proc.WorkingSet64);}
        double left=period-(Now()-frameStart);
        if(left>=1)Thread.Sleep((int)left);
        while(Now()-frameStart<period)Thread.Yield();
        frame++;
        if(Now()-start>90000)throw new TimeoutException($"undrained load at frame {frame}, available {count}, waiting {queued}");
    }

    static Part Cylinder(int vertices,float radius){
        var p=new V[vertices];var n=new V[vertices];
        for(int i=0;i<vertices;i++){
            float a=(i%16)*MathF.Tau/16f;
            n[i]=new(MathF.Sin(a),0,MathF.Cos(a));
            p[i]=n[i]*radius+V.up*((float)(i/16)/Math.Max(1,(vertices+15)/16-1));
        }
        return new(p,n,radius);
    }
    static FitReceipt Receipt(int i){
        var outfit=OutfitKey.Of("shape",new[]{"layer",$"cloth{i}"});
        return new(new(outfit,$"cloth{i}","standing",1),Hash($"sig-{i}"));
    }

    static void Begin(int n){
        offered=new double[n];offeredFrame=new int[n];visible=new bool[n];
        baseAlloc=GC.GetTotalAllocatedBytes(true);
#if MAINTENANCE
        maintenance?.StartWorkerAndWaitAtEntry();
#endif
        start=Now();
#if MAINTENANCE
        maintenance?.Release();
#endif
    }

    static void Arrive(Queue<int> waiting,ref int next,int n,double t,int period,int burst){
        int due=Math.Min(n,((int)((t-start)/period)+1)*burst);
        while(next<due){
            offered[next]=start+(next/burst)*period;offeredFrame[next]=frame;
            waiting.Enqueue(next++);
        }
    }

    static string Digest(int n){
        using var sha=IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        using var ms=new MemoryStream();using var w=new BinaryWriter(ms);
        for(int i=0;i<n;i++){
            ms.SetLength(0);
            var s=sheetValues[i];
            void PartBits(V[] a){foreach(var v in a){w.Write(v.x);w.Write(v.y);w.Write(v.z);}}
            PartBits(s.Item1);PartBits(s.Item2);
            w.Flush();sha.AppendData(ms.GetBuffer().AsSpan(0,(int)ms.Length));
        }
        return Convert.ToHexString(sha.GetHashAndReset());
    }

    static void SheetRun(int n,int verts,int period,int burst,bool evenOnly,int offset=0,bool contact=false,bool synchronous=false){
        var mesh=sharedSheet??=Cylinder(verts,1);var body=sharedBody??=Cylinder(verts,contact?1.008f:.5f);
        var callbacks=new bool[n];
        int Def(int i)=>offset+(evenOnly?i*2:i);
        var receipts=Enumerable.Range(0,n).Select(i=>Receipt(Def(i))).ToArray();
        for(int i=0;i<n;i++)AutomaticClothingFit59.SetSheet($"cloth{Def(i)}",mesh);
        var pending=new Queue<int>();var inFlight=new HashSet<int>();
        Begin(n);int next=0;
        while(count<n){
            double t=Now();
            Arrive(pending,ref next,n,t,period,burst);
#if !BASELINE && !PREVIOUS
            using(Observe("ownerSheetPump"))AutomaticClothingFit59.PumpSheets();
            maxSheetWriteReplay=Math.Max(maxSheetWriteReplay,AutomaticClothingFit59.PendingSheetWrites);
#endif
            // Redraw invalidated actors in this draw opportunity. Redraws do not consume
            // the identical external arrival/admission budget.
            foreach(int i in inFlight.ToArray())if(callbacks[i]){
                callbacks[i]=false;inFlight.Remove(i);Draw(i,true);
            }
            int attempts=Math.Min(burst,pending.Count);
            for(int j=0;j<attempts;j++)Draw(pending.Dequeue(),false);
            void Draw(int id,bool redraw){
                var receipt=receipts[id];
                AutomaticClothingFit59.Result r;
                using(Observe(redraw?"ownerSheetRedraw":"ownerSheetFit"))
                    r=AutomaticClothingFit59.Fit($"cloth{Def(id)}","shape",body,Array.Empty<Part>(),outfit:receipt.Slot.Outfit,
                        changed:synchronous?null:()=>{Installed(id);callbacks[id]=true;},receipt:()=>receipt);
                if(r.CacheKey!=null)ids[r.CacheKey]=id;
                if(r.Pending){
                    if(r.Retry){declines++;pending.Enqueue(id);}else inFlight.Add(id);
                }else{
                    if(!r.Pass||r.Part==null)throw new Exception($"sheet failure: {r.Reason}");
                    if(!redraw)Installed(id);
                    if(r.Origin=="disk")diskHits++;else solved++;
                    changedVertices+=r.Changed;
                    sheetValues[id]=(r.Part.basis,r.Part.normals);
                    Ready(id);
                }
            }
            FinishFrame(t,pending.Count,inFlight.Count,period);
        }
    }

    static void SettleSheets(FitStore store,int period){
        activeFrames=frame;activeFramesEnd=Now()-start;
#if !BASELINE && !PREVIOUS
        afterOfferQueue=store.Writer.Snapshot();
        int quiet=0;
        while(quiet<2){
            double t=Now();
            using(Observe("ownerSheetPump"))AutomaticClothingFit59.PumpSheets();
            int replay=AutomaticClothingFit59.PendingSheetWrites;
            var queue=store.Writer.Snapshot();
            maxSheetWriteReplay=Math.Max(maxSheetWriteReplay,replay);
            quiet=replay==0&&queue.PendingCount==0&&store.Writer.WhenIdle().IsCompleted?quiet+1:0;
            FinishFrame(t,0,0,period);
        }
#endif
    }

    static void ResetMeasures(){
        samples.Clear();frameCost.Clear();intervals.Clear();readyMs.Clear();readyFrames.Clear();durableMs.Clear();
        ids.Clear();sheetValues.Clear();installedMs.Clear();installedIds.Clear();readyIds.Clear();durableIds.Clear();backlogTrace.Clear();maxDeferredBytes=0;
        frame=count=declines=maxWaiting=maxPending=diskHits=solved=maxSheetWriteReplay=activeFrames=0;
        peakRss=0;firstFrame=-1;changedVertices=0;firstMs=firstFrameEnd=-1;lastReady=lastStart=0;
        afterOfferQueue=null;
    }

    sealed class PanelKernel:IFitKernel,IFitPrepareInstall {
        public string CacheContract=>"synthetic-panel-contract";
        public FitOutput Solve(FitInput input,CancellationToken token){
            using var probe=Observe("panelFixtureSolver",input.Key);
            int id=int.Parse(input.Receipt!.Slot.Target.AsSpan(5));
            var p=input.Source.Positions;
            int idx=id%p.Length;
            return new(true,p.SetItem(idx,p[idx]+new N(.001f,0,0)),input.Source.Normals);
        }
        readonly PanelFitKernel59 adapter=new();
        public IFitInstallData PrepareInstall(FitInput input,FitOutput output,CancellationToken token)=>adapter.PrepareInstall(input,output,token);
    }
    static void PanelRun(FitStore store,int n,int verts,int period,int burst,bool warm,bool evenOnly){
        var mesh=Cylinder(verts,1);
        N AsN(V v)=>new(v.x,v.y,v.z);
        var geo=new Geometry(mesh.basis.Select(AsN),mesh.normals.Select(AsN),Array.Empty<int>(),"fixture");
        var kernel=new PanelKernel();
        var work=new FitWork(store,kernel);
        var inputs=Enumerable.Range(0,n).Select(row=>{
            int i=evenOnly?row*2:row;
            var receipt=Receipt(i);
            var policy=JsonSerializer.Serialize(new PanelFitKernel59.Policy("cloth"+i,"fixture",true,1f,Array.Empty<int>(),
                Array.Empty<RigidClothingFit59.PanelRule>(),null!));
            return new FitInput(kernel.CacheContract,"engine",policy,receipt.Slot.Outfit,geo,geo,ImmutableArray<Geometry>.Empty){Receipt=receipt};
        }).ToArray();
        var pending=new Queue<int>();var installedParts=new List<Part>();
        Begin(n);int next=0,done=0;var doneSet=new HashSet<string>();
        if(warm)work.StartWarm(TimeSpan.FromSeconds(30));
        void Available(string key,WorkResult r){
            if(!ids.TryGetValue(key,out int i))throw new Exception("Unknown worker key");
            if(r.Output?.Passed!=true)throw new Exception("Worker did not produce a fit: "+r.State);
            if(!visible[i]){
                AutomaticClothingFit59.Result result;
                using(Observe("ownerPanelInstall"))result=AutomaticClothingFit59.InstallPanelFit(inputs[i],mesh,r);
                if(!result.Pass||result.Part==null)throw new Exception("Prepared panel did not install");
                sheetValues[i]=(result.Part.basis,result.Part.normals);
                installedParts.Add(result.Part);Installed(i);Ready(i);
            }
        }
        void Done(string key,WorkResult r){
            Available(key,r);
            if(doneSet.Add(key)){done++;if(r.State==WorkState.Disk)diskHits++;else solved++;}
        }
        while(done<n){
            double t=Now();
            Arrive(pending,ref next,n,t,period,burst);
            int attempts=Math.Min(burst,pending.Count);
            for(int j=0;j<attempts;j++){
                int i=pending.Dequeue();
                WorkState state;
                using(Observe("ownerPanelSubmit"))state=work.Submit(inputs[i],warm);
                if(state==WorkState.Queued)ids[inputs[i].Key]=i;
                else if(state==WorkState.NoCapacity){declines++;pending.Enqueue(i);}
                else throw new Exception("Submission failed: "+state);
            }
            using(Observe("ownerPanelPump")){
#if BASELINE || PREVIOUS
                work.Pump(Done);
#else
                work.Pump(Done,Available);
#endif
            }
#if !BASELINE && !PREVIOUS
            maxSheetWriteReplay=Math.Max(maxSheetWriteReplay,work.DeferredWrites);
            maxDeferredBytes=Math.Max(maxDeferredBytes,work.DeferredBytes);
#endif
            FinishFrame(t,pending.Count,next-pending.Count-done,period);
        }
        activeFrames=frame;activeFramesEnd=Now()-start;
#if !BASELINE && !PREVIOUS
        afterOfferQueue=store.Writer.Snapshot();int quiet=0;
        while(quiet<2){
            double t=Now();
            using(Observe("ownerPanelPump"))work.Pump(Done,Available);
            maxSheetWriteReplay=Math.Max(maxSheetWriteReplay,work.DeferredWrites);
            quiet=work.DeferredWrites==0&&store.Writer.Snapshot().PendingCount==0&&store.Writer.WhenIdle().IsCompleted?quiet+1:0;
            FinishFrame(t,0,0,period);
        }
#endif
        GC.KeepAlive(installedParts);
    }

    static object TraceReport(){
        var events=samples.ToArray();
        foreach(var e in events)
            if(e.Name=="durablePublished" && ids.TryGetValue(e.Key,out var i)){durableMs.Add(e.Start+e.Ms-offered[i]);durableIds.Add(i);}
        return events.Where(e=>e.Name!="durablePublished").GroupBy(e=>(e.Name,e.Owner)).ToDictionary(g=>g.Key.Name+(g.Key.Owner?"OwnerMs":"BackgroundMs"),
            g=>Summary(g.Select(e=>e.Ms)));
    }

    static void Micro(FitStore store,string op,int n,int verts){
        var receipts=Enumerable.Range(0,n).Select(Receipt).ToArray();
        var keys=Enumerable.Range(0,n).Select(i=>Hash($"fixture/micro/{i}")).ToArray();
        var values=Enumerable.Range(0,n).Select(i=>{
            var points=new N[verts];var normals=new N[verts];var random=new Random(i);
            for(int j=0;j<verts;j++){points[j]=new(random.NextSingle(),random.NextSingle(),random.NextSingle());normals[j]=N.UnitY;}
            return new FitOutput(true,points.ToImmutableArray(),normals.ToImmutableArray());
        }).ToArray();
        bool Equal(FitOutput? result,FitOutput want)=>result!=null&&result.Positions.SequenceEqual(want.Positions)&&result.Normals.SequenceEqual(want.Normals);
        var latency=new List<double>();var warm=new List<double>();
        int failures=0,hits=0;long entered=store.Commits;
        var entire=Stopwatch.StartNew();
        if(op=="bulk"){
            Task.Run(()=>{
#if BASELINE
                _=store.ReadReceipts();
#else
                store.MigrateLegacy();
#endif
            }).GetAwaiter().GetResult();
            var perRow=samples.Where(s=>s.Name=="importRow").Select(s=>s.Ms);
            if(store.ReadReceipts().Count!=n)throw new Exception("Bulk import lost a receipt");
            Console.WriteLine(JsonSerializer.Serialize(new{rows=n,batchMs=entire.Elapsed.TotalMilliseconds,importRowMs=Summary(perRow)}));
            return;
        }
        // The background sample contains a real blocking store operation as used by the writer;
        // worker startup, fixture generation and verification are outside each operation timer.
        Task.Run(()=>{
            for(int pass=0;pass<(op=="read"?4:1);pass++)for(int i=0;i<n;i++){
                bool ok;long tick=Stopwatch.GetTimestamp();
                if(op=="read"||op=="migration"){
#if BASELINE
                    var got=store.Read(keys[i],verts,store.Epoch,receipts[i].Slot);
#else
                    var got=op=="migration"?store.Read(keys[i],verts,store.Epoch,receipts[i].Slot):store.ReadCurrent(keys[i],verts,receipts[i].Slot,out _);
#endif
                    (pass==0?latency:warm).Add(Stopwatch.GetElapsedTime(tick).TotalMilliseconds);
                    ok=Equal(got,values[i]);if(ok)hits++;
                }else{
                    var key=op=="replace"?Hash("replacement/"+i):keys[i];
                    ok=store.Write(key,op=="replace"?values[0]:values[i],verts,store.Epoch,default,receipts[i]);
                    latency.Add(Stopwatch.GetElapsedTime(tick).TotalMilliseconds);
                }
                if(!ok)failures++;
            }
        }).GetAwaiter().GetResult();
        double closeout=0;
        if(op=="migration"){
            var t=Stopwatch.StartNew();
            if(store.ReadReceipts().Count!=n)throw new Exception("Migration receipt count changed");
            closeout=t.Elapsed.TotalMilliseconds;
        }
        if(failures!=0)throw new Exception($"{op} failed for {failures} records");
        using var proc=Process.GetCurrentProcess();
        Console.WriteLine(JsonSerializer.Serialize(new{op,rows=n,raw=Raw?(object)new{backgroundMs=latency,warmBackgroundMs=warm}:null,backgroundMs=Summary(latency),warmBackgroundMs=Summary(warm),
            elapsedMs=entire.Elapsed.TotalMilliseconds,closeoutMs=closeout,hits,failures,commits=store.Commits-entered,
            rssBytes=proc.WorkingSet64,peakRssBytes=proc.PeakWorkingSet64}));
    }

    public static int Main(string[] args){
        string mode=args[0];
        string install=args[1],saves=args[2];
        Verse.UnityData.Owner=Environment.CurrentManagedThreadId;
        PlaybackMod.Pack.RootDir=install;Verse.GenFilePaths.SaveDataFolderPath=saves;
        int n=int.Parse(args[3]),verts=int.Parse(args[4]),period=int.Parse(args[5]),burst=int.Parse(args[6]);
        var store=currentStore=ClothingFitCache59.Store;
#if MAINTENANCE
        if(ConfigureMaintenance(args,store))return 0;
#endif
        string control=Path.GetDirectoryName(install)!;
        File.WriteAllText(Path.Combine(control,"started"),"");
        if(mode.StartsWith("micro-")){Micro(store,mode[6..],n,verts);return 0;}
        if(mode=="legacy-lock"){
            string root=Path.Combine(saves,"ClothingFitCache59");
            string mutex=SharedFigureRuntime.Contracts.FitCacheStorageV1.MutexName(root,"RatkinFit59_");
            return SharedFigureRuntime.Contracts.FitCacheStorageV1.Locked(root,mutex,()=>{
                File.WriteAllText(Path.Combine(control,"locked"),"");
                for(int i=0;i<10000&&!File.Exists(Path.Combine(control,"release"));i++)Thread.Sleep(2);
                return 0;
            });
        }
        bool sheet=mode.StartsWith("sheet",StringComparison.Ordinal);
        if(mode=="sheet-ram"||mode=="sheet-jit"){
            bool ram=mode=="sheet-ram";
            SheetRun(ram?n:8,verts,period,burst,false,ram?0:n+2000);
            SettleSheets(store,period);
            ResetMeasures();
        }
        long initialCommits=store.Commits,initialHits=AutomaticClothingFit59.Hits;
        if(sheet){
            SheetRun(n,verts,period,burst,mode=="sheet-even",0,mode=="sheet-contact",mode=="sheet-sync");
            SettleSheets(store,period);
        }
        else if(mode.StartsWith("panel",StringComparison.Ordinal)){
            PanelRun(store,n,verts,period,burst,mode=="panel-warm",mode=="panel-even");
        }
        else throw new ArgumentException(mode);
        double allReady=lastReady-start;
#if !BASELINE && !PREVIOUS
        afterOfferQueue??=store.Writer.Snapshot();
        if(!store.Writer.WhenIdle().Wait(TimeSpan.FromSeconds(30)))throw new TimeoutException("persistence writer did not drain");
        finalQueue=store.Writer.Snapshot();
#endif
        double drained=Now()-start;
        long untracked=0;
#if !BASELINE && !PREVIOUS
        untracked=AutomaticClothingFit59.UntrackedSheetWrites;
#endif
#if MAINTENANCE
        var maintenanceResult=maintenance?.Complete();
#endif
        var stages=TraceReport();
        string digest=Digest(n);
        GC.Collect();GC.WaitForPendingFinalizers();GC.Collect();
        using var proc=Process.GetCurrentProcess();proc.Refresh();
        Console.WriteLine(JsonSerializer.Serialize(new{
            #if MAINTENANCE
            maintenance=maintenanceResult,
#endif
            mode,rows=n,vertices=verts,periodMs=period,burst,digest,count,diskHits,solved,changedVertices,frames=frame,firstFrame,firstReadyMs=firstMs,firstPresentOpportunityMs=firstFrameEnd,
            allReadyMs=allReady,drainedMs=drained,activeFrames,activeFramesEndMs=activeFramesEnd,tailFrames=frame-activeFrames,peakDeferredDescriptors=maxSheetWriteReplay,
            activeFrameWorkMs=Summary(frameCost.Take(activeFrames)),tailFrameWorkMs=Summary(frameCost.Skip(activeFrames)),
            installNotificationMs=Summary(installedMs),maxDeferredPanelMetadataBytes=maxDeferredBytes,
            raw=Raw?(object)new{ownerFrameWorkMs=frameCost,frameIntervalMs=intervals,readyIds,readyMs,readyFrames,installedIds,installedMs,
                durableIds,durableMs,backlog=backlogTrace,stageMs=samples.Where(e=>e.Name!="durablePublished")
                    .GroupBy(e=>(e.Name,e.Owner)).ToDictionary(g=>g.Key.Name+(g.Key.Owner?"Owner":"Background"),g=>g.Select(e=>e.Ms).ToArray())}:null,
            ramHits=AutomaticClothingFit59.Hits-initialHits,committedThisPhase=store.Commits-initialCommits,submitToAvailableMs=Summary(readyMs),framesUntilAvailable=Summary(readyFrames),
            ownerFrameWorkMs=Summary(frameCost),frameIntervalMs=Summary(intervals),submitToDurableMs=Summary(durableMs),
            stages,retryAdmissions=declines,peakUnadmitted=maxWaiting,peakInProgress=maxPending,afterOfferQueue,finalQueue,untrackedSheetWrites=untracked,
            rssBytes=proc.WorkingSet64,peakRssBytes=Math.Max(peakRss,proc.PeakWorkingSet64),allocatedBytes=GC.GetTotalAllocatedBytes(true)-baseAlloc,
            store.Commits,store.Failures,store.Suppressed
        }));
        return 0;
    }
}
