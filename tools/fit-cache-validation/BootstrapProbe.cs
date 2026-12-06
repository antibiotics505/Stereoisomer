// Compiled only into the disposable SQLite first-open fixture.
using System.Diagnostics;
using RatkinFacePlaybackTest.ClothingCache;

internal static class BootstrapProbe {
    static string? root;
    static int first,owner;
    static bool barrier;
    internal static bool Start(FitStore store,string mode) {
        root=Environment.GetEnvironmentVariable("FIT_FIRST_BUSY_CONTROL");
        if(mode=="clear-peer"){
            store.Clear();
            return true;
        }
        if(string.IsNullOrEmpty(root))return false;
        owner=Environment.CurrentManagedThreadId;
        barrier=File.Exists(Path.Combine(root,"gate-busy"));
        if(File.Exists(Path.Combine(root,"observe-epoch")))Mark("epoch",store.Epoch.ToString());
        Mark("armed","");
        Wait("submit");
        if(mode=="cancel-probe"){
            var db=new SharedFigureRuntime.Contracts.FitCacheDatabaseV2(store.DirectoryPath);
            using var stop=new CancellationTokenSource();
            var read=Task.Run(()=>db.ReadCurrentOnWorker(null,new string('A',64),15,out _,out _,stop.Token));
            Wait("busy");
            stop.Cancel();Mark("token-cancelled","");
            try{read.GetAwaiter().GetResult();throw new Exception("Cancelled retry returned");}
            catch(OperationCanceledException) when(stop.IsCancellationRequested){Mark("cancel-observed","");}
            return true;
        }
        return false;
    }
    static void Wait(string name) {
        var clock=Stopwatch.StartNew();
        while(!File.Exists(Path.Combine(root!,name))){
            if(clock.Elapsed.TotalSeconds>=15)throw new TimeoutException("Fixture gate "+name);
            Thread.Sleep(1);
        }
    }
    static void Mark(string name,string value) {
        var path=Path.Combine(root!,name);
        File.WriteAllText(path+".next",value);
        File.Move(path+".next",path,true);
    }
    internal static void Busy(int status) {
        if(string.IsNullOrEmpty(root)||Interlocked.CompareExchange(ref first,1,0)!=0)return;
        if(Environment.CurrentManagedThreadId==owner)throw new Exception("Owner thread entered SQLite busy handler");
        Mark("busy",status.ToString());
        if(barrier)Wait("release-probe");
    }
    internal static void Ready(){
        if(!string.IsNullOrEmpty(root))Mark("visible","");
    }
    internal static void Frame(int frame){
        if(!string.IsNullOrEmpty(root)&&frame==8)Mark("pumped","");
    }
}
