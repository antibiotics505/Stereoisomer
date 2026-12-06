using System.Collections.Immutable;
using System.Numerics;
using System.Runtime.InteropServices;
using System.Text.Json;
using RatkinFacePlaybackTest.ClothingCache;

internal static partial class FramePerf {
    static MaintenanceRun? maintenance;
    [ThreadStatic] static bool maintenanceThread;

    static string TagMaintenanceProbe(string label) {
        if(!maintenanceThread)return label;
        maintenance!.Reached(label);
        return "maintenance."+label;
    }

    sealed class MaintenanceRow {
        public FitReceipt Receipt {get;}
        public string Before {get;}
        public string After {get;}

        public MaintenanceRow(int i) {
            string target="archive"+i;
            var outfit=OutfitKey.Of("archiveShape",new[]{"archiveLiner",target});
            Receipt=new(new(outfit,target,"maintenance",1),Hash("archive/receipt/"+i));
            Before=Hash("archive/old/"+i);
            After=Hash("archive/new/"+i);
        }
    }

    static FitOutput ArchiveGeometry(int variant,int vertices) {
        var r=new Random(0x102030+variant);
        var p=ImmutableArray.CreateBuilder<Vector3>(vertices);
        var n=ImmutableArray.CreateBuilder<Vector3>(vertices);
        for(int j=0;j<vertices;j++){
            p.Add(new(r.NextSingle(),r.NextSingle(),r.NextSingle()));
            n.Add(new(r.NextSingle(),r.NextSingle(),r.NextSingle()));
        }
        return new(true,p.MoveToImmutable(),n.MoveToImmutable());
    }

    static bool SameBits(ImmutableArray<Vector3> a,ImmutableArray<Vector3> b)=>
        MemoryMarshal.AsBytes(a.AsSpan()).SequenceEqual(MemoryMarshal.AsBytes(b.AsSpan()));

    static bool ConfigureMaintenance(string[] args,FitStore store) {
        if(args.Length==7)return false; // Ordinary sheet seeding/verification with the same binary.
        if(args.Length!=9)throw new ArgumentException("Expected archive record count and vertex count");
        string mode=args[0];
        int n=int.Parse(args[7]),vertices=int.Parse(args[8]);
        var rows=Enumerable.Range(0,n).Select(i=>new MaintenanceRow(i)).ToArray();
        if(mode=="maintenance-seed"){
            long e=store.Epoch;
            for(int i=0;i<n;i++){
                var row=rows[i];
                if(!store.Write(row.Before,ArchiveGeometry(i,vertices),vertices,e,default,row.Receipt))
                    throw new Exception("Could not seed archive slot "+i);
            }
            Console.WriteLine(JsonSerializer.Serialize(new{seeded=n,vertices}));
            return true;
        }
        if(mode=="maintenance-verify-original"||mode=="maintenance-verify-replacement"){
            bool replaced=mode.EndsWith("replacement");
            var shared=ArchiveGeometry(n,vertices);
            long epoch=store.Epoch;
            for(int i=0;i<n;i++){
                var row=rows[i];var expected=replaced?shared:ArchiveGeometry(i,vertices);
                var got=store.Read(replaced?row.After:row.Before,vertices,epoch,row.Receipt.Slot);
                if(got==null||!got.ValidFor(vertices)||!SameBits(got.Positions,expected.Positions)||!SameBits(got.Normals,expected.Normals))
                    throw new Exception("Byte mismatch in archive slot "+i);
                if(replaced&&store.Read(row.Before,vertices,epoch,row.Receipt.Slot)!=null)
                    throw new Exception("Old exact key survived slot replacement");
            }
            Console.WriteLine(JsonSerializer.Serialize(new{verified=n,obsoleteKeysMissed=replaced?n:0}));
            return true;
        }
        if(mode!="sheet-with-migration"&&mode!="sheet-with-reclamation")throw new ArgumentException(mode);
        maintenance=new(store,rows,vertices,mode=="sheet-with-migration");
        return false;
    }

    sealed class MaintenanceRun {
        readonly FitStore store;
        readonly MaintenanceRow[] rows;
        readonly FitOutput replacement;
        readonly int vertices;
        readonly bool migrate;
        readonly string entryProbe,unitProbe;
        readonly ManualResetEventSlim entered=new(),proceed=new();
        readonly List<(double Start,double End)> frames=new();
        double launched,reached,released,finished;
        Task? work;
        int completed;
        bool signalled;

        internal MaintenanceRun(FitStore store,MaintenanceRow[] rows,int vertices,bool migrate){
            this.store=store;this.rows=rows;this.vertices=vertices;this.migrate=migrate;
            replacement=ArchiveGeometry(rows.Length,vertices);
#if BASELINE
            // UAT owns the external records. Its native title-menu sweep verifies v5 receipts,
            // including existing foreground sheets. There is no UAT format conversion.
            entryProbe=migrate?"legacyMutexWait":"storeCommit";
            unitProbe=migrate?"receiptEntry":"storeCommit";
#else
            entryProbe=unitProbe=migrate?"importRow":"storeCommit";
#endif
        }

