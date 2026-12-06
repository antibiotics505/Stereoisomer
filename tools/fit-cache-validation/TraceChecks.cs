using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics.Tracing;
using System.IO;
using System.Linq;
using System.Text.Json;

internal sealed class TraceChecks : EventListener {
    readonly ConcurrentDictionary<string,int> samples = new();
    readonly ConcurrentQueue<string> errors = new();

    protected override void OnEventSourceCreated(EventSource source) {
        if(source.Name=="Stereoisomer-ApparelFit") EnableEvents(source,EventLevel.Informational);
    }

    protected override void OnEventWritten(EventWrittenEventArgs e) {
        if(e.EventName!="Measured" || e.Payload==null || e.Payload.Count!=6 ||
            e.Payload[0] is not string phase || e.Payload[3] is not long start ||
            e.Payload[4] is not long end || e.Payload[5] is not long hz || end<start || hz<=0) {
            errors.Enqueue(e.EventName??"missing");return;
        }
        samples.AddOrUpdate(phase,1,(_,count)=>count+1);
    }

    internal void Save(string path) {
        if(errors.Count>0)throw new InvalidDataException("Invalid diagnostic event: "+string.Join(", ",errors));
        File.WriteAllText(path,JsonSerializer.Serialize(samples.OrderBy(p=>p.Key).ToDictionary(p=>p.Key,p=>p.Value)));
    }
}
