// Private fixture binaries are never required. Every output is generated from declared inputs.
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using RatkinFacePlaybackTest.ClothingCache;

internal sealed class CorpusExport {
    readonly string root;
    readonly string rows;
    internal CorpusExport(string root,string group){
        this.root=root;Directory.CreateDirectory(Path.Combine(root,"blobs"));
        rows=Path.Combine(root,group+".jsonl");File.WriteAllText(rows,"");
    }
    internal static string Hash(byte[] bytes)=>Convert.ToHexString(SHA256.HashData(bytes));
    internal static string Hash(string value)=>Hash(Encoding.UTF8.GetBytes(value));
    string Blob(byte[] bytes){
        string name="blobs/"+Hash(bytes)+".bin";
        string file=Path.Combine(root,name);
        if(!File.Exists(file))File.WriteAllBytes(file,bytes);
        return name;
    }
    internal void Add(string group,int fmt,string shape,string[] outfit,int index,string pose,string profile,
        FitReceipt receipt,OutfitKey[] history,string key,byte[] source,byte[] result,byte[] body){
        if(source.Length!=result.Length||source.Length%24!=0)throw new InvalidDataException("Geometry dimensions");
        int n=source.Length/24,changed=0,changedNormals=0;
        for(int v=0;v<n;v++){
            if(!source.AsSpan(12*v,12).SequenceEqual(result.AsSpan(12*v,12)))changed++;
            if(!source.AsSpan(12*(n+v),12).SequenceEqual(result.AsSpan(12*(n+v),12)))changedNormals++;
        }
        string id=receipt.Slot.Id;
        var row=new{id,shape,outfit,target=outfit[index],index,layer=index,pose,context=receipt.Slot.Context,format=fmt,
            vertices=n,source=Blob(source),result=Blob(result),body=Blob(body),key,slotId=id,signature=receipt.Signature,
            history,changedVertices=changed,changedNormals,profile,group};
        File.AppendAllText(rows,JsonSerializer.Serialize(row)+"\n");
    }
}
