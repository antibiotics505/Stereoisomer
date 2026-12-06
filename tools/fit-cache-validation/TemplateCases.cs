using System.Security.Cryptography;
using System.Text;
using SharedFigureRuntime.Contracts;

internal static class TemplateCases {
    static string Hash(string value) => Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(value)));
    static string Slot(int i) => Hash("slot-"+i);
    static string Key(int i) => Hash("key-"+i);
    static byte[] Body(int i) => [(byte)i,0,255,0];
    static byte[] Prefix() => Enumerable.Range(0,48).Select(i=>(byte)((i*232)%255)).ToArray();
    static byte[] Receipt(int i) => [..Prefix(),(byte)i,0,255];
    static void Need(bool value,string why) { if(!value) throw new InvalidDataException(why); }
    static void Write(FitCacheDatabaseV2 db,int slot,int key,byte[]? receipt) =>
        db.WriteWithHistory(Slot(slot),Key(key),391,0,Body(slot),receipt,null,Body(slot+1),CancellationToken.None);
    static void Check(FitCacheDatabaseV2 db,int slot,int key,byte[]? receipt) {
        Need(db.Read(Slot(slot),Key(key),391,0)?.SequenceEqual(Body(slot))==true,"geometry");
        var rows=db.ReceiptsWithHistory(0,null,200);
        var match=rows.Where(r=>r.Id==Slot(slot)).ToArray();
        if(receipt==null) Need(match.Length==0,"null receipt");
        else Need(match.Length==1 && match[0].Receipt.SequenceEqual(receipt) && match[0].History!.SequenceEqual(Body(slot+1)),"receipt history");
        Need(db.Read(Slot(slot),Key(key+100),391,0)==null,"full-key mismatch");
    }
    static void Main(string[] args) {
        string mode=args[0];var db=new FitCacheDatabaseV2(args[1]);
        if(mode=="seed" || mode=="read") {
            for(int i=0;i<16;i++) {
                if(mode=="seed") Write(db,i,i/8,Receipt(i));
                Check(db,i,i/8,Receipt(i));
            }
        } else if(mode=="mutate") {
            Write(db,16,0,Receipt(99));Check(db,16,0,Receipt(99));
            Write(db,17,0,null);Check(db,17,0,null);
            Write(db,18,0,[]);Check(db,18,0,[]);
            Write(db,19,0,[255,0,255]);Check(db,19,0,[255,0,255]);
            Write(db,20,2,Receipt(99));Check(db,20,2,Receipt(99));
            using var cancel=new CancellationTokenSource();
            bool cancelled=false;
            try {
                db.WriteWithHistory(Slot(0),Key(2),391,0,Body(0),[1],null,Body(1),cancel.Token,
                    mergeRecent:old=>{cancel.Cancel();return old;});
            } catch(OperationCanceledException) {cancelled=true;}
            Need(cancelled,"cancellation after put");Check(db,0,0,Receipt(0));
            for(int i=0;i<8;i++) Write(db,i,2,Receipt(i));
            Write(db,16,2,Receipt(99));Write(db,17,2,null);
            for(int i=0;i<8;i++) Check(db,i,2,Receipt(i));
            for(int i=8;i<16;i++) Check(db,i,1,Receipt(i));
        } else if(mode=="bad-prefix" || mode=="bad-address") {
            Need(db.Read(Slot(0),Key(0),391,0)==null && db.Read(Slot(0),Key(1),391,0)==null,"bad stamp accepted");
            Need(!db.ReceiptsWithHistory(0,null,100).Any(r=>r.Id==Slot(0)),"bad receipt accepted");
            Check(db,8,1,Receipt(8));
        } else if(mode=="clear") {Need(db.Clear(CancellationToken.None)>0,"clear");}
        else if(mode=="declines") {
            try {_=db.Epoch;} catch(IOException) {Console.WriteLine("ok");return;}
            throw new Exception("Unknown layout accepted");
        } else throw new ArgumentException(mode);
        Console.WriteLine("ok");
    }
}
