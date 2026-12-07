// Separate diagnostic build. Per-thread Linux bytes and managed allocation deltas.
using Microsoft.Win32.SafeHandles;
using System.Collections.Concurrent;

internal static partial class FramePerf {
    [ThreadStatic] static SafeFileHandle? threadIo;
    static readonly List<long[]> frameIo=new();
    static readonly ConcurrentQueue<object> operationIo=new();
    static IoCount beforeFrame;
    internal readonly record struct IoCount(long BytesRead,long BytesWritten,long ThreadAllocated,long ProcessAllocated) {
        public static IoCount Sample(){
            threadIo??=File.OpenHandle("/proc/thread-self/io");
            Span<byte> buf=stackalloc byte[512];
            int n=RandomAccess.Read(threadIo,buf,0);
            long Count(ReadOnlySpan<byte> text,ReadOnlySpan<byte> label){
                int at=text.IndexOf(label);
                if(at<0)throw new IOException("Missing task IO counter");
                long v=0;
                foreach(byte c in text[(at+label.Length)..]){
                    if(c<(byte)'0'||c>(byte)'9')break;
                    v=checked(v*10+c-(byte)'0');
                }
                return v;
            }
            return new(Count(buf[..n],"read_bytes: "u8),Count(buf[..n],"write_bytes: "u8),
                GC.GetAllocatedBytesForCurrentThread(),GC.GetTotalAllocatedBytes(false));
        }
        public long[] Since(IoCount old)=>new[]{BytesRead-old.BytesRead,BytesWritten-old.BytesWritten,
            ThreadAllocated-old.ThreadAllocated,ProcessAllocated-old.ProcessAllocated};
    }
}
