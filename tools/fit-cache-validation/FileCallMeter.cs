// The optional Linux VFS trace counts actual calls only for the measured inode.
using System.Runtime.InteropServices;

[StructLayout(LayoutKind.Sequential)]
internal struct FileCallMeter {
    public long Reads, Bytes, ReadNanos, Writes, WrittenBytes, WriteNanos, Syncs, SyncNanos;
    [DllImport("fitfilecalls",EntryPoint="fit_file_calls")] static extern void Snapshot(out FileCallMeter meter);
    internal static FileCallMeter Now(){Snapshot(out var result);return result;}
    internal readonly object Since(FileCallMeter prior)=>new {preadCalls=Reads-prior.Reads,
        preadBytes=Bytes-prior.Bytes,preadWallMs=(ReadNanos-prior.ReadNanos)/1e6,pwriteCalls=Writes-prior.Writes,
        pwriteBytes=WrittenBytes-prior.WrittenBytes,pwriteWallMs=(WriteNanos-prior.WriteNanos)/1e6,
        syncCalls=Syncs-prior.Syncs,syncWallMs=(SyncNanos-prior.SyncNanos)/1e6};
}
