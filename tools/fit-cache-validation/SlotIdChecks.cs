// Compatibility for the public on-disk slot key. This runs after all measured frames.
using System.Buffers;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using RatkinFacePlaybackTest.ClothingCache;

internal static class SlotIdChecks {
    internal static int Run(){
        var text=new List<string?>{null,"","ordinary","A\nB\t\r\0","\"\\<>&+'","中文","🧶",
            "\uD800","q\uDC00r","\u0001\u001f\u007f","\u2028\u2029",new('x',8193)};
        var random=new Random(7612);
        for(int i=0;i<96;i++){
            var value=new StringBuilder();
            for(int j=0;j<i;j++)value.Append((char)random.Next(65536));
            text.Add(value.ToString());
        }
        var slots=new List<FitSlot>();
        for(int i=0;i<text.Count;i++)
            slots.Add(new(new(text[i]!,text[(i+1)%text.Count]!),text[(i+2)%text.Count]!,
                text[(i+3)%text.Count]!,new[]{int.MinValue,-1,0,int.MaxValue}[i%4]));
        // Exercise every ASCII code unit in each public string field separately
        // (including newlines outside and inside the ordered-list field).
        for(int i=0;i<128;i++){
            string sample="A_"+(char)i+"-0";
            slots.Add(new(new(sample,"Layer.2\nA_1"),"A_1","standing",int.MinValue));
            slots.Add(new(new("Shape_0",sample),"A-1","",0));
            slots.Add(new(new("Shape",""),sample,"standing",int.MaxValue));
            slots.Add(new(new("Shape","Layer.2\nA_1"),"A_1",sample,-1));
        }
        for(int i=0;i<slots.Count;i++){
            var slot=slots[i];
            var expected=JsonSerializer.SerializeToUtf8Bytes(slot);
            var buffer=new ArrayBufferWriter<byte>();
            using(var writer=new Utf8JsonWriter(buffer))slot.WriteId(writer);
            var expectedId=Convert.ToHexString(SHA256.HashData(expected));
            var actual=slot.Id;
            if(!buffer.WrittenSpan.SequenceEqual(expected)||actual!=expectedId||!ReferenceEquals(actual,slot.Id))
                throw new InvalidDataException($"Slot ID encoding changed at input {i}");
        }
        return slots.Count;
    }
}
