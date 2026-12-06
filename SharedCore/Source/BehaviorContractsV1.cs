using System.Text.Json.Serialization;
using IsoRim;
using UnityEngine;
using Verse;

namespace SharedFigureRuntime.Contracts;

/// <summary>Contact fitting for callers that own mesh geometry and authored constraint data.</summary>
public static class ApparelContactV1 {
    public static (Vector3[] Positions, Vector3[] Normals, bool Pass, string Reason, float MaxMove, float MaxStretch, int Changed)
        FitSoft(Vector3[] points, Vector3[] normals, int[] triangles, Func<Vector3,float> surfaceRadius,
                Func<Vector3,float> sourceRadius, Func<Vector3,float> supportRadius, float fixedAbove,
                float clearance, float transportRadius, float maxMove, float maxStretch) =>
        SoftLayerContact.Fit(points, normals, triangles, surfaceRadius, sourceRadius, supportRadius,
            fixedAbove, clearance, transportRadius, maxMove, maxStretch);

    /// <summary>Provider and contact identities scope reuse. Angle search allows up to 361 samples per panel.</summary>
    /// <exception cref="InvalidDataException">The rule document has an invalid angle search.</exception>
    public static (Vector3[] Positions, Vector3[] Normals, RigidPoseDiagnosticV1[] PoseDiagnostics, bool Pass, string Reason)
        FitRigid(object provider, Vector3[] points, Vector3[] normals, int[] triangles, int[] labels,
                 IEnumerable<(object Identity, Func<(Vector3[] Points, int[] Triangles)> Snapshot)> contacts,
                 string rulesJson, string jointJson, CancellationToken cancellation) =>
        RigidPanelContact.Fit(provider, points, normals, triangles, labels, contacts, rulesJson, jointJson, cancellation);
}

/// <summary>Selected panel pose. Angle is in degrees, shift is along the panel axis, and length scale is a multiplier.</summary>
public readonly struct RigidPoseDiagnosticV1 {
    [JsonPropertyName("panel")]
    public int Panel { get; }

    [JsonPropertyName("angle")]
    public float Angle { get; }

    [JsonPropertyName("shift")]
    public float Shift { get; }

    [JsonPropertyName("lengthScale")]
    public float LengthScale { get; }

    internal RigidPoseDiagnosticV1(int panel, float angle, float shift, float lengthScale) =>
        (Panel, Angle, Shift, LengthScale) = (panel, angle, shift, lengthScale);
}

/// <summary>Give each actor its own state and evaluate the shared idle signal on the caller's clock.</summary>
public sealed class IdleMotionV1 {
    readonly IdleMotion state = new();

    public void Reset() => state.Reset();

    public (float Amount, float Secondary, int Pulses, float Start, float Duration, float Scale, float Next, bool Quiet)
        Sample(float now, bool eligible, bool quiet, int seed) => SamplePrecise(now, eligible, quiet, seed);

    /// <summary>Take absolute game seconds before rounding the local pulse or fade phase.</summary>
    public (float Amount, float Secondary, int Pulses, float Start, float Duration, float Scale, float Next, bool Quiet)
        SamplePrecise(double now, bool eligible, bool quiet, int seed) {
        state.Sample(now, eligible, quiet, seed);
        return Snapshot;
    }

    /// <summary>Sample the native 60 Hz game clock with its render fraction intact.</summary>
    public (float Amount, float Secondary, int Pulses, float Start, float Duration, float Scale, float Next, bool Quiet)
        SampleTicks(double tick, bool eligible, bool quiet, int seed) {
        state.SampleTicks(tick, eligible, quiet, seed);
        return Snapshot;
    }

    (float, float, int, float, float, float, float, bool) Snapshot =>
        (state.Amount, state.Secondary, state.Pulses, state.Start, state.Duration, state.Scale, state.Next, state.Quiet);

    public static float Clip(float time) => IdleMotion.Clip(time);
}

/// <summary>Determine hand visibility from the declared resting style and the current action.</summary>
public static class HandVisibilityV1 {
    public static bool ShouldSubmit(bool hidesIdleHands, bool actionRequiresHands) =>
        HandVisibility.ShouldSubmit(hidesIdleHands, actionRequiresHands);
}

/// <summary>Inventory ownership and hand alignment shared by figure providers.</summary>
public static class InventoryMountV1 {
    public static void Register(ThingDef race, Action<FigureFrame,Matrix4x4> draw) =>
        InventoryMountRuntime.Register(race, draw);

    public static bool IsStored(Pawn pawn, Thing item) => InventoryMountRuntime.IsStored(pawn, item);

    public static IEnumerable<Thing> OrderedStored(Pawn pawn, Thing[] inventory) =>
        InventoryMountRuntime.OrderedStored(pawn, inventory);

    public static bool HasStored(Pawn pawn) => InventoryMountRuntime.HasStored(pawn);

    public static bool ShouldHold(Pawn pawn, bool available, bool reloading, bool aiming) =>
        InventoryMountRuntime.ShouldHold(pawn, available, reloading, aiming);

    public static Matrix4x4 GripMatrix(Vector3 hand, Vector3 grip, Quaternion rotation, float scale) =>
        InventoryMountRuntime.GripMatrix(hand, grip, rotation, scale);

    public static void Draw(FigureFrame frame, Matrix4x4 body) => InventoryMountRuntime.Draw(frame, body);
}
