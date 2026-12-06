using System.Collections.Concurrent;
using System.Reflection;
using System.Reflection.Emit;
using HarmonyLib;
using IsoRim;
using Verse;

namespace SharedFigureRuntime;

// The host's own per-race policies take precedence over registered body providers.
[StaticConstructorOnStartup]
internal static class PawnFigureOwnership {
    internal sealed class Registration(Func<Pawn,bool> ready,Func<Pawn,FigureMode> mode,Action<FigureFrame> draw) {
        internal readonly Func<Pawn,bool> Ready=ready;
        internal readonly Func<Pawn,FigureMode> Mode=mode;
        internal readonly Action<FigureFrame> Draw=draw;
        internal volatile bool UsesHostDefault;
    }

    static readonly ConcurrentDictionary<ThingDef,Registration> providers=new(ReferenceEqualityComparer.Instance);
    static MethodInfo byRace, packFor;
    static Func<ThingDef,FigureMode> nativeMode;
    static Action refresh;
    static volatile bool installed;

    static PawnFigureOwnership()=>LongEventHandler.ExecuteWhenFinished(Install);
    static void Install() {
        try{Init(new Harmony("sharedfigure.runtime.ownership"));}
        catch(Exception e){Log.Error("[3D figure ownership] Host figure selection unavailable: "+e);}
    }

    internal static object Register(ThingDef race,Func<Pawn,bool> ready,Func<Pawn,FigureMode> mode,Action<FigureFrame> draw){
        ArgumentNullException.ThrowIfNull(race);
        ArgumentNullException.ThrowIfNull(ready);
        ArgumentNullException.ThrowIfNull(mode);
        ArgumentNullException.ThrowIfNull(draw);
        var registration=new Registration(ready,mode,draw);
        if(!providers.TryAdd(race,registration))throw new InvalidOperationException("A figure provider already owns "+race.defName);
        Refresh();
        return registration;
    }

    static void Init(Harmony harmony) {
        var type=AccessTools.TypeByName("IsoRim.AlienFigures");
        if(type==null) throw new MissingMemberException("IsoRim.AlienFigures");
        byRace=AccessTools.Method(type,"ModeOf",new[]{typeof(ThingDef)});
        packFor=AccessTools.Method(type,"PackFor",new[]{typeof(ThingDef)});
        var work=AccessTools.Method(type,"Work",new[]{typeof(ThingDef)});
        var clear=AccessTools.Method(type,"Clear",Type.EmptyTypes);
        var consumers=new[]{
            AccessTools.Method(type,"ModeOf",new[]{typeof(Pawn)}),
            AccessTools.Method(type,"Drawn3D",new[]{typeof(Pawn)}),
            AccessTools.Method(type,"BonesAsModel",new[]{typeof(Pawn)}),
            AccessTools.Method(type,"Prepare",new[]{typeof(Pawn),typeof(string).MakeByRefType()})
        };
        if(byRace==null||packFor==null||clear==null||!CallsOnce(work,packFor)||consumers.Any(m=>!CallsOnce(m,byRace)))
            throw new MissingMethodException("Per-pawn figure selection unavailable on this host");
        nativeMode=byRace.CreateDelegate<Func<ThingDef,FigureMode>>();
        refresh=clear.CreateDelegate<Action>();
        harmony.Patch(work,prefix:Hook(nameof(BeginRacePolicy)),transpiler:Hook(nameof(ObserveDefault)));
        foreach(var method in consumers) harmony.Patch(method,transpiler:Hook(nameof(SelectPerPawn)));
        Api.AddFigureHook(Draw);
        installed=true;
        refresh();
    }
    static bool CallsOnce(MethodInfo method,MethodInfo target)=>
        method!=null&&PatchProcessor.GetOriginalInstructions(method).Count(i=>i.Calls(target))==1;
    static HarmonyMethod Hook(string name)=>new(typeof(PawnFigureOwnership),name);
    static void BeginRacePolicy(ThingDef def){
        if(def!=null&&providers.TryGetValue(def,out var provider))provider.UsesHostDefault=false;
    }
    static void AcceptDefault(ThingDef def){
        if(def!=null&&providers.TryGetValue(def,out var provider))provider.UsesHostDefault=true;
    }
    static IEnumerable<CodeInstruction> ObserveDefault(IEnumerable<CodeInstruction> instructions){
        // Keep-as-paper and explicit third-party race rules both return before PackFor.
        foreach(var i in instructions){
            if(i.Calls(packFor)){
                yield return new CodeInstruction(OpCodes.Dup).MoveLabelsFrom(i);
                yield return CodeInstruction.Call(typeof(PawnFigureOwnership),nameof(AcceptDefault));
            }
            yield return i;
        }
    }
    static IEnumerable<CodeInstruction> SelectPerPawn(IEnumerable<CodeInstruction> instructions){
        foreach(var i in instructions){
            yield return i;
            if(!i.Calls(byRace))continue;
            yield return new CodeInstruction(OpCodes.Ldarg_0);
            yield return CodeInstruction.Call(typeof(PawnFigureOwnership),nameof(Select));
        }
    }
    static Registration GetProvider(Pawn pawn)=>
        installed&&pawn?.def is {} race&&providers.TryGetValue(race,out var provider)?provider:null;
    static bool Eligible(Pawn pawn,Registration provider)=>provider.UsesHostDefault&&provider.Ready(pawn);
    static FigureMode Select(FigureMode native,Pawn pawn){
        var provider=GetProvider(pawn);
        return provider!=null&&Eligible(pawn,provider)?provider.Mode(pawn):native;
    }
    static void Draw(FigureFrame frame){
        var pawn=frame.Pawn;
        var provider=GetProvider(pawn);
        if(provider==null)return;
        nativeMode(pawn.def);
        if(Eligible(pawn,provider))provider.Draw(frame);
    }
    internal static bool Owns(Pawn pawn,object owner){
        if(owner is not Registration provider||GetProvider(pawn)!=provider)return false;
        nativeMode(pawn.def);
        return Eligible(pawn,provider);
    }
    internal static void Refresh(){if(installed)refresh();}
}