        internal void StartWorkerAndWaitAtEntry(){
            work=Task.Factory.StartNew(Run,CancellationToken.None,TaskCreationOptions.LongRunning,TaskScheduler.Default);
            if(!entered.Wait(TimeSpan.FromSeconds(12))){
                proceed.Set();
                if(work.IsCompleted)work.GetAwaiter().GetResult();
                throw new TimeoutException("Maintenance did not reach its first actual operation");
            }
        }

        internal void Reached(string label){
            if(signalled||label!=entryProbe)return;
            signalled=true;reached=Now();entered.Set();
            if(!proceed.Wait(TimeSpan.FromSeconds(12)))throw new TimeoutException("Foreground failed to release maintenance");
            released=Now();
        }
        internal void Release()=>proceed.Set();
        internal void RecordFrame(double t,double end)=>frames.Add((t,end));

        void Run(){
            maintenanceThread=true;
            try{
                launched=Now();
                if(migrate){
#if BASELINE
                    completed=store.ReadReceipts().Count(r=>r.Slot.Context=="maintenance");
#else
                    store.MigrateLegacy();
                    // Independent reopen verifies every archive row after measurement.
#endif
                }else{
                    var epoch=store.Epoch;
                    foreach(var row in rows){
                        if(!store.Write(row.After,replacement,vertices,epoch,default,row.Receipt))
                            throw new IOException("Maintenance slot replacement did not commit");
                        completed++;
                    }
                }
            }finally{finished=Now();maintenanceThread=false;}
        }

        internal object Complete(){
            if(work==null||!work.Wait(TimeSpan.FromSeconds(60)))throw new TimeoutException("Maintenance did not finish");
            double Overlap(double a,double b)=>Math.Max(0,Math.Min(b,finished)-Math.Max(a,released));
            bool During(double t)=>t>=released&&t<=finished;
            var active=frames.Take(activeFrames).ToArray();
            var activeOverlap=active.Where(f=>Overlap(f.Start,f.End)>0).ToArray();
            var consumed=readyIds.Select((id,i)=>offered[id]+readyMs[i]).ToArray();
            var relevant=samples.ToArray();
            var visits=relevant.Where(e=>e.Name=="maintenance."+unitProbe).OrderBy(e=>e.Start).ToArray();
#if !BASELINE
            if(migrate)completed=visits.Length;
#endif
            if(completed!=rows.Length)throw new Exception($"Maintenance completed {completed}/{rows.Length} archive records");
            var ownerCalls=relevant.Where(e=>e.Owner&&(e.Name=="ownerSheetFit"||e.Name=="ownerSheetRedraw")).ToArray();
            var concurrentCalls=ownerCalls.Where(e=>Overlap(e.Start,e.Start+e.Ms)>0).ToArray();
            double window=finished-released;
            var summary=new{
                kind=migrate?"legacy":"replace",requested=rows.Length,completed,vertices,entryProbe,unitProbe,
#if BASELINE
                operation=migrate?"native verified receipt sweep (no migration in UAT)":"slot replacement",
#else
                operation=migrate?"FitStore.MigrateLegacy":"slot replacement",
#endif
                preparationBeforeGateMs=reached-launched,gateWaitExcludedMs=released-reached,
                timedBatchMs=window,totalExcludingGateMs=(reached-launched)+window,
                maintenanceStartRelativeMs=released-start,maintenanceEndRelativeMs=finished-start,
                resolvesDuringMaintenance=consumed.Count(During),offeredDuringMaintenance=offered.Count(During),
                activeOwnerWorkIntersectMs=activeOverlap.Sum(f=>Overlap(f.Start,f.End)),
                foregroundWallIntersectMs=Overlap(start,lastReady),
                completedBeforeFirstResult=finished<consumed.Min(),
                overlappedOwnerFramesMs=Summary(activeOverlap.Select(f=>f.End-f.Start)),
                remainingOwnerFramesMs=Summary(active.Where(f=>Overlap(f.Start,f.End)==0).Select(f=>f.End-f.Start)),
                overlappedSheetCallsMs=Summary(concurrentCalls.Select(e=>e.Ms)),
                ownerSheetCallCount=ownerCalls.Length,unitWorkMs=Summary(visits.Select(e=>e.Ms)),
                raw=new{
                    maintenanceUnits=visits.Select(e=>new[]{e.Start-start,e.Ms}).ToArray(),
                    activeOwnerWindows=active.Select(f=>new[]{f.Start-start,f.End-start}).ToArray(),
                    ownerSheetWindows=ownerCalls.Select(e=>new[]{e.Start-start,e.Start+e.Ms-start}).ToArray()
                }
            };
            entered.Dispose();proceed.Dispose();return summary;
        }
    }
}
