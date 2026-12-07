using IsoRim;
using RimWorld;
using UnityEngine;
using Verse;
using Waylith.Rendering;

namespace SharedFigureRuntime.Contracts;

/// <summary>V1 registration for a race's figure provider.</summary>
public sealed class FigureRegistrationV1 {
    readonly object registration;

    FigureRegistrationV1(object registration) => this.registration = registration;

    public static FigureRegistrationV1 Register(ThingDef race, Func<Pawn,bool> ready,
            Func<Pawn,FigureMode> mode, Action<FigureFrame> draw) =>
        new(PawnFigureOwnership.Register(race,ready,mode,draw));

    public bool Owns(Pawn pawn) => PawnFigureOwnership.Owns(pawn,registration);

    public void Refresh() => PawnFigureOwnership.Refresh();
}

/// <summary>V1 declarations and rendering services for a race's apparel provider.</summary>
public static class ApparelV1 {
    public static void RegisterSlot(string id,bool exclusive,double? layer) =>
        ApparelRuntime.RegisterSlot(id,exclusive,layer);

    public static int Revision() => ApparelRuntime.Revision();
    public static long WearRevision(Pawn pawn) => ApparelRuntime.WearRevision(pawn);

    public static double? DeclaredLayer(IEnumerable<string> ids) => ApparelRuntime.DeclaredLayer(ids);

    public static void Register(ThingDef race,Func<bool> enabled,Func<ThingDef,string[]> describe,
            Action<FigureFrame,Matrix4x4> draw) =>
        ApparelRuntime.Register(race,enabled,describe,draw);

    public static void Draw(FigureFrame frame,Matrix4x4 root) => ApparelRuntime.Draw(frame,root);

    /// <summary>True if both Defs may survive the active race's occupied-slot rules. Null second Def checks one declaration.</summary>
    public static bool CanShareSlots(ThingDef race,ThingDef item,ThingDef other) =>
        ApparelRuntime.CanShareSlots(race,item,other);

    public static IReadOnlyDictionary<Apparel,string> ResolveSlots(Pawn pawn,IReadOnlyList<Apparel> worn) =>
        ApparelRuntime.ResolveSlots(pawn,worn);

    public static string SlotFailure(Pawn pawn,Apparel item,IReadOnlyList<Apparel> worn) =>
        ApparelRuntime.SlotFailure(pawn,item,worn);

    public static (Vector3[] Positions,Vector3[] Normals) FitBaseModel(Vector3[] points,Vector3[] normals,
            Bounds model,Bounds reference,Bounds destination,bool rigid,bool alreadyAtReference) =>
        ApparelRuntime.FitBaseModel(points,normals,model,reference,destination,rigid,alreadyAtReference);
}

/// <summary>V1 command capture for an unspawned preview actor.</summary>
public sealed class PreviewCaptureV1 {
    readonly object capture = PawnCommandCapture.Open();

    public bool TryDraw(Pawn actor,Func<Pawn,bool> draw,
            Func<IReadOnlyList<MeshDrawCommand>,DrawPropertyArena,bool> submit) =>
        PawnCommandCapture.TryDraw(capture,actor,draw,submit);
}

/// <summary>V1 verified persistence for callers that own their fitted-mesh payload format.</summary>
public static class FitCacheStorageV1 {
    public static string MutexName(string root,string prefix) => FitDiskStorage.MutexName(root,prefix);

    public static T Locked<T>(string root,string mutexName,Func<T> action) =>
        (T)FitDiskStorage.Locked(root,mutexName,()=>action());

    public static void NoLink(string path) => FitDiskStorage.NoLink(path);

    public static byte[] Verified(string path) => FitDiskStorage.Verified(path);

    public static bool ValidDigest(Stream file) => FitDiskStorage.ValidDigest(file);

    public static void Seal(Stream stream,byte[] payload) => FitDiskStorage.Seal(stream,payload);

    public static void Atomic(string root,string path,Action<FileStream> write,CancellationToken token,
            Action directoryCreated,Action opening,Action opened,Action<long> counted,Action publishing) =>
        FitDiskStorage.Atomic(root,path,write,token,directoryCreated,opening,opened,counted,publishing);

    /// <summary>Hold cache publication while the caller queues a save load. Dispose on the acquiring thread.</summary>
    public static IDisposable EnterLoadTransition() => FitDiskStorage.EnterLoadTransition();
}