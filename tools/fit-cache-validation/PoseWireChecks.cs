// Compile only for the standalone wire migration test. It calls the production private
// decoder through the same partial class without changing its visibility in the mod.
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using RatkinFacePlaybackTest.ClothingCache;

namespace RatkinFacePlaybackTest;

static partial class AutomaticClothingFit59 {
    static readonly string[] wireCases={"null"," \t null \r\n","[]","[{\"bone\":\"腰\",\"values\":[1,null,{\"e\":true}]}]","[{bad]"};

    internal static int CheckPoseWires(FitStore store,bool seed){
        for(int i=0;i<wireCases.Length;i++){
            string key=Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes("pose-wire-"+i)));
            using var body=new MemoryStream();
            using(var w=new BinaryWriter(body,Encoding.UTF8,true)){
                w.Write(1);w.Write(key);w.Write(1);w.Write(false);w.Write(.3f);w.Write(1.2f);w.Write(1);
                w.Write(wireCases[i]);foreach(float v in new[]{1f,-0f,2f,-1f,0f,.5f})w.Write(v);
            }
            var raw=body.ToArray();var expected=SHA256.HashData(raw).Concat(raw).ToArray();
            if(seed && !store.WriteSheet(key,store.Epoch,f=>f.SequenceEqual(expected),()=>raw))
                throw new Exception("Pose wire seed failed: "+i);
            var bytes=store.ReadSheet(key,store.Epoch);
            if(bytes==null||!bytes.SequenceEqual(expected))throw new Exception("Stored v15 pose wire changed: "+i);
#if !BASELINE
            var decoded=DecodeSheet(bytes,key,1);
            if(i==4){
                if(decoded!=null)throw new Exception("Invalid pose JSON accepted");
                continue;
            }
            if(decoded==null||decoded.Points.Length!=1||decoded.Points[0].x!=1||
                BitConverter.SingleToInt32Bits(decoded.Points[0].y)!=unchecked((int)0x80000000)||
                decoded.Points[0].z!=2||decoded.Normals[0].x!=-1||decoded.Normals[0].z!=.5f)
                throw new Exception("Pose decoder changed geometry: "+i);
            var previous=JsonSerializer.Deserialize<object[]>(wireCases[i]);
            if(JsonSerializer.Serialize(previous)!=JsonSerializer.Serialize(decoded.Poses))
                throw new Exception("Pose metadata diverged from the previous decoder: "+i);
#endif
        }
        return wireCases.Length;
    }
}
