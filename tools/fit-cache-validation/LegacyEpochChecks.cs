using System.Collections.Immutable;
using System.Numerics;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using RatkinFacePlaybackTest.ClothingCache;

internal static class LegacyEpochChecks {
    static string Hash(string value) => Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(value)));
    static int Main(string[] args) {
        string mode=args[0];
        var store=new FitStore(args[1],args[2]);
        var slot=new FitSlot(OutfitKey.Of("shape",["inner","outer0"]),"outer0","standing",1);
        var sentinel=new FitReceipt(new(OutfitKey.Of("new-shape",["other"]),"other","standing"),Hash("sig"));
        string key=Hash("new-key");
        object report;
        switch(mode) {
            case "target":
                report=new {hit=store.Read(Hash("key/0/0"),16,store.Epoch,slot)!=null,store.Commits};
                break;
            case "menu":
                try{
                    var receipts=store.ReadReceipts();
                    report=new {rows=receipts.Count,seen=store.ReadRecent().Count,store.MigrationComplete};
                }catch(UnauthorizedAccessException e){report=new {menuException=e.GetType().Name};}
                break;
            case "background":
                var job=store.StartMigration();
                if(!SpinWait.SpinUntil(()=>job.IsCompleted||Interlocked.Read(ref store.Failures)>0,TimeSpan.FromSeconds(10)))
                    throw new TimeoutException("Automatic migration neither finished nor entered retry");
                store.PauseMigration();
                if(!job.Wait(TimeSpan.FromSeconds(5)))throw new TimeoutException("Pause did not finish");
                report=new {store.MigrationComplete,store.Commits,store.Failures};
                break;
            case "live":
                store.Remember(sentinel.Slot.Outfit);
                var vertices=ImmutableArray.Create(Vector3.One);
                bool saved=store.Write(key,new FitOutput(true,vertices,vertices),1,store.Epoch,default,sentinel);
                bool hit=store.Read(key,1,store.Epoch,sentinel.Slot)?.Positions.SequenceEqual(vertices)==true;
                var receipt=store.ReadReceipts().SingleOrDefault(r=>r.Slot==sentinel.Slot);
                report=new {saved,hit,ordered=receipt?.Recent.SequenceEqual([sentinel.Slot.Outfit]),
                    menu=store.ReadRecent().Contains(sentinel.Slot.Outfit),store.Commits};
                break;
            case "final-metadata":
                // Pause after the last empty batch yields and before its final locked cleanup.
                var groups=typeof(FitStore).GetMethod("ImportGroups",BindingFlags.Instance|BindingFlags.NonPublic)!;
                using(var step=((IEnumerable<int>)groups.Invoke(store,[CancellationToken.None,false])!).GetEnumerator()){
                    if(!step.MoveNext())throw new InvalidOperationException("Missing group boundary");
                    File.WriteAllText(Path.Combine(args[2],"ClothingFitCache59","epoch"),"torn");
                    bool refused=false;
                    try{if(step.MoveNext())throw new InvalidOperationException("Expected final cleanup");}
                    catch(IOException){refused=true;}
                    report=new {refused,store.MigrationComplete};
                }
                break;
            case "clear":
                store.Clear();report=new {epoch=store.Epoch,miss=store.Read(Hash("key/0/0"),16,store.Epoch,slot)==null};
                break;
            default:
                return Program.Main(args);
        }
        Console.WriteLine(JsonSerializer.Serialize(report));
        return 0;
    }
}
