// Compiled in the opt-in comparison only; never in the mod. Every synchronous
// stage inherits the fit key from its worker/owner entry. Keys cross thread boundaries
// only from the same immutable production SheetInput, not from stopwatch proximity.
using System.Collections.Concurrent;
using System.Runtime;

internal static partial class FramePerf {
    sealed class PathNode {
        public int Sequence,Thread;
        public string Key="",Name="";
        public PathNode? Parent;
        public double Start,End,CpuStart,CpuEnd,JitStart,JitEnd;
    }
    internal readonly struct PathScope:IDisposable {
        readonly PathNode? node;
        internal PathScope(string name,string? key){
            node=null;
            var parent=pathParent;
            key??=parent?.Key;
            if(key==null||Volatile.Read(ref pathDone)!=0)return;
            node=new(){Sequence=Interlocked.Increment(ref pathSequence),Parent=parent,Key=key,Name=name,
                Thread=Environment.CurrentManagedThreadId,CpuStart=ThreadCpuMs(),JitStart=JitInfo.GetCompilationTime(true).TotalMilliseconds};
            pathParent=node;node.Start=Now();
        }
        public void Dispose(){
            var n=node;if(n==null)return;
            n.End=Now();n.CpuEnd=ThreadCpuMs();n.JitEnd=JitInfo.GetCompilationTime(true).TotalMilliseconds;
            pathParent=n.Parent;pathNodes.Enqueue(n);
        }
    }
    [ThreadStatic] static PathNode? pathParent;
    static int pathSequence,pathDone;
    static readonly ConcurrentQueue<PathNode> pathNodes=new();
    static readonly ConcurrentQueue<(string key,string reason)> readIssues=new();
    internal static void ReadIssue(string key,string reason)=>readIssues.Enqueue((key,reason));
    internal static PathScope PathStage(string name,string? key=null)=>new(name,key);
    static object DescribeFirstPath(){
        int id=readyIds[0];
        var key=ids.Single(x=>x.Value==id).Key;
        var nodes=pathNodes.Where(n=>n.Key==key).OrderBy(n=>n.Start).ToArray();
        var children=nodes.Where(n=>n.Parent!=null).ToLookup(n=>n.Parent!.Sequence);
        var spans=nodes.Select(n=>{
            double duration=n.End-n.Start;
            var nested=children[n.Sequence];
            return new{n.Sequence,n.Name,parent=n.Parent?.Sequence,thread=n.Thread,owner=n.Thread==owner,
                startMs=n.Start-start,endMs=n.End-start,inclusiveMs=duration,
                exclusiveMs=Math.Max(0,duration-nested.Sum(x=>x.End-x.Start)),
                threadCpuMs=n.CpuStart<0?(double?)null:n.CpuEnd-n.CpuStart,
                threadJitMs=n.JitEnd-n.JitStart};
        }).ToArray();
        return new{id,key,firstOfferedMs=offered[id]-start,consumedMs=firstMs,firstFrame,
            readIssues=readIssues.Select(i=>new{i.key,id=ids.GetValueOrDefault(i.key,-1),i.reason}).ToArray(),
            installedMs=offered[id]-start+installedMs[installedIds.IndexOf(id)],spans};
    }
}
