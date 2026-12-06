// Optional offline audit. All connections point to an isolated copy of a stopped database.
using System.Buffers.Binary;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using SharedFigureRuntime;
using SharedFigureRuntime.Contracts;
using RatkinFacePlaybackTest.ClothingCache;

namespace RatkinFacePlaybackTest.ClothingCache {
    public sealed partial class FitStore {
        internal static OutfitKey[] AuditFallback(byte[]? bytes){
            if(bytes==null)return [];
            _=JsonSerializer.Deserialize<OutfitKey[]>(bytes)??throw new InvalidDataException("Unreadable fallback history");
            return DecodeRecent(bytes).Take(12).ToArray();
        }
        internal static (FitReceipt Fit,OutfitKey[] Recent) AuditReceipt(string id,byte[] data,byte[]? history,OutfitKey[] fallback){
            var fit=Receipt(id,data)??throw new InvalidDataException("Unrecognized receipt");
            if(history==null)return(fit,fallback);
            var recent=DecodeReceiptHistory(history);
            // The public reader safely discards a bad snapshot. A bit audit must report a damaged
            // snapshot rather than assigning it the same digest as a legitimately empty list.
            if(recent.Length==0&&!FitPayloadCodecV2.Unpack(history,null).AsSpan().SequenceEqual(new byte[]{0}))
                throw new InvalidDataException("Unreadable receipt history");
            return(fit,recent);
        }
    }
}

internal static class InstalledVerify {
    static void Field(IncrementalHash hash,ReadOnlySpan<byte> bytes){
        Span<byte> len=stackalloc byte[4];BinaryPrimitives.WriteInt32LittleEndian(len,bytes.Length);
        hash.AppendData(len);hash.AppendData(bytes);
    }
    static void Number(IncrementalHash hash,int value){
        Span<byte> bytes=stackalloc byte[4];BinaryPrimitives.WriteInt32LittleEndian(bytes,value);hash.AppendData(bytes);
    }
    static string Digest(IncrementalHash hash)=>Convert.ToHexString(hash.GetHashAndReset());

    static IEnumerable<(string Id,byte[] Receipt,byte[]? History)> Receipts(FitCacheDatabaseV2 store,long epoch){
        string? after=null;
        while(true){
            var page=store.ReceiptsWithHistory(epoch,after,128);
            foreach(var row in page)yield return row;
            if(page.Count<128)yield break;
            after=page[^1].Id;
        }
    }

    static object Verify(string directory){
        var store=new FitCacheDatabaseV2(directory);
        using var sql=new FitSqlite(Path.Combine(directory,"fits.sqlite3"),false);
        long schema=sql.Scalar("PRAGMA user_version");
        if(sql.Scalar("PRAGMA application_id")!=0x53464954||schema is not (1 or 2 or 3 or 4 or 5))
            throw new InvalidDataException("Unrecognized store");
        long epoch=store.Epoch;
        var recent=store.ReadRecent();
        if(recent==null&&sql.Scalar("SELECT recent IS NOT NULL FROM state WHERE id=1")!=0)
            throw new InvalidDataException("Unreadable fallback history");
        var fallback=FitStore.AuditFallback(recent);
        using var receipts=Receipts(store,epoch).GetEnumerator();
        using var keys=IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        using var bodies=IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        using var identities=IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        using var histories=IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        using var cursor=sql.Prepare(schema==5?
            "SELECT f.addr,CASE WHEN typeof(f.k)='integer' THEN t.k ELSE f.k END,f.fmt,f.receipt IS NOT NULL FROM fits f LEFT JOIN fit_templates t ON f.k=t.id ORDER BY f.addr":
            "SELECT addr,k,fmt,receipt IS NOT NULL FROM fits ORDER BY addr");
        long rows=0,receipted=0,bareKeys=0,legacyHistory=0,bodyBytes=0,panels=0,sheets=0;
        while(cursor.Next()){
            var address=cursor.Blob(0);
            if(address==null||address.Length!=33||address[0]>1)throw new InvalidDataException("Invalid address");
            var storedKey=cursor.Blob(1);
            if(storedKey==null&&address[0]==0)storedKey=address[1..];
            if(storedKey?.Length!=32)throw new InvalidDataException("Invalid key");
            string key=Convert.ToHexString(storedKey);
            string? id=address[0]==1?Convert.ToHexString(address,1,32):null;
            int format=checked((int)cursor.Int(2));
            var data=store.Read(id,key,format,epoch,out var basis)??throw new InvalidDataException("Unverified fit");
            var body=FitPayloadCodecV2.Unpack(data,basis);
            Field(keys,address);Field(keys,storedKey);Number(keys,format);
            Field(bodies,address);Field(bodies,body);
            bool hasReceipt=cursor.Int(3)!=0;
            Field(identities,address);Number(identities,hasReceipt?1:0);
            Field(histories,address);Number(histories,hasReceipt?1:0);
            if(hasReceipt){
                if(!receipts.MoveNext()||id==null||receipts.Current.Id!=id)
                    throw new InvalidDataException("Missing verified receipt");
                var row=receipts.Current;
                var(fit,prior)=FitStore.AuditReceipt(id,row.Receipt,row.History,fallback);
                // The provider verifies that Slot.Id covers shape, ordered defs, target, context and index.
                Field(identities,Convert.FromHexString(fit.Signature));Number(identities,fit.SupportedFormat?1:0);
                Number(histories,prior.Length);
                foreach(var outfit in prior){
                    Field(histories,Encoding.UTF8.GetBytes(outfit.Shape));
                    Field(histories,Encoding.UTF8.GetBytes(outfit.OrderedDefs));
                }
                if(row.History==null)legacyHistory++;
                receipted++;
            }
            rows++;bodyBytes+=body.LongLength;
            if(id==null)bareKeys++;
            if(format==5)panels++;
            if(format==15)sheets++;
        }
        if(receipts.MoveNext())throw new InvalidDataException("Unexpected trailing receipts");
        return new{verified=true,rows,receipted,bareKeys,unreceipted=rows-receipted,legacyHistory,panels,sheets,
            otherFormats=rows-panels-sheets,bodyBytes,keys=Digest(keys),normalizedBodies=Digest(bodies),
            receipts=Digest(identities),orderedRecent=Digest(histories)};
    }

    static int Main(string[] args){
        try{Console.WriteLine(JsonSerializer.Serialize(Verify(args[0])));return 0;}
        catch(Exception){
            // Do not emit individual keys, contents, source paths or identifying exception details.
            Console.WriteLine("{\"verified\":false}");return 1;
        }
    }
}
