using System;
using System.Diagnostics;
using System.Diagnostics.Tracing;

namespace SharedFigureRuntime.Diagnostics;

// Used only in the explicitly generated instrumentation build. Collection is
// external; the game thread does not open files or synchronously flush a log.
[EventSource(Name="Stereoisomer-ApparelFit")]
public sealed class FitTraceSource : EventSource {
    static readonly FitTraceSource source=new();

    public readonly struct Scope : IDisposable {
        readonly string stage, key;
        readonly int actor;
        readonly long start;

        internal Scope(string stage,string key,int actor) {
            this.stage=stage;this.key=key;this.actor=actor;
            start=Stopwatch.GetTimestamp();
        }

        public void Dispose() {
            if(start!=0)source.Measured(stage,key,actor,start,Stopwatch.GetTimestamp(),Stopwatch.Frequency);
        }
    }

    [NonEvent]
    public static Scope Measure(string stage,string key="",int actor=-1) =>
        source.IsEnabled()?new Scope(stage,key,actor):default;

    [NonEvent]
    public static void Mark(string stage,int actor,string key="") {
        if (!source.IsEnabled()) return;
        long now=Stopwatch.GetTimestamp();
        source.Measured(stage,key,actor,now,now,Stopwatch.Frequency);
    }

    [Event(1,Level=EventLevel.Informational)]
    public void Measured(string stage,string key,int actor,long startTicks,long endTicks,long tickFrequency) =>
        WriteEvent(1,stage,key,actor,startTicks,endTicks,tickFrequency);
}
