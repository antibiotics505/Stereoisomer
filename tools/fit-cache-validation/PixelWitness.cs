// QA overlay only. Storage happens on a background thread chosen by this observer.
using System.Collections.Concurrent;
using System.Diagnostics;
using System.Globalization;
using System.Runtime.CompilerServices;
using System.Text;
using System.Threading;

namespace RatkinFacePlaybackTest;
internal static class PixelWitness {
    sealed class Session {internal long Id;}
    static readonly ConditionalWeakTable<object,Session> sessions=new();
    static long nextGame,nextRequest,nextEvent,nextBeat;
    internal static void Observe(int actor){
        long now=Stopwatch.GetTimestamp();long prior=Interlocked.Read(ref nextBeat);
        if(now<prior||Interlocked.CompareExchange(ref nextBeat,now+Stopwatch.Frequency/4,prior)!=prior)return;
        Record("watermark",0,0,actor,0,0,System.Array.Empty<int>());
    }
    static readonly string path=System.Environment.GetEnvironmentVariable("FIT_PIXEL_WITNESS");
    static readonly int pid=string.IsNullOrWhiteSpace(path)?0:Process.GetCurrentProcess().Id;
    static readonly ConcurrentQueue<string> pending=new();
    static int queued,invalid;
    static readonly AutoResetEvent wake=new(false);
    static int writer;
    internal static bool Enabled=>!string.IsNullOrWhiteSpace(path)&&Volatile.Read(ref invalid)==0;
    internal static long Request(object game,int actor,long epoch,long wear,int[] itemIds){
        if(game==null)return 0;
        long id=Interlocked.Increment(ref nextRequest);
        long session=sessions.GetValue(game,_=>new Session{Id=Interlocked.Increment(ref nextGame)}).Id;
        Record("request",id,session,actor,epoch,wear,itemIds);return id;
    }
    internal static void Ready(long id,object game,int actor,long epoch,long wear,int[] itemIds){
        if(id==0||game==null)return;
        long session=sessions.GetValue(game,_=>new Session{Id=Interlocked.Increment(ref nextGame)}).Id;
        Record("ready",id,session,actor,epoch,wear,itemIds);
    }
    static void Record(string state,long draft,long session,int actor,long epoch,long wear,int[] items){
        long qpc=Stopwatch.GetTimestamp();
        if(Interlocked.CompareExchange(ref writer,1,0)==0){
            var thread=new Thread(Drain){IsBackground=true,Name="Apparel visibility QA"};thread.Start();
        }
        // Stop the QA trace on overload. Never block the render owner or accept a partial witness.
        if(Interlocked.Increment(ref queued)>4096){
            Interlocked.Decrement(ref queued);Volatile.Write(ref invalid,1);wake.Set();return;
        }
        pending.Enqueue(string.Join("\t",new[]{state,Interlocked.Increment(ref nextEvent).ToString(CultureInfo.InvariantCulture),pid.ToString(CultureInfo.InvariantCulture),qpc.ToString(CultureInfo.InvariantCulture),Stopwatch.Frequency.ToString(CultureInfo.InvariantCulture),
            draft.ToString(CultureInfo.InvariantCulture),session.ToString(CultureInfo.InvariantCulture),actor.ToString(CultureInfo.InvariantCulture),
            epoch.ToString(CultureInfo.InvariantCulture),wear.ToString(CultureInfo.InvariantCulture),string.Join(",",items)}));wake.Set();
    }
    static void Drain(){
        try{
            using var stream=new System.IO.FileStream(path,System.IO.FileMode.CreateNew,System.IO.FileAccess.Write,System.IO.FileShare.Read);
            using var lines=new System.IO.StreamWriter(stream,new UTF8Encoding(false));
            lines.WriteLine("state\tseq\tpid\tqpc\tfrequency\tdraft\tsession\tactor\tepoch\twear\titems");
            for(;;){
                while(pending.TryDequeue(out var row)){Interlocked.Decrement(ref queued);lines.WriteLine(row);}
                if(Volatile.Read(ref invalid)!=0){lines.WriteLine("INVALID: witness backlog exceeded");return;}
                lines.Flush();wake.WaitOne();
            }
        }catch(System.Exception error){Volatile.Write(ref invalid,1);System.Diagnostics.Trace.TraceError("Pixel witness output: "+error.Message);}
    }
}
