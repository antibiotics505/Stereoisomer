using System.Collections.Concurrent;
using HarmonyLib;
using IsoRim;
using RimWorld;
using UnityEngine;
using Verse;

namespace SharedFigureRuntime;

[StaticConstructorOnStartup]
internal static class ApparelRuntime {
    sealed record Slot(bool Exclusive,double? Layer);
    sealed record Profile(Func<bool> Enabled,Func<ThingDef,string[]> Describe,Action<FigureFrame,Matrix4x4> Draw);

    static readonly ConcurrentDictionary<string,Slot> slots=new(StringComparer.Ordinal);
    static readonly ConcurrentDictionary<ThingDef,Profile> profiles=new(ReferenceEqualityComparer.Instance);
    static Dictionary<BodyDef,ThingDef[]> racesByBody;
    static int revision;

    static ApparelRuntime()=>LongEventHandler.ExecuteWhenFinished(Install);
    static void Install(){
        racesByBody=DefDatabase<ThingDef>.AllDefsListForReading
            .Where(def=>def.category==ThingCategory.Pawn&&def.race?.body!=null).GroupBy(def=>def.race.body)
            .ToDictionary(group=>group.Key,group=>group.ToArray());
        var method=AccessTools.Method(typeof(ApparelUtility),nameof(ApparelUtility.CanWearTogether),
            new[]{typeof(ThingDef),typeof(ThingDef),typeof(BodyDef)});
        new Harmony("sharedfigure.runtime.apparel").Patch(method,
            postfix:new HarmonyMethod(typeof(ApparelRuntime),nameof(DeclaredWearTogether)));
    }

    internal static void RegisterSlot(string id,bool exclusive,double? layer){
        ArgumentException.ThrowIfNullOrWhiteSpace(id);
        if(layer.HasValue&&!double.IsFinite(layer.Value))throw new ArgumentOutOfRangeException(nameof(layer));
        if(!slots.TryAdd(id,new(exclusive,layer)))throw new ArgumentException("Equipment slot already registered",nameof(id));
        Interlocked.Increment(ref revision);
    }

    internal static int Revision()=>Volatile.Read(ref revision);

    internal static double? DeclaredLayer(IEnumerable<string> ids){
        double? best=null;
        foreach(var id in ids)
            if(slots.GetValueOrDefault(id)?.Layer is double value)
                best=best.HasValue?Math.Max(best.Value,value):value;
        return best;
    }

    internal static void Register(ThingDef race,Func<bool> enabled,Func<ThingDef,string[]> describe,
        Action<FigureFrame,Matrix4x4> draw){
        ArgumentNullException.ThrowIfNull(race);
        ArgumentNullException.ThrowIfNull(enabled);
        ArgumentNullException.ThrowIfNull(describe);
        ArgumentNullException.ThrowIfNull(draw);
        if(!profiles.TryAdd(race,new(enabled,describe,draw)))
            throw new InvalidOperationException("An apparel provider already owns "+race.defName);
    }

    static bool Conflicts(string[] first,string[] second){
        if(first==null||second==null)return false;
        foreach(var id in first)
            if(slots.GetValueOrDefault(id)?.Exclusive==true&&Array.IndexOf(second,id)>=0)return true;
        return false;
    }

    static void DeclaredWearTogether(ThingDef __0,ThingDef __1,BodyDef __2,ref bool __result){
        if(!__result||__2==null||!racesByBody.TryGetValue(__2,out var races))return;
        // The native method sees only the body. Veto only when every race that uses it agrees.
        foreach(var race in races)
            if(!profiles.TryGetValue(race,out var profile)||!profile.Enabled()||
                !Conflicts(profile.Describe(__0),profile.Describe(__1)))return;
        __result=false;
    }

    internal static string SlotFailure(Pawn pawn,Apparel item,IReadOnlyList<Apparel> worn){
        if(pawn?.def==null||!profiles.TryGetValue(pawn.def,out var profile)||!profile.Enabled())return null;
        var declaration=profile.Describe(item.def);
        if(declaration==null)return null;
        foreach(var id in declaration)
            if(!slots.ContainsKey(id))return "unregistered-occupied-slot";
        foreach(var other in worn)
            if(other!=item&&Conflicts(declaration,profile.Describe(other.def)))return "exclusive-slot-conflict";
        return null;
    }

    internal static void Draw(FigureFrame frame,Matrix4x4 root){
        if(frame.Pawn?.def is {} race&&profiles.TryGetValue(race,out var profile)&&profile.Enabled())
            profile.Draw(frame,root);
    }

    // Shared body-relative starting fit. Species supply authored bounds and optional finishing contacts.
    internal static (Vector3[] Positions,Vector3[] Normals) FitBaseModel(Vector3[] points,Vector3[] normals,
        Bounds model,Bounds reference,Bounds destination,bool rigid,bool alreadyAtReference){
        var from=reference.size;var to=destination.size;
        var ratio=new Vector3(to.x/from.x,to.y/from.y,to.z/from.z);
        if(ratio.x<=0||ratio.y<=0||ratio.z<=0||!float.IsFinite(ratio.sqrMagnitude))return default;
        if(rigid){
            var at=destination.center+Vector3.Scale(model.center-reference.center,ratio);
            var delta=at-model.center;
            return (points.Select(point=>point+delta).ToArray(),normals);
        }
        if(alreadyAtReference)return (points,normals);
        return (points.Select(point=>destination.center+Vector3.Scale(point-reference.center,ratio)).ToArray(),
            normals.Select(normal=>new Vector3(normal.x/ratio.x,normal.y/ratio.y,normal.z/ratio.z).normalized).ToArray());
    }
}
