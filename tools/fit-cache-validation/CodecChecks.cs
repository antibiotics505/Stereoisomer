using System.Buffers.Binary;
using System.IO.Compression;
using SharedFigureRuntime.Contracts;

static class CodecChecks {
    public static void Run() {
        CheckLegacyPackets();
        var geometric=typeof(FitPayloadCodecV2).GetMethod("PackGeometry");
        if (geometric != null) CheckGeometryPackets(geometric.CreateDelegate<GeometryEncoder>());
        var random = new Random(289377);
        foreach (int length in new[] { 0, 1, 255, 8192, 16387, 131119 }) {
            var source = new byte[length];
            random.NextBytes(source);
            byte[] prefix = { 20, 255, 0, 34, 0 };
            foreach (var mode in new[] { "unchanged", "sparse", "independent", "no basis" }) {
                var payload = prefix.Concat(source).ToArray();
                if (mode == "sparse")
                    for (int i = prefix.Length; i < payload.Length; i += 97) payload[i] ^= 8;
                if (mode == "independent") random.NextBytes(payload);
                var packed = FitPayloadCodecV2.Pack(payload, mode == "no basis" ? null : source);
                if (!FitPayloadCodecV2.Unpack(packed.Data, packed.Basis).SequenceEqual(payload))
                    throw new Exception($"Lossless roundtrip failed for {mode}/{length}.");
                if (mode == "sparse" && length >= 8192 && packed.Basis == null)
                    throw new Exception("Sparse shared source was not factored.");
            }
        }

        // Negative zero, subnormal and arbitrary patterns survive with no float conversion.
        byte[] bits = { 0, 0, 0, 128, 1, 0, 0, 0, 255, 255, 127, 127 };
        var identity = FitPayloadCodecV2.Pack(bits, bits);
        if (identity.Basis == null || !FitPayloadCodecV2.Unpack(identity.Data, identity.Basis).SequenceEqual(bits))
            throw new Exception("Lost geometry bits.");
        Reject(identity.Data, null);
        Reject(new byte[4], null);
        Reject(new byte[] { 16, 0, 0, 0, 0 }, null);

        var repeated = FitPayloadCodecV2.Pack(new byte[262144], null).Data;
        Reject(repeated[..^1], null);
        Reject(repeated.Concat(new byte[] { 0 }).ToArray(), null);
        BinaryPrimitives.WriteInt32LittleEndian(repeated.AsSpan(1), int.MaxValue - 128);
        Reject(repeated, null);
    }

    // Literal previous wire contract. Create every absolute/shared/XOR, raw/Brotli
    // combination even when the new writer would choose a different representation.
    static void CheckLegacyPackets() {
        var basis = new byte[8192];
        for (int i=0; i<basis.Length; i++) basis[i]=(byte)(29*i);
        byte[] prefix = Enumerable.Range(0,256).Select(i=>(byte)(i%7)).ToArray();
        var fit = prefix.Concat(basis).ToArray();
        byte[] residual = (byte[])fit.Clone();
        for(int i=0;i<basis.Length;i++) residual[prefix.Length+i]^=basis[i];
        residual[prefix.Length+13]^=0x80;
        var changed=(byte[])fit.Clone();
        changed[prefix.Length+13]^=0x80;
        foreach (bool compress in new[]{false,true}) {
            var absolute=Packet(0,compress,fit);
            if(!FitPayloadCodecV2.Unpack(absolute,null).AsSpan().SequenceEqual(fit))
                throw new Exception("Old absolute packet changed");
            foreach (bool compressBasis in new[]{false,true}) {
                var oldBasis=Packet(0,compressBasis,basis);
                var shared=Packet(2,compress,prefix);
                var xor=Packet(4,compress,residual);
                if(!FitPayloadCodecV2.Unpack(shared,oldBasis).AsSpan().SequenceEqual(fit) ||
                   !FitPayloadCodecV2.Unpack(xor,oldBasis).AsSpan().SequenceEqual(changed))
                    throw new Exception("Old shared/XOR packet changed");
            }
        }
    }

    static byte[] Packet(byte transform, bool compressed, byte[] decoded) {
        using var stream = new MemoryStream();
        stream.WriteByte((byte)(transform | (compressed ? 1 : 0)));
        Span<byte> header = stackalloc byte[4];
        BinaryPrimitives.WriteInt32LittleEndian(header, decoded.Length);
        stream.Write(header);
        if (compressed) {
            using var encoder = new BrotliStream(stream, CompressionLevel.Optimal, leaveOpen:true);
            encoder.Write(decoded);
        } else stream.Write(decoded);
        return stream.ToArray();
    }

