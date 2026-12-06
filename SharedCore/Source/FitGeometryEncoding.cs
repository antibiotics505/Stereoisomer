#nullable enable
using System.Buffers.Binary;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Runtime.CompilerServices;

namespace SharedFigureRuntime.Contracts;

public static partial class FitPayloadCodecV2 {
    /// <summary>Pack geometry without an object catalogue. Both current and earlier packet representations
    /// decode through Unpack. The original Pack method retains its canonical wire format.</summary>
    public static (byte[] Data,byte[]? Basis) PackGeometry(byte[] payload,byte[]? source) {
        var variants = GeometryPackets.Create(payload,source);
        var (data,basis) = variants.Choose();
        return (data.Bytes,basis?.Bytes);
    }

    internal sealed class Packet(byte[] bytes,byte[]? digest=null) {
        internal readonly byte[] Bytes = bytes;
        internal readonly byte[] Hash = digest ?? SHA256.HashData(bytes);
        internal long AddedBytes(HashSet<Packet>? stored) => stored?.Contains(this) == true ? 0 : Bytes.LongLength;
    }

    // Independently interchangeable encodings of the same absolute, residual or source stream.
    // Keep the original packet when an older installation already stores it.
    internal readonly record struct Versions(Packet Original,Packet Compact) {
        internal Packet Best => BestFor(null);
        internal Packet BestFor(HashSet<Packet>? stored) =>
            Original.AddedBytes(stored) < Compact.AddedBytes(stored) ? Original : Compact;
        internal Packet? Matching(byte[]? digest) =>
            Original.Hash.AsSpan().SequenceEqual(digest) ? Original :
            Compact.Hash.AsSpan().SequenceEqual(digest) ? Compact : null;
    }

    // The snapshot producer can consent to equivalent standard Brotli packets. Cache only
    // immutable alternative bytes, never database membership. Recheck the caller-owned key.
    sealed record CachedHistory(byte[] OriginalHash,byte[]? Smaller,byte[]? SmallerHash);
    static readonly ConditionalWeakTable<byte[],CachedHistory> historyPackets = new();

    internal static Versions? HistoryVersions(byte[]? bytes,bool compact) {
        if (bytes == null) return null;
        var original = new Packet(bytes);
        if (!compact || bytes.Length < 32) return new(original,original);
        if (!historyPackets.TryGetValue(bytes,out var cached) ||
                !cached.OriginalHash.AsSpan().SequenceEqual(original.Hash)) {
            cached = CompactHistory(original);
            historyPackets.AddOrUpdate(bytes,cached);
        }
        var alternative = cached.Smaller == null ? original : new Packet(cached.Smaller,cached.SmallerHash);
        return new(original,alternative);
    }

    static CachedHistory CompactHistory(Packet original) {
        byte[] packet = original.Bytes;
        if (packet[0] <= Brotli) {
            try {
                byte[] raw = Decode(packet);
                byte[] candidate = new byte[packet.Length-1];
                if (BrotliEncoder.TryCompress(raw,candidate.AsSpan(Header),out int stored,5,20)
                        && stored < raw.Length) {
                    candidate[0] = Brotli;
                    BinaryPrimitives.WriteInt32LittleEndian(candidate.AsSpan(1),raw.Length);
                    Array.Resize(ref candidate,Header+stored);
                    return new(original.Hash,candidate,SHA256.HashData(candidate));
                }
            } catch (InvalidDataException) {
                // History is provider-owned. Preserve a non-standard packet verbatim.
            }
        }
        return new(original.Hash,null,null);
    }

    internal sealed record GeometryPackets(Versions? Absolute,Versions? Residual,Versions? Source) {
        // Present only on a database's weak last-geometry entry. Both arrays are owned snapshots.
        internal byte[]? Input { get; init; }
        internal byte[]? InputSource { get; init; }

        internal static GeometryPackets Create(byte[] payload,byte[]? source,Versions? encodedSource=null) {
            ArgumentNullException.ThrowIfNull(payload);
            if (source == null || source.Length == 0) return new(EncodeVersions(payload,0),null,null);
            if (source.Length > payload.Length) throw new ArgumentException("Source exceeds fit length.",nameof(source));
            int prefix = payload.Length - source.Length;
            var tail = payload.AsSpan(prefix);
            var bases = encodedSource ?? EncodeVersions(source,0);
            if (tail.SequenceEqual(source)) {
                // A legacy import may have stored the full, source-free geometry at this slot.
                // For a bare coordinate stream the absolute and the source are the same packet.
                var full = prefix == 0 ? bases : EncodeVersions(payload,0);
                return new(full,EncodeVersions(payload.AsSpan(0,prefix),SharedTail),bases);
            }

            var absolute = EncodeVersions(payload,0);
            byte[] residual = (byte[])payload.Clone();
            Xor(residual.AsSpan(prefix),source);
            var old = new Packet(Encode(residual,XorTail));
            // Very sparse XORs compress to a few bytes without another pass through Brotli.
            if (old.Bytes.Length < residual.Length / 64 || source.Length < 256 || (source.Length & 3) != 0)
                return new(absolute,new(old,old),bases);

            var words = residual.AsSpan(prefix);
            for (int i = 0; i < words.Length; i += 4) {
                uint value = BinaryPrimitives.ReadUInt32LittleEndian(tail[i..]);
                uint original = BinaryPrimitives.ReadUInt32LittleEndian(source.AsSpan(i));
                int difference = unchecked((int)(value - original));
                uint zigzag = unchecked((uint)((difference << 1) ^ (difference >> 31)));
                BinaryPrimitives.WriteUInt32LittleEndian(words[i..],zigzag);
            }
            var compact = LanePacket(residual,WordDelta,old);
            return new(absolute,new(old,compact),bases);
        }

