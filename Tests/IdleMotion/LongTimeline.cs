using SharedFigureRuntime;

static class LongTimeline {
    const int Seed=17;
    delegate void Sampler(IdleMotion actor,double seconds,bool eligible,bool quiet,int seed);
    // Exercise the available precision on each source revision with identical inputs.
    static readonly Sampler sample =
        typeof(IdleMotion).GetMethod("Sample",new[]{typeof(double),typeof(bool),typeof(bool),typeof(int)})?.CreateDelegate<Sampler>()
        ?? ((actor,seconds,eligible,quiet,seed)=>actor.Sample((float)seconds,eligible,quiet,seed));

    static (List<float> Main,List<float> Delayed,List<int> Count) Trace(int start) {
        var motion=new IdleMotion();
        var main=new List<float>();var delayed=new List<float>();var count=new List<int>();
        for(int i=0;i<900;i++){
            sample(motion,((long)start+i)/60d,true,true,Seed);
            main.Add(motion.Amount);delayed.Add(motion.Secondary);count.Add(motion.Pulses);
        }
        return (main,delayed,count);
    }

    internal static int Compare(){
        var young=Trace(120);
        if(!young.Main.Any(v=>MathF.Abs(v)>.03f))throw new Exception("No visible young idle pulse");
        int failures=0;
        foreach(int start in new[]{(1<<24)-300,(1<<24)+120,int.MaxValue-900}){
            var late=Trace(start);
            float error=young.Main.Zip(late.Main,(a,b)=>Math.Abs(a-b)).Max();
            float lagError=young.Delayed.Zip(late.Delayed,(a,b)=>Math.Abs(a-b)).Max();
            Console.WriteLine($"start tick {start} peak errors {error:G5}, {lagError:G5}");
            bool equal=error<.00001f&&lagError<.00001f&&late.Count.SequenceEqual(young.Count);
            Console.WriteLine($"{(equal?"PASS":"FAIL")} the translated idle trajectory at {start} preserves both channels and pulse order");
            if(!equal)failures++;
        }
        return failures==0?0:1;
    }
}
