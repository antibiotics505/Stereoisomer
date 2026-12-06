using System.Diagnostics;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using RatkinFacePlaybackTest.ClothingCache;
using SharedFigureRuntime.Contracts;

// The runner inserts these two barriers only in its compiled copy of the migration source.
// Gates let the test abort or clear a real transaction at a known point without racing a timer.
internal static class MigrationBatchChecks {
    static string location="";
    static int visits;
    static readonly ManualResetEventSlim reached=new(), resume=new();
    public static void At(string stage) {
        if(stage!=location||Interlocked.Increment(ref visits)!=(stage=="prepare"?2:1))return;
        reached.Set();
        if(!resume.Wait(TimeSpan.FromSeconds(10)))throw new TimeoutException("Fixture failed to release "+stage);
    }

    static void Check(bool passed,string oracle){
        if(!passed)throw new InvalidOperationException(oracle);
    }

#if GROUP_API
    static object CheckTransaction(string install,bool raw) {
#if !GEOMETRY_GROUP
        if(raw)throw new InvalidOperationException("Geometry group API unavailable");
#endif
        var db=new FitCacheDatabaseV2(Path.Combine(install,"batch-api"));
        static string Hash(string s)=>Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(s)));
        var a=Hash("slot A");var b=Hash("slot B");var k=Hash("exact key");var later=Hash("newer key");
        (string?,string,int,byte[],byte[]?,byte[]?)[] fits=[(a,k,5,[1],[2],[3]),(b,k,5,[1],[2],[3])];
        int Import(long epoch,Func<byte[]?,byte[]?>? recent,CancellationToken token) {
#if GEOMETRY_GROUP
            if(raw)return db.ImportGeometryBatch(fits,epoch,recent,token);
#endif
            return db.ImportBatch(fits,epoch,recent,token);
        }
        using var cancel=new CancellationTokenSource();
        try{
            Import(0,old=>{cancel.Cancel();return [9];},cancel.Token);
            throw new InvalidOperationException("cancelled group committed");
        }catch(OperationCanceledException) when(cancel.IsCancellationRequested){}
        Check(db.Read(a,k,5,0)==null&&db.Read(b,k,5,0)==null&&db.ReadRecent()==null,"cancelled group left a partial row or hint");
        Check(Import(0,_=>[9],default)==2,"insert count");
        Check(Import(0,null,default)==0,"idempotent import advanced logical count");
        var packet=db.Read(b,k,5,0);
        Check(packet!=null&&(raw?FitPayloadCodecV2.Unpack(packet,null):packet).SequenceEqual(new byte[]{1}),
            "alternate geometry packet changed");
        var historical=db.ReceiptsWithHistory(0,null,16);
        Check(historical.Count==2&&historical.All(r=>r.History?.SequenceEqual(new byte[]{3})==true),"row history changed");
        Check(db.WriteWithHistory(a,later,5,0,[77],[8],null,[4],default),"incumbent write");
        Check(Import(0,null,default)==0,"old import replaced newer address");
        Check(db.Read(a,k,5,0)==null&&db.Read(a,later,5,0)!.SequenceEqual(new byte[]{77}),"wrong exact-key incumbent");
        Check(db.Clear(default)==2,"clear count");
        var epoch=db.Epoch;
        try{
            Import(0,null,default);
            throw new InvalidOperationException("retired epoch accepted");
        }catch(OperationCanceledException){}
        Check(epoch==1&&db.Read(a,k,5,epoch)==null&&db.ReadRecent()==null,"clear resurrected rows or hints");
        return new {inserted=2,replayed=0,newerPreserved=true,clearedEpoch=epoch};
    }
