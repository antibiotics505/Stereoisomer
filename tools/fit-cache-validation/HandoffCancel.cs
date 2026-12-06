using RatkinFacePlaybackTest;
using RatkinFacePlaybackTest.ClothingCache;
using System.Diagnostics;
using System.Text.Json;

internal static partial class FramePerf {
    static readonly ManualResetEventSlim heldAnswer=new(false),releaseAnswer=new(false);
    static int holdNext;
    public static void CompletedWorkerAnswer(){
        if(Interlocked.Exchange(ref holdNext,0)==0)return;
        if(Environment.CurrentManagedThreadId==owner)throw new Exception("Expected worker solve");
        heldAnswer.Set();
        if(!releaseAnswer.Wait(TimeSpan.FromSeconds(15)))throw new TimeoutException("Probe held completed worker");
    }
    static int RealHandoff(string scenario,FitStore store,int vertices){
        var body=Surface(48,25,1,1,0,-1,0);
        var events=new List<string>();var frames=new List<string>();
        Part? screen=null;
        Part? A=null,C=null;
        int callbacksA=0,callbacksB=0,callbacksC=0;string target="none";
        foreach(var (id,style) in new[]{(1,0),(2,1),(3,2)}){
            var garment=Surface(style==0?16:32,style==0?12:style==1?19:24,
                style==1?1.04f:1f,style==0?1f:style==1?1.04f:1.03f,style==0?.006f:style==1?.012f:.013f,style,0);
            AutomaticClothingFit59.SetSheet("cloth"+id,garment);
        }
        AutomaticClothingFit59.Result Request(int id,Action cb){
            var receipt=Receipt(id);var sel=new FixtureSelection("cloth"+id,body);
            return AutomaticClothingFit59.Fit("cloth"+id,"shape",body,Array.Empty<Part>(),
                outfit:receipt.Slot.Outfit,changed:cb,receipt:()=>sel.For(receipt.Slot.Outfit));
        }
        void Publish(int id){
            var result=Request(id,()=>throw new Exception("Unexpected duplicate listener"));
            if(!result.Pass||result.Pending||result.Part==null)throw new Exception("Redraw did not receive a complete installed part");
            screen=result.Part;if(id==1)A=screen;else if(id==3)C=screen;
        }
        void Sample(){
            AutomaticClothingFit59.PumpSheets();
            frames.Add(screen==null?"native":ReferenceEquals(screen,A)?"A":ReferenceEquals(screen,C)?"C":"unexpected");
        }
        void Until(Func<bool> condition){
            var deadline=Stopwatch.StartNew();while(!condition()){
                Sample();if(deadline.ElapsedMilliseconds>10000)throw new TimeoutException("Owner failed to converge");
                Thread.Sleep(1);
            }
            Sample();
        }
        bool absent=scenario=="absent",changeGame=scenario=="switch";
        if(!absent){
            target="A";if(!Request(1,()=>{callbacksA++;Publish(1);}).Pending)throw new Exception("A expected queued");
            Until(()=>A!=null);store.Writer.WhenIdle().GetAwaiter().GetResult();
        }
        int before=frames.Count;target="B";holdNext=1;
        if(!Request(2,()=>{callbacksB++;events.Add("late-B");}).Pending)throw new Exception("B expected queued");
        Until(()=>heldAnswer.IsSet);
        if(changeGame){
            LayerLifetime.ChangeTestGame();screen=null;
        }else AutomaticClothingFit59.CancelSheets();
        target="C";
        if(!Request(3,()=>{callbacksC++;Publish(3);}).Pending)throw new Exception("C expected queued");
        var waiting=screen;
        // C uses the other solve lane. Its first redraw happens while the *completed* B is still withheld.
        Until(()=>C!=null);int completed=frames.Count;releaseAnswer.Set();
        Until(()=>AutomaticClothingFit59.HandoffPending==0);store.Writer.WhenIdle().GetAwaiter().GetResult();
        var writes=store.Commits;var receipts=store.ReadReceipts();
        bool waitingCorrect=changeGame||absent?waiting==null:ReferenceEquals(waiting,A);
        bool passed=callbacksA==(absent?0:1)&&callbacksB==0&&callbacksC==1&&ReferenceEquals(screen,C)&&waitingCorrect&&
            (changeGame||absent?frames.Skip(before).Take(completed-before).Contains("native"):frames.Skip(before).All(f=>f!="native"))&&
            writes==(absent?1:2)&&receipts.Count==writes;
        Console.WriteLine(JsonSerializer.Serialize(new{scenario,passed,callbacksA,callbacksB,callbacksC,writes,rows=receipts.Count,
            frames,events,target,heldAnswerBeforeCancel=heldAnswer.IsSet,finishedNewBeforeReleasingOld=true,waitingCorrect,screenIsC=ReferenceEquals(screen,C)}));
        return 0;
    }
}
