#nullable enable
using System.Buffers;
using System.Buffers.Binary;
using System.IO.Compression;

namespace SharedFigureRuntime.Contracts;

/// <summary>Lossless fit payloads with an optional shared, independently decodable source suffix.</summary>
public static partial class FitPayloadCodecV2 {
    // A one-byte representation tag, a little-endian decoded byte count, then raw or Brotli bytes.
    // The two layers are independent: basis packets are ordinary absolute packets.
    const byte Brotli = 1, SharedTail = 2, XorTail = 4, Lanes = 8, WordDelta = 16;
    const int Header = 5;

    public static (byte[] Data, byte[]? Basis) Pack(byte[] payload, byte[]? basis) {
        ArgumentNullException.ThrowIfNull(payload);
        if (basis == null || basis.Length == 0) return (Encode(payload, 0), null);
        if (basis.Length > payload.Length) throw new ArgumentException("Basis exceeds payload length.", nameof(basis));

        int prefix = payload.Length - basis.Length;
        if (payload.AsSpan(prefix).SequenceEqual(basis)) {
            // Positions and normals are identical, including every float's sign bit.
            return (Encode(payload.AsSpan(0, prefix), SharedTail), Encode(basis, 0));
        }

        byte[] absolute = Encode(payload, 0);
        byte[] residual = (byte[])payload.Clone();
        Xor(residual.AsSpan(prefix), basis);
        byte[] delta = Encode(residual, XorTail);
        // Allow for the extra digest in each referencing row. One-off sources may still cost
        // more; frequently reused sources are stored once and measured separately.
        return (long)delta.Length + 32 < absolute.Length
            ? (delta, Encode(basis, 0))
            : (absolute, null);
    }

    public static byte[] Unpack(byte[] data, byte[]? basis) {
        ArgumentNullException.ThrowIfNull(data);
        if (data.Length < Header) throw new InvalidDataException("Truncated fit payload.");
        int transform = data[0] & ~(Brotli | Lanes);
        if (transform == 0 && basis == null) return Decode(data);
        if ((transform is not (SharedTail or XorTail or WordDelta)) || basis == null ||
            basis.Length < Header || (basis[0] & ~(Lanes | Brotli)) != 0)
            throw new InvalidDataException("Invalid fit basis.");
        var source = Decode(basis);
        var result = Decode(data);
        if (source.Length == 0) throw new InvalidDataException("Empty fit basis.");
        if (transform == SharedTail) {
            if ((long)source.Length + result.Length > Array.MaxLength) throw new InvalidDataException("Invalid fit length.");
            int prefix = result.Length;
            Array.Resize(ref result, prefix + source.Length);
            source.CopyTo(result, prefix);
        } else {
            if (source.Length > result.Length) throw new InvalidDataException("Mismatched fit basis.");
            var tail = result.AsSpan(result.Length - source.Length);
            if (transform == WordDelta) RestoreWords(tail,source);
            else Xor(tail,source);
        }
        return result;
    }

    static void Xor(Span<byte> target, ReadOnlySpan<byte> basis) {
        for (int i = 0; i < target.Length; i++) target[i] ^= basis[i];
    }

    static byte[] Encode(ReadOnlySpan<byte> value, byte transform) {
        // Stop compressing once it would exceed the raw representation.
        byte[] packet = new byte[checked(Header + value.Length)];
        packet[0] = transform;
        BinaryPrimitives.WriteInt32LittleEndian(packet.AsSpan(1), value.Length);
        if (value.Length > 1 && BrotliEncoder.TryCompress(value, packet.AsSpan(Header, value.Length - 1),
                out int stored, quality: 3, window: 20)) {
            packet[0] |= Brotli;
            Array.Resize(ref packet, Header + stored);
        } else {
            value.CopyTo(packet.AsSpan(Header));
        }
        return packet;
    }

    static byte[] Decode(byte[] packet) {
        if ((packet[0] & Lanes) == 0) return DecodeBytes(packet);
        if ((packet[0] & Brotli) == 0) throw new InvalidDataException("Uncompressed byte lanes.");
        return Transpose(DecodeBytes(packet),restore:true);
    }

    static byte[] DecodeBytes(byte[] packet) {
        int length = BinaryPrimitives.ReadInt32LittleEndian(packet.AsSpan(1));
        if (length < 0 || length > Array.MaxLength) throw new InvalidDataException("Invalid fit byte count.");
        var body = packet.AsSpan(Header);
        if ((packet[0] & Brotli) == 0) {
            if (length != body.Length) throw new InvalidDataException("Invalid raw fit length.");
            return body.ToArray();
        }
        if (length <= body.Length || body.IsEmpty) throw new InvalidDataException("Invalid compressed fit length.");
        if (length <= 65536 || length <= 8L * body.Length) {
            byte[] decoded = new byte[length];
            using var fast = new BrotliDecoder();
            if (fast.Decompress(body, decoded, out int read, out int written) != OperationStatus.Done ||
                read != body.Length || written != length) throw new InvalidDataException("Invalid fit payload.");
            return decoded;
        }
        using var decoder = new BrotliDecoder();
        // Count the actual output first. A damaged length must never trigger an unbounded allocation.
        Span<byte> scratch = stackalloc byte[8192];
        int consumed = 0, produced = 0;
        OperationStatus status;
        do {
            status = decoder.Decompress(body[consumed..], scratch, out int read, out int written);
            consumed += read;
            if (written > length - produced) throw new InvalidDataException("Oversized fit payload.");
            produced += written;
        } while (status == OperationStatus.DestinationTooSmall);
        if (status != OperationStatus.Done || produced != length || consumed != body.Length)
            throw new InvalidDataException("Invalid compressed fit payload.");

        byte[] result = new byte[length];
        if (!BrotliDecoder.TryDecompress(body, result, out int actual) || actual != length)
            throw new InvalidDataException("Invalid fit payload.");
        return result;
    }
}
