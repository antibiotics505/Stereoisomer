using System.Runtime.CompilerServices;
using RatkinFacePlaybackTest;

// The public caller methods are inserted verbatim by layer_lifetime.py.
// Test-only asset list and active Game objects stand in for the game host.
internal static class LayerLifetime {
    sealed class FitBasis { public readonly Dictionary<string,Part> Fits=new(); }
    sealed class Asset { public object? Mount;public FitBasis[] FitBases=[]; }
    static readonly Asset wardrobe=new();
    static Part? displayed;
    static int selections, shared;
    static readonly List<(WeakReference part,WeakReference envelope)> lowerParts=new();
    static Part original=null!;
    public static void SetOuter(Part outer,Part alternate){
        original=outer;
        var fit=new FitBasis();
        fit.Fits.Add("shape",alternate);wardrobe.FitBases=[fit];
    }
    public static void Install(Part lower){
        if(AllocationWitness.Enabled&&AutomaticClothingFit59.LookupEnvelope(lower,out _))
            throw new Exception("Expected a newly installed lower before outer basis selection");
        SelectFitBasis(wardrobe,"shape",original,[lower]);
        selections++;
        if(!AllocationWitness.Enabled)return;
        if(!AutomaticClothingFit59.LookupEnvelope(lower,out var fromSelector)
            || !ReferenceEquals(fromSelector,AutomaticClothingFit59.Envelope(lower)))
            throw new Exception("Installed lower did not reach the selector's shared envelope");
        shared++;
        displayed??=lower;
        lowerParts.Add((new(lower),new(fromSelector)));
    }
    // CHARACTERIZED_SELECTOR
    sealed class Game {}
    enum ProgramState { Entry,Playing }
    static class Current {
        public static Game Game=new();
        public static ProgramState ProgramState=ProgramState.Playing;
    }
    static bool wasPlaying;
    static WeakReference<Game>? lastGame;
    static int menuStops;
    static void EndMenuWork(){menuStops++;} // Timed fits/writes were already drained by this point.
    // CHARACTERIZED_SESSION
    public static void Enter(){SyncGame();}
    [MethodImpl(MethodImplOptions.NoInlining)]
    static (int Parts,int Envelopes) Count(){
        GC.Collect();GC.WaitForPendingFinalizers();GC.Collect();
        return (lowerParts.Count(x=>x.part.IsAlive),lowerParts.Count(x=>x.envelope.IsAlive));
    }
    [MethodImpl(MethodImplOptions.NoInlining)]
    static bool SharesWhileDisplayed(){
        return displayed!=null&&AutomaticClothingFit59.LookupEnvelope(displayed,out var live)
            &&ReferenceEquals(live,lowerParts[0].envelope.Target);
    }
    public static object Report(){
        if(!AllocationWitness.Enabled)return new{selections};
        var active=Count();
        SyncGame(); // Unchanged game cannot flush the active owner cache.
        var sameGame=Count();
        Current.Game=new Game();SyncGame();
        var switched=Count();
        bool heldShare=SharesWhileDisplayed();
        displayed=null;
        var released=Count();
        return new{selections,shared,menuStops,activeParts=active.Parts,activeSurfaces=active.Envelopes,
            sameParts=sameGame.Parts,sameSurfaces=sameGame.Envelopes,switchedParts=switched.Parts,
            switchedSurfaces=switched.Envelopes,heldShare,releasedParts=released.Parts,releasedSurfaces=released.Envelopes};
    }
}