    static byte[] Lanes(byte[] bytes) {
        var wire=new byte[bytes.Length];
        int i=0;
        for(int lane=0;lane<12;lane++)
            for(int original=lane;original<bytes.Length;original+=12)
                wire[i++]=bytes[original];
        return wire;
    }

    // Independent inverse-oracle inputs. Include signed zero, subnormal, infinities,
    // NaN with a payload, sign crossings and modular 32-bit wrap without using floats.
    delegate (byte[] Data,byte[]? Basis) GeometryEncoder(byte[] payload,byte[]? basis);

    static void CheckGeometryPackets(GeometryEncoder encode) {
        uint[] inputs={0x80000000,1,0x007fffff,0x7f800000,0xff800000,0x7fc00033,0,0xffffffff};
        uint[] offsets={0,1,0xffffffff,0x7fffffff,0x80000000,0xfffff000,0x38486512,5};
        var basis=new byte[8192];
        var prefix=Enumerable.Range(0,257).Select(i=>(byte)(i%5)).ToArray();
        var expected=new byte[prefix.Length+basis.Length];
        var numeric=(byte[])expected.Clone();
        prefix.CopyTo(expected,0);
        prefix.CopyTo(numeric,0);
        for(int i=0;i<basis.Length/4;i++) {
            uint old=inputs[i%inputs.Length],delta=offsets[i%offsets.Length];
            var bits=unchecked(old+delta);
            // Map the non-negative half of the modular range to evens and the negative half to odds.
            uint code=unchecked(delta<=int.MaxValue ? 2*delta : 2*(~delta)+1);
            BinaryPrimitives.WriteUInt32LittleEndian(basis.AsSpan(4*i),old);
            BinaryPrimitives.WriteUInt32LittleEndian(expected.AsSpan(prefix.Length+4*i),bits);
            BinaryPrimitives.WriteUInt32LittleEndian(numeric.AsSpan(prefix.Length+4*i),code);
        }
        var xored=(byte[])expected.Clone();
        for(int i=0;i<basis.Length;i++)xored[prefix.Length+i]^=basis[i];
        var expectedShared=prefix.Concat(basis).ToArray();
        static void Exact(byte[] wire,byte[]? source,byte[] wanted) {
            if(!FitPayloadCodecV2.Unpack(wire,source).AsSpan().SequenceEqual(wanted))
                throw new Exception($"Geometry wire tag {wire[0]} with basis {source?.FirstOrDefault()} changed bits.");
        }
        byte[][] bases={Packet(0,false,basis),Packet(0,true,basis),Packet(8,true,Lanes(basis))};
        Exact(Packet(8,true,Lanes(expected)),null,expected);
        foreach(var oldBasis in bases) {
            Exact(Packet(10,true,Lanes(prefix)),oldBasis,expectedShared);
            Exact(Packet(12,true,Lanes(xored)),oldBasis,expected);
            foreach(var data in new[]{Packet(16,false,numeric),Packet(16,true,numeric),Packet(24,true,Lanes(numeric))}) {
                Exact(data,oldBasis,expected);
                Reject(data,null);
                Reject(data,Packet(0,false,basis[..^1])); // unaligned source
                Reject(data,Packet(0,false,new byte[basis.Length+260])); // exceeds payload
                Reject(data,Packet(0,false,Array.Empty<byte>()));
                Reject(data,Packet(16,false,basis)); // recursively encoded basis
                Reject(data[..^1],oldBasis);
                Reject(data.Append((byte)0).ToArray(),oldBasis);
                var badLength=(byte[])data.Clone();
                BinaryPrimitives.WriteInt32LittleEndian(badLength.AsSpan(1),int.MaxValue-128);
                Reject(badLength,oldBasis);
            }
        }
        foreach(byte tag in new byte[]{6,8,10,12,18,20,24,0x20,0xff}) {
            var malformed=Packet(tag,false,numeric);
            Reject(malformed,bases[0]);
            Reject(malformed,null);
        }
        foreach(int size in new[]{0,1,2,3,4,11,12,13,255,256,257,8192}) {
            byte[] source=basis[..size];
            foreach(var supplied in new byte[]?[]{null,source})
                foreach(var geometry in new[]{expected.AsSpan(prefix.Length,size).ToArray(),source}) {
                    var payload=prefix.Concat(geometry).ToArray();
                    var packed=encode(payload,supplied);
                    Exact(packed.Data,packed.Basis,payload);
                }
        }
        Console.WriteLine("Literal old/new geometry packets, modular word extremes, lane tails and malformed packet rejection passed");
    }

    static void Reject(byte[] data, byte[]? basis) {
        try { FitPayloadCodecV2.Unpack(data, basis); }
        catch (InvalidDataException) { return; }
        throw new Exception("Invalid packet accepted.");
    }
}
