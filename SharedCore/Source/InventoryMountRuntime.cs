using System.Collections.Concurrent;
using IsoRim;
using RimWorld;
using UnityEngine;
using Verse;

namespace SharedFigureRuntime;

internal static class InventoryMountRuntime {
    static readonly ConcurrentDictionary<ThingDef, Action<FigureFrame, Matrix4x4>> providers =
        new(ReferenceEqualityComparer.Instance);

    internal static void Register(ThingDef race, Action<FigureFrame, Matrix4x4> draw) {
        ArgumentNullException.ThrowIfNull(race);
        ArgumentNullException.ThrowIfNull(draw);
        if (!providers.TryAdd(race, draw))
            throw new InvalidOperationException("An inventory mount provider already owns " + race.defName);
    }

    internal static bool IsStored(Pawn pawn, Thing item) =>
        item?.def?.IsWeapon == true && !item.Spawned && !item.Destroyed &&
        !ReferenceEquals(pawn.equipment?.Primary, item) &&
        !ReferenceEquals(pawn.carryTracker?.CarriedThing, item) &&
        ReferenceEquals(item.holdingOwner, pawn.inventory?.innerContainer) && item.holdingOwner != null;

    internal static IEnumerable<Thing> OrderedStored(Pawn pawn, Thing[] inventory) =>
        inventory.Where(item => IsStored(pawn, item)).OrderBy(item => item.thingIDNumber);

    internal static bool HasStored(Pawn pawn) =>
        pawn.inventory?.innerContainer?.Any(item => IsStored(pawn, item)) == true;

    internal static bool ShouldHold(Pawn pawn, bool available, bool reloading, bool aiming) =>
        available && (reloading || aiming || pawn.carryTracker?.CarriedThing == null &&
          (pawn.Drafted || pawn.IsFighting() && pawn.CurJobDef != JobDefOf.ManTurret));

    internal static Matrix4x4 GripMatrix(Vector3 hand, Vector3 grip, Quaternion rotation, float scale) =>
        Matrix4x4.TRS(hand - rotation * (grip * scale), rotation, Vector3.one * scale);

    internal static bool SubmitHeld(FigureFrame frame, Thing item, Mesh mesh, Material material,
        Vector3 hand, Vector3? grip, Quaternion rotation, float scale) {
        var pawn = frame.Pawn;
        if (item == null || item.Spawned || item.Destroyed || !ReferenceEquals(pawn?.equipment?.Primary, item) ||
            mesh == null || material == null || grip is not {} contact || !frame.BodyShown ||
            frame.Carried || frame.Dead || !float.IsFinite(scale) || scale <= 0 ||
            !ShouldHold(pawn, pawn.CurJob?.def.neverShowWeapon != true, false, false)) return false;
        var root = Matrix4x4.Scale(new Vector3(1, Api.HeightSquash, 1)) * frame.Body;
        Api.SubmitFigureMesh(mesh, material, root * GripMatrix(hand, contact, rotation, scale), null,
            FigureMeshFlags.LightPass, 0);
        return true;
    }
    internal static void Draw(FigureFrame frame, Matrix4x4 body) {
        if (frame.Pawn?.def is not {} race || !providers.TryGetValue(race, out var draw) ||
            !frame.BodyShown || frame.Carried || frame.Dead ||
            !HasStored(frame.Pawn)) return;
        draw(frame, body);
    }
}