#endif

    internal static int Main(string[] args){
        string mode=args[0], install=args[1], saves=args[2];
        int count=int.Parse(args[3]);var store=new FitStore(install,saves);
        if(mode=="verify")return Program.Main(["bench",install,saves,args[3],"64","16","dense"]);
#if GROUP_API
        if(mode is "transaction" or "raw-transaction"){Console.WriteLine(JsonSerializer.Serialize(CheckTransaction(install,mode=="raw-transaction")));return 0;}
#endif
        var db=new FitCacheDatabaseV2(store.DirectoryPath);
        string root=Path.Combine(saves,"ClothingFitCache59");
        int Files()=>Directory.Exists(root)?Directory.EnumerateFiles(root,"*.fit").Count():0;
        int Rows()=>db.Receipts(db.Epoch,null,count+1).Count;
        // Initialize before the coordinated clear so the observer tests epoch
        // publication, separately from WAL creation at first open.
        db.WriteRecent("[]"u8.ToArray(),0,default);
        Check(Files()==count,"old fixture files absent");
        if(mode=="missing-key"){
            var mutex=FitCacheStorageV1.MutexName(root,"RatkinFit59_");
            var held=Task.Factory.StartNew(()=>FitCacheStorageV1.Locked(root,mutex,()=>{
                reached.Set();if(!resume.Wait(TimeSpan.FromSeconds(10)))throw new TimeoutException();
                return true;
            }),CancellationToken.None,TaskCreationOptions.LongRunning,TaskScheduler.Default);
            Check(reached.Wait(TimeSpan.FromSeconds(5)),"could not hold V1 mutex");
            try{
                var clock=Stopwatch.StartNew();
                var miss=store.Read(new string('F',64),64,0);
                Check(miss==null&&store.Failures==0&&Files()==count,"absent targeted row touched locked legacy store");
                Console.WriteLine(JsonSerializer.Serialize(new{mode,ownerMs=clock.Elapsed.TotalMilliseconds,store.Failures,before=count,after=Files()}));
            }finally{resume.Set();held.GetAwaiter().GetResult();}
            return 0;
        }
        if(mode=="publish-before-probe"){
            location="miss";
            var key=Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes("key/0/0")));
            var slot=new FitSlot(OutfitKey.Of("shape",["inner","outer0"]),"outer0","standing",1);
            var read=Task.Run(()=>store.Read(key,64,0,slot));
            Check(reached.Wait(TimeSpan.FromSeconds(5)),"reader never saw initial V2 miss");
            try{
                store.StartMigration().GetAwaiter().GetResult();
                Check(Files()==0&&!Directory.Exists(root),"migration did not retire the original directory");
            }finally{resume.Set();}
            var hit=read.GetAwaiter().GetResult();
            Check(hit?.ValidFor(64)==true,"lost exact-key fit committed just after first miss");
            Console.WriteLine(JsonSerializer.Serialize(new{mode,retired=true,recovered=hit!.Positions.Length}));
            return 0;
        }
        location=mode=="after-commit"?"retire":"prepare";
        var first=store.StartMigration();
        Check(reached.Wait(TimeSpan.FromSeconds(10)),"production migration failed to reach its barrier");
        int durableBefore=Rows(), before=Files();
        try{
            Check(before==count,"retired uncommitted source");
            if(mode=="after-commit")Check(durableBefore>0&&durableBefore<count,"not at a committed working group");
            else Check(durableBefore==0,"group visible before publication");
            if(mode=="clear"){
                var clear=Task.Run(()=>store.Clear());
                Check(SpinWait.SpinUntil(()=>{try{return db.Epoch>0;}catch(FitCacheBusyException){return false;}},TimeSpan.FromSeconds(5)),"clear held behind legacy preparation");
                resume.Set();Task.WaitAll(first,clear);
                Check(Rows()==0&&Files()==0,"clear during staged legacy batch resurrected data");
                Console.WriteLine(JsonSerializer.Serialize(new{mode,preparedBefore=before,rowsAfter=Rows(),epoch=db.Epoch}));return 0;
            }
            var owner=Task.Run(store.PauseMigration);
            Check(owner.Wait(TimeSpan.FromSeconds(2)),"pause waited for held legacy mutex");
            if(mode=="rapid-resume"){
                var second=store.StartMigration();
                Check(ReferenceEquals(first,second),"overlapping resume created a second worker");
                resume.Set();second.GetAwaiter().GetResult();
            }else{
                resume.Set();first.GetAwaiter().GetResult();
                Check(!store.MigrationComplete&&Files()==before&&Rows()==durableBefore,"pause lost source or published the cancelled batch");
                store.StartMigration().GetAwaiter().GetResult();
            }
        }finally{resume.Set();}
        Check(Rows()==count&&Files()==0&&store.MigrationComplete,"resume failed to converge");
#if GROUP_API
        Check(store.Commits==count,"resume counted a durable fit twice");
#endif
        Check(store.StartMigration().IsCompletedSuccessfully,"completed migration restarted");
        Console.WriteLine(JsonSerializer.Serialize(new{mode,before,durableBefore,after=Rows(),sourceAfter=Files(),store.Commits}));
        return 0;
    }
}
