// Linux-only diagnostic snapshots of the calling thread. Counters have overlapping scopes.
using System;
using System.Diagnostics;
using System.IO;
using System.Runtime;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

internal readonly record struct MixedIoDelta(
    long WallTicks, long CpuNs, long RunnableNs, long BlockReadBytes,
    long PreadCalls, long PreadBytes, long PreadNs, long JitTicks, long GcTicks);

internal readonly record struct MixedIoMeter(
    long WallTicks, long CpuNs, long RunnableNs, long BlockReadBytes,
    FileCallMeter FileCalls, long JitTicks, long GcTicks)
{
    [ThreadStatic] private static SafeFileHandle? scheduleFile;
    [ThreadStatic] private static SafeFileHandle? ioFile;

    [StructLayout(LayoutKind.Sequential)]
    private struct Clock { public long Seconds, Nanoseconds; }

    [DllImport("libc")]
    private static extern int clock_gettime(int clock, out Clock value);

    internal static long ThreadCpuNs()
    {
        const int ThreadCpuClock = 3;
        if (clock_gettime(ThreadCpuClock, out var value) != 0)
            throw new IOException("CLOCK_THREAD_CPUTIME_ID unavailable");
        return value.Seconds * 1_000_000_000L + value.Nanoseconds;
    }

    private static long Counter(ReadOnlySpan<byte> source)
    {
        if (source.IsEmpty || source[0] < '0' || source[0] > '9')
            throw new InvalidDataException("Malformed task counter");
        long value = 0;
        foreach (byte digit in source)
        {
            if (digit < '0' || digit > '9') break;
            value = checked(value * 10 + digit - '0');
        }
        return value;
    }

    internal static MixedIoMeter Now()
    {
        scheduleFile ??= File.OpenHandle("/proc/thread-self/schedstat");
        ioFile ??= File.OpenHandle("/proc/thread-self/io");
        Span<byte> data = stackalloc byte[512];
        var sched = data[..RandomAccess.Read(scheduleFile, data, 0)];
        int split = sched.IndexOf((byte)' ');
        if (split < 0) throw new InvalidDataException("Missing schedstat wait");
        long runnable = Counter(sched[(split + 1)..]);
        var io = data[..RandomAccess.Read(ioFile, data, 0)];
        ReadOnlySpan<byte> name = "\nread_bytes: "u8;
        int start = io.IndexOf(name);
        if (start < 0) throw new InvalidDataException("Missing task read_bytes");
        long bytesRead = Counter(io[(start + name.Length)..]);
        return new MixedIoMeter(Stopwatch.GetTimestamp(), ThreadCpuNs(), runnable, bytesRead,
            FileCallMeter.Now(), JitInfo.GetCompilationTime(true).Ticks, GC.GetTotalPauseDuration().Ticks);
    }

    internal MixedIoDelta Minus(MixedIoMeter start) => new(
        WallTicks - start.WallTicks, CpuNs - start.CpuNs, RunnableNs - start.RunnableNs,
        BlockReadBytes - start.BlockReadBytes, FileCalls.Reads - start.FileCalls.Reads,
        FileCalls.Bytes - start.FileCalls.Bytes, FileCalls.ReadNanos - start.FileCalls.ReadNanos,
        JitTicks - start.JitTicks, GcTicks - start.GcTicks);
}
