using System.Collections.Concurrent;
using System.Runtime.CompilerServices;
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
    sealed class WearOrder {
        // Keep removed clothing from retaining a position. IDs support legacy
        // loads until a truly new native Wear event establishes the order.
        internal readonly ConditionalWeakTable<Apparel,Entry> Entries=new();
        internal long Next;
    }
    sealed record Entry(long Serial);
    static readonly ConditionalWeakTable<Pawn,WearOrder> chronology=new();
    static int revision;
    const string Conflict="exclusive-slot-conflict";

    static ApparelRuntime()=>LongEventHandler.ExecuteWhenFinished(Install);
    static void Install(){
        var wear=AccessTools.Method(typeof(Pawn_ApparelTracker),nameof(Pawn_ApparelTracker.Wear),
            new[]{typeof(Apparel),typeof(bool),typeof(bool)});
        new Harmony("sharedfigure.runtime.apparel").Patch(wear,
            prefix:new HarmonyMethod(typeof(ApparelRuntime),nameof(BeforeWear)),
            postfix:new HarmonyMethod(typeof(ApparelRuntime),nameof(AfterWear)));
    }

    static void BeforeWear(Pawn_ApparelTracker __instance,Apparel __0,out bool __state)=>
        __state=__instance.WornApparel.Contains(__0);

    static void AfterWear(Pawn_ApparelTracker __instance,Apparel __0,bool __state){
        if(__state||__0.Wearer is not {} pawn||!__instance.WornApparel.Contains(__0))return;
        var order=chronology.GetOrCreateValue(pawn);
        lock(order){
            order.Entries.Remove(__0);
            order.Entries.Add(__0,new Entry(++order.Next));
        }
    }

    internal static void RegisterSlot(string id,bool exclusive,double? layer){
        ArgumentException.ThrowIfNullOrWhiteSpace(id);
        if(layer.HasValue&&!double.IsFinite(layer.Value))throw new ArgumentOutOfRangeException(nameof(layer));
        if(!slots.TryAdd(id,new(exclusive,layer)))throw new ArgumentException("Equipment slot already registered",nameof(id));
        Interlocked.Increment(ref revision);
    }

    internal static int Revision()=>Volatile.Read(ref revision);
    internal static long WearRevision(Pawn pawn)=>pawn!=null&&chronology.TryGetValue(pawn,out var order)?Interlocked.Read(ref order.Next):0;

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

    static bool OccupiedSlots(Profile profile,ThingDef item,out string[] ids){
        ids=profile.Describe(item)?.Distinct(StringComparer.Ordinal).ToArray()??Array.Empty<string>();
        return ids.All(id=>!string.IsNullOrWhiteSpace(id)&&slots.ContainsKey(id));
    }

    // A visible set can contain all its entries exactly when no pair claims the
    // same exclusive slot. Live chronology only selects the winner of a conflict.
    internal static bool CanShareSlots(ThingDef race,ThingDef item,ThingDef other){
        if(item==null)return false;
        if(race==null||!profiles.TryGetValue(race,out var profile)||!profile.Enabled())return true;
        if(!OccupiedSlots(profile,item,out var first))return false;
        if(other==null)return true;
        return OccupiedSlots(profile,other,out var second)&&
            !first.Intersect(second,StringComparer.Ordinal).Any(id=>slots[id].Exclusive);
    }

    internal static IReadOnlyDictionary<Apparel,string> ResolveSlots(Pawn pawn,IReadOnlyList<Apparel> worn){
        var rejected=new Dictionary<Apparel,string>(ReferenceEqualityComparer.Instance);
        if(pawn?.def==null||!profiles.TryGetValue(pawn.def,out var profile)||!profile.Enabled())return rejected;

        var order=chronology.GetOrCreateValue(pawn);
        var candidates=new List<(Apparel Item,string[] Slots,long Serial)>();
        lock(order){
            foreach(var item in worn){
                if(!OccupiedSlots(profile,item.def,out var ids)){
                    rejected[item]="unregistered-occupied-slot";
                    continue;
                }
                if(ids.Length==0)continue;
                long serial=order.Entries.TryGetValue(item,out var entry)?entry.Serial:long.MinValue;
                candidates.Add((item,ids,serial));
            }
        }

        var occupied=new HashSet<string>(StringComparer.Ordinal);
        foreach(var item in candidates.OrderByDescending(entry=>entry.Slots.Length)
            .ThenBy(entry=>entry.Serial).ThenBy(entry=>entry.Item.thingIDNumber)){
            var exclusive=item.Slots.Where(id=>slots[id].Exclusive).ToArray();
            if(exclusive.Any(occupied.Contains))rejected[item.Item]=Conflict;
            else occupied.UnionWith(exclusive);
        }
        return rejected;
    }

    internal static string SlotFailure(Pawn pawn,Apparel item,IReadOnlyList<Apparel> worn)=>
        ResolveSlots(pawn,worn).GetValueOrDefault(item);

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