        internal (Packet Data,Packet? Basis) Choose(byte[]? currentData = null,byte[]? currentBasis = null,HashSet<Packet>? stored = null) {
            // Replaying a live key must keep its verified encoding even when another slot
            // has since interned a different representation of exactly the same bytes.
            if (currentData != null) {
                if (currentBasis == null && Absolute?.Matching(currentData) is { } exact)
                    return (exact,null);
                if (Residual?.Matching(currentData) is { } delta && Source?.Matching(currentBasis) is { } original)
                    return (delta,original);
            }
            var basis = Source?.BestFor(stored);
            var residual = Residual?.BestFor(stored);
            var absolute = Absolute?.BestFor(stored);
            if (absolute == null) return (residual!,basis);
            if (residual == null) return (absolute,null);
            // Charge a supplied source across two prospective distinct fits. An already-interned
            // object costs nothing. Dense one-offs with a costly source use the absolute form.
            if (2 * absolute.AddedBytes(stored) <= 2 * residual.AddedBytes(stored) + basis!.AddedBytes(stored))
                return (absolute,null);
            return (residual,basis);
        }

        const string ExactHashes = " WHERE hash IN (?1,?2,?3,?4,?5,?6,?7,?8)";
        const string FindFull = "SELECT hash FROM objects" + ExactHashes;
        // SQLite expression indexes require the indexed width as a SQL literal.
        static readonly string FindPrefix4 = MembershipQuery(4);
        static readonly string FindPrefix8 = MembershipQuery(8);
        static string MembershipQuery(int width) {
            var keys = Enumerable.Range(1,8).Select(i => $"substr(?{i},1,{width})");
            return "SELECT hash FROM objects INDEXED BY object_prefix" + ExactHashes +
                $" AND substr(hash,1,{width}) IN (" + string.Join(",",keys) + ")";
        }

        internal HashSet<Packet> FindStored(FitSqlite db,Versions? history) {
            var stored = new HashSet<Packet>();
            Packet?[] candidates = [Absolute?.Original,Absolute?.Compact,Residual?.Original,
                Residual?.Compact,Source?.Original,Source?.Compact,history?.Original,history?.Compact];
            using var find = db.Prepare(db.Schema switch {
                4 or 5 => FindPrefix4,
                3 => FindPrefix8,
                _ => FindFull
            });
            for (int i = 0; i < candidates.Length; i++) find.Bind(i+1,candidates[i]?.Hash);
            while (find.Next()) {
                var hash = find.Blob(0);
                foreach (var packet in candidates)
                    if (packet != null && packet.Hash.AsSpan().SequenceEqual(hash)) stored.Add(packet);
            }
            return stored;
        }
    }

    static Versions EncodeVersions(ReadOnlySpan<byte> bytes,byte transform) {
        var original = new Packet(Encode(bytes,transform));
        var compact = bytes.Length < 256 || original.Bytes.Length < bytes.Length / 64
            ? original : LanePacket(bytes,transform,original);
        return new(original,compact);
    }

    // Compress similar IEEE-754 byte positions together. The mapping is a reversible
    // permutation for any length, including arbitrary wire headers before XYZ vectors.
    static Packet LanePacket(ReadOnlySpan<byte> value,byte transform,Packet fallback) {
        int limit = fallback.Bytes.Length - Header - 1;
        if (limit <= 0) return fallback;
        byte[] planes = Transpose(value,restore:false);
        byte[] packet = new byte[Header + limit];
        if (!BrotliEncoder.TryCompress(planes,packet.AsSpan(Header),out int stored,3,20)) return fallback;
        packet[0] = (byte)(transform | Lanes | Brotli);
        BinaryPrimitives.WriteInt32LittleEndian(packet.AsSpan(1),value.Length);
        Array.Resize(ref packet,Header + stored);
        return new(packet);
    }

    static byte[] Transpose(ReadOnlySpan<byte> bytes,bool restore) {
        byte[] result = new byte[bytes.Length];
        int cursor = 0;
        for (int lane = 0; lane < 12; lane++) {
            // Work in complete blocks plus at most one final byte. The inner index stays
            // within an array even near Array.MaxLength.
            var remaining = bytes.Length - lane;
            if (remaining <= 0) break;
            int count = 1 + (remaining-1)/12;
            if (restore) for (int n = 0; n < count; n++) result[lane + n*12] = bytes[cursor++];
            else for (int n = 0; n < count; n++) result[cursor++] = bytes[lane + n*12];
        }
        return result;
    }

    static void RestoreWords(Span<byte> words,ReadOnlySpan<byte> source) {
        if ((source.Length & 3) != 0) throw new InvalidDataException("Unaligned fit word delta.");
        for (int i = 0; i < words.Length; i += 4) {
            uint zigzag = BinaryPrimitives.ReadUInt32LittleEndian(words[i..]);
            uint delta = (zigzag >> 1) ^ unchecked(0u - (zigzag & 1));
            uint original = BinaryPrimitives.ReadUInt32LittleEndian(source[i..]);
            BinaryPrimitives.WriteUInt32LittleEndian(words[i..],unchecked(original + delta));
        }
    }
}
