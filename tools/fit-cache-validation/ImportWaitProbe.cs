// Linked only into the separate Linux diagnostic executable. Production binaries have no hooks.
using System.Collections.Concurrent;
using System.Diagnostics;
using System.Runtime.InteropServices;

internal static partial class FramePerf {
    struct WaitEvent {
        internal string role,site;
        internal double begin,end;
    }
    static readonly ConcurrentQueue<WaitEvent> waitEvents=new();
    [ThreadStatic] static string? lane;
    static volatile bool probing;
    static CancellationTokenSource? sampleStop;
    static Thread? sampler;
    static readonly List<(double when,char state,string channel)> samplesOwner=[];
    [DllImport("libc")] static extern int gettid();

    internal readonly struct MarkLane : IDisposable {
        readonly string? previous;
        internal MarkLane(string name){previous=lane;lane=name;}
        public void Dispose()=>lane=previous;
    }
    internal readonly struct WaitTimer : IDisposable {
        readonly string? site;
        readonly double begin;
        internal WaitTimer(string name){site=probing?name:null;begin=site==null?0:Now();}
        public void Dispose(){if(site!=null)SaveWait(site,begin,Now());}
    }
    internal static WaitTimer TransactionTimer(string sql)=>sql is "BEGIN IMMEDIATE" or "COMMIT"?new("sqlite."+sql):default;
    static void SaveWait(string site,double a,double b){
        waitEvents.Enqueue(new(){site=site,role=Environment.CurrentManagedThreadId==owner?"owner":lane??"worker",begin=a,end=b});
    }
    internal readonly struct HeldGate : IDisposable {
        readonly object gate;
        internal HeldGate(object gate,string site){
            this.gate=gate;
            if(Monitor.TryEnter(gate))return;
            using var waiting=new WaitTimer(site);
            Monitor.Enter(gate);
        }
        public void Dispose()=>Monitor.Exit(gate);
    }
    static int WaitControl(){
        var gate=new object();
        using var held=new ManualResetEventSlim();
        using var attempting=new ManualResetEventSlim();
        var peer=new Thread(()=>{
            lock(gate){held.Set();attempting.Wait();Thread.Sleep(40);}
        });
        peer.Start();held.Wait();
        StartSampling();attempting.Set();
        using(new HeldGate(gate,"controlled-monitor")) { }
        peer.Join();
        Console.WriteLine(System.Text.Json.JsonSerializer.Serialize(WaitReport()));
        return 0;
    }

    static void StartSampling(){
        if(Environment.GetEnvironmentVariable("FIT_WAIT_PROBE")!="1")return;
        int tid=gettid();var path=$"/proc/self/task/{tid}/";
        sampleStop=new();var token=sampleStop.Token;
        sampler=new Thread(()=>{
            using var stateFile=File.OpenHandle(path+"stat");
            using var channelFile=File.OpenHandle(path+"wchan");
            byte[] buf=new byte[1024];var channels=new Dictionary<string,string>();
            while(!token.IsCancellationRequested){
                int count=RandomAccess.Read(stateFile,buf,0),i=Array.LastIndexOf(buf,(byte)')',count-1,count);
                char state=i>=0?(char)buf[i+2]:'?';
                string channel="";
                if(state!='R'){
                    count=RandomAccess.Read(channelFile,buf,0);
                    var key=System.Text.Encoding.ASCII.GetString(buf,0,count).Trim();
                    if(!channels.TryGetValue(key,out channel))channels.Add(channel=key,key);
                }
                samplesOwner.Add((Now(),state,channel!));
                Thread.Sleep(2);
            }
        }){IsBackground=true,Name="Fit diagnostic sampler"};
        probing=true;sampler.Start();
    }
    static object? WaitReport(){
        if(!probing)return null;
        probing=false;sampleStop!.Cancel();sampler!.Join();
        var all=waitEvents.ToArray();
        var groups=all.GroupBy(x=>(x.role,x.site)).Select(g=>new{g.Key.role,g.Key.site,
            count=g.Count(),wallMs=g.Sum(x=>x.end-x.begin),maxMs=g.Max(x=>x.end-x.begin)}).ToArray();
        return new{groups,events=all.Where(x=>x.end-x.begin>=.02).Select(x=>new{x.site,x.role,b=x.begin-start,e=x.end-start}),
            samples=samplesOwner.Select(x=>new{t=x.when-start,x.state,x.channel})};
    }
}
