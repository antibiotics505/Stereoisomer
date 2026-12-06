// Minimal game-side data and fit supplier for presentation.py. Production members
// compiled into the partial classes in Decisions.cs choose which outfit is visible.
using System.Runtime.CompilerServices;

namespace RatkinFacePlaybackTest;

public class Def { public string defName; }
public class ThingStyleDef {}
public class BodyTypeDef {}
public class Layer:Def { public int drawOrder; }
static class ApparelLayerDefOf {
    internal static readonly Layer Overhead=new(){drawOrder=2}, OnSkin=new(){drawOrder=0}, Shell=new(){drawOrder=1};
}
static class BodyPartGroupDefOf {
    internal static readonly Def UpperHead=new(), FullHead=new(), Eyes=new(), Torso=new();
}
public class ApparelProperties {
    public List<Layer> layers=new();
    public List<Def> bodyPartGroups=new();
    public Layer LastLayer=>layers.Last();
}
public class ThingDef:Def { public ApparelProperties apparel=new(); }
public class Apparel {
    public int thingIDNumber;
    public string Label;
    public ThingDef def;
    public Pawn Wearer;
    public ThingStyleDef StyleDef;
    public string WornGraphicPath;
    public bool Hat,Mount;
    public string DrawColor;
}
public class ApparelTracker { public List<Apparel> WornApparel=new(); }
public class Story { public BodyTypeDef bodyType=new(); public Def hairDef=new(){defName="fixture"}; }
public class AgeTracker { public int AgeBiologicalYears=25; }
public enum Gender { Unspecified }
public enum PawnPosture {Standing,Laying}
public class JobDef { public bool alwaysShowWeapon; }
public class Job { public JobDef def=new(); }
public class MindState { public Job duty; }
public class Pawn {
    public bool Drafted=true,Downed,InAggroMentalState;
    public Job CurJob;
    public MindState mindState=new();
    public PawnPosture Posture=PawnPosture.Standing;
    public PawnPosture GetPosture()=>Posture;
    public ThingDef def=PlaybackMod.Race;
    public ApparelTracker apparel=new();
    public Story story=new();
    public AgeTracker ageTracker=new();
    public Gender gender;
    public int thingIDNumber;
}
public class ThingComp { public Apparel parent; }
public class Game {}
public enum ProgramState { Entry, Playing }
static class Current { public static Game Game; public static ProgramState ProgramState; }
static class Time { public static int frameCount; }
static class UnityData { public static bool IsInMainThread=true; }
static class BodyProfile53 {
    internal record Body(string Shape);
    public static Body Read(Pawn pawn)=>new("Fixture");
    public static bool ReadyForRender(Pawn pawn)=>true;
}
public class Part {
    public object mesh=new();
    public string anchor,Label;
    public int[][] Topology={new[]{0,1,2}};
}
public class GarmentEnvelope59 { public string Label; }
static class HandPlacement { public class Result { public string Label; public float Radius=1; } }
#if SLOT_CHRONOLOGY
static class EquipmentMountSlots59 { public static int OccupancyRevision=>SharedApparel.Revision(); }
static partial class SharedApparel {
    internal static void Worn(Pawn p,Apparel a)=>AfterWear(p.apparel,a,false);
}
#else
static class EquipmentMountSlots59 { public static int OccupancyRevision; }
#endif
static class EarSourceVisibility {
    public static string Variant(Pawn pawn)=>"fixture-ear";
    public static string ExpectedVariant(Pawn pawn)=>"fixture-ear";
}
static class BedRest { public static bool InBed(Pawn pawn)=>false; public static bool BodyUnderCover(FigureFrame frame)=>true; public static object CollarMesh(Pawn pawn,Part part)=>null; }
public enum FigureMode { Human,Card }
public class FigureFrame { public Pawn Pawn; public bool HeadHidden,FaceHidden,HairShown=true,HeadgearShown=true,BodyShown=true,Lying,Crawling,Carried,Dead; public float RootX; }
public class PawnRenderNode { public Apparel apparel; }
public class PawnDrawParms { public Pawn pawn; public bool Portrait; }
static class Api { public static class Dev { public static bool View3DActive=true; } }
static class IsoRim { public static class Api { public static class Dev { public static bool View3DActive=true; } } }
struct Matrix4x4 {
    public float X;
    public static Matrix4x4 identity=>default; public Matrix4x4 inverse=>new(){X=-X};
    public static Matrix4x4 operator *(Matrix4x4 a,Matrix4x4 b)=>new(){X=a.X+b.X};
}
struct Contact {
    public float World(Matrix4x4 matrix,float radius)=>radius;
}
record struct EquipmentGrips(Apparel Item,float? Left,float? Right);
static class WeaponEquipment59 {
    internal static bool Enabled=true;
    internal static int Observations;
    internal static void ObserveTakenOverFigure(FigureFrame f)=>Observations++;
    internal static EquipmentGrips Resolve(FigureFrame f,Matrix4x4 matrix)=>default;
    internal static EquipmentGrips Merge(FigureFrame f,EquipmentGrips a,EquipmentGrips b)=>a;
}
static class LooseApparel59 {
    internal static List<string> Remembered=new();
    internal static void Remember(FigureFrame f,Apparel item,string shape,Part part)=>Remembered.Add(item.Label);
}
static class RimWorld {
    internal static class ApparelLayerDefOf { public static Layer Overhead=>RatkinFacePlaybackTest.ApparelLayerDefOf.Overhead; }
    internal static class BodyPartGroupDefOf {
        public static Def UpperHead=>RatkinFacePlaybackTest.BodyPartGroupDefOf.UpperHead;
        public static Def FullHead=>RatkinFacePlaybackTest.BodyPartGroupDefOf.FullHead;
    }
}
static class AssetCompatibility { public static void Note(string category,string id,string status){} }
static class ClothingCache { public static class OutfitKey { public static string Of(string shape,IEnumerable<string> defs)=>shape; } }
static partial class PlaybackMod {
    internal static ThingDef Race=new(){defName="FixtureRace"};
    internal static bool Enabled=true,Ready=true;
    static FigureRegistrationV1 ratkinFigure;
    internal static void Init(){RegisterSharedFigure(Race);PawnFigureOwnership.Activate(Race);}
    internal static Matrix4x4 HeadPose(FigureFrame frame)=>default;
    internal static float LastHeadPitch;
    internal static bool Submitted;
    static void Draw(FigureFrame frame){if(!Clothing59.CanDraw(frame.Pawn))return;Submitted=true;}
}
static partial class PawnFigureOwnership {
    static readonly Dictionary<ThingDef,Registration> providers=new();
    static bool installed=true;
    static void nativeMode(ThingDef race){}
    internal static void Refresh(){}
    internal static void Activate(ThingDef race)=>providers[race].UsesHostDefault=true;
    internal static FigureMode Route(Pawn pawn)=>Select(FigureMode.Card,pawn);
    internal static void FigurePass(FigureFrame frame)=>Draw(frame);
}
static partial class ApparelVisibility59 {
    static readonly Dictionary<string,ApparelVisualRules59.Rule> rules=new();
    static readonly ConditionalWeakTable<Pawn,Selection> selections=new();
    static int Builds,NativeHiddenRequests;
    internal static bool NativeNode(Pawn pawn,Apparel item,bool portrait)=>AppendRequests(
        new PawnRenderNode{apparel=item},new PawnDrawParms{pawn=pawn,Portrait=portrait});
}
static partial class HeadwearRuntime59 {
    class FitData { public bool rigidHelmet=true; }
    class Profile { public FitData Fit=new(); }
    static readonly Dictionary<string,Profile> assets=new();
    static Pawn activePawn;
    static Profile active;
    static Part activeShell,activeHead;
    static ulong activeShellSlots;
    static Matrix4x4 activePlacement;
    internal static Matrix4x4 Placement(Pawn pawn,Part part)=>default;
    internal static string SelectedShell(FigureFrame frame){Begin(frame);return activeShell?.Label;}
}
static partial class AutomaticClothingFit59 {
    class Job { public CancellationTokenSource Stop=new(); public List<Action> Listeners=[];public Part Source; }
    static Dictionary<string,Job> sheetJobs=new();
    static LinkedList<object> sheetReplay=new();
    static List<Job> sheetActive=new();
    static void ForgetRetry(LinkedListNode<object> node,bool notify)=>sheetReplay.Remove(node);
    internal static void ClearFittedParts(){}
}
static class GameDataSaveLoader { public static void LoadGame(){} }
#if FILE_CACHE_UAT
static class FitCacheStorageV1 { public static IDisposable EnterLoadTransition()=>new MemoryStream(); }
#endif
static class FitCacheDatabaseV2 { public static IDisposable EnterLoadTransition()=>new MemoryStream(); }
static partial class ClothingWarmMenu59 {
    static CancellationTokenSource clearCancellation;
    class Worker { public void SuspendAndCancel(){} }
    static Worker work=new();
    static void StopWarm(string message){}
    static bool loadQueued,wasPlaying;
    static WeakReference<Game> lastGame;
    static Dictionary<Apparel,List<Action>> callbacks=new();
    internal static void RecordWorn(string outfit){}
    internal static void Attach(Apparel item,Action action) {
        if(!callbacks.TryGetValue(item,out var list))callbacks[item]=list=new();
        list.Add(action);
    }
    internal static Action[] Take(Apparel item)=>callbacks.Remove(item,out var list)?list.ToArray():Array.Empty<Action>();
    internal static void Deliver(Apparel item){foreach(var changed in Take(item))changed();}
    // The full cache/menu lifecycle is exercised by MenuChecks.
    static void PauseMaintenance(){}
    internal static void EndSession()=>EndMenuWork();
    internal static void QueueLoad(bool accepted){
        var old=Current.ProgramState;
        Current.ProgramState=ProgramState.Entry;
        IDisposable transition=null;
        try{
            EnterLoadQueue(GameDataSaveLoader.LoadGame,"Play","LoadingLongEvent",ref transition);
            if(transition==null)throw new Exception("save loader missed transition gate");
            DidQueueLoad(transition,accepted);
        }finally{
            LeaveLoadQueue(ref transition);
            Current.ProgramState=old;
        }
    }
    internal static void GameChanged(Game game){
        Current.Game=game;
        Current.ProgramState=game==null?ProgramState.Entry:ProgramState.Playing;
        SyncGame();
    }
}
static partial class Clothing59 {
    sealed class Mat {}
    sealed class Surface { public string material="metal"; }
    sealed class Asset { public MountData Mount; public Part BaseModel; }
    sealed class Motion { public void Release(){} public Part Draw(Matrix4x4 pose,float pitch)=>null; }
    sealed class GripData { public Contact? Left=new Contact();public Contact? Right; }
    sealed class MountData {
        internal Matrix4x4 StowedPose;
        internal bool Pose(FigureFrame f,Item i,Matrix4x4 root,out Matrix4x4 pose,out bool held,out GripData grip){
            PoseQueries.Add(i.Apparel.Label);pose=root*new Matrix4x4{X=7};grip=new();
            held=HoldsMount(f);return MountVisible(f,held);
        }
    }
    internal static List<string> PoseQueries=new();
    internal sealed record Face(string Label,string Color,float WorldX);
    internal static Face[] DrawPrefix(FigureFrame f){
        var result=new List<Face>();if(!Enabled||f.Pawn.apparel==null||Fallback(f.Pawn))return [];
        var outfit=Get(f.Pawn);var root=new Matrix4x4{X=f.RootX};bool tucked=false,authoredDownedBody=false;
        /*DRAW_PREFIX*/
            result.Add(new(item.Apparel.Label,colour,matrix.X));
        }
        return result.ToArray();
    }
    static Part DrawPosePart(Item item,bool lying,bool tucked,bool authoredDownedBody)=>item.Part;
    sealed class CartonSway {}
    readonly record struct PrintArt(bool Worn,float Area);
    internal record WornMount(Apparel Item);
    sealed class Item {
        public Apparel Apparel; public Part Part,DrawnPart,CrownRegion;
        public Asset Asset; public Surface[] SurfaceDefinitions;
        public string DisplayColor,Variant="fixture"; public Matrix4x4 LastMount;public bool HasMountPose,LastHeld;
        public Part PreContactPart;public Motion VeilMotion;
        public Mat Surface=new(); public Mat[] MaterialSlots;
    }
    static readonly Part body=new(){Label="base",anchor="body"};
    static Part CurrentOutfitBody(Pawn pawn)=>body;
    static bool MissingFixture,UseCartonForMissing,ShowOriginalOnFitRejection;
    static bool MissingModel(string reason)=>reason=="unregistered";
    static bool Major(Apparel item,Pawn pawn)=>false;
    static bool CartonReady(string shape)=>false;
    static int Order(Apparel item)=>0;
    static bool HeadCover(Apparel item)=>item.Hat;
    static bool IsRigidFit(Item item)=>true;
    static bool IsOpaqueCoverMaterial(Mat material,bool masks)=>true;
    static bool OpaqueCloth(string material)=>false;
    static PrintArt FrontArt(Apparel item,Pawn pawn)=>default;
    static string MissingReason(Pawn pawn,Apparel item,List<Apparel> selected,string shape)=>null;
    static string MissingReason(Pawn pawn,Apparel item,string shape)=>null;
    static string RegistrationFailure(string id)=>"unregistered";
    static int CacheBuilds;
    internal static bool Enabled=true;
    internal static bool Scoped(Pawn p)=>p!=null&&p.def==PlaybackMod.Race;
    static readonly Dictionary<string,Asset> assets=new();
    static readonly HashSet<Apparel> pendingItems=new(), refused=new();
    internal static void Register(Apparel item)=>assets[item.def.defName]=new(){Mount=item.Mount?new MountData():null};
    internal static void WaitFor(Apparel item,bool noCapacity=false){
        pendingItems.Add(item);
        if(noCapacity)refused.Add(item);else refused.Remove(item);
    }
    internal static void Ready(Apparel item,bool deliver=true) {
        pendingItems.Remove(item);refused.Remove(item);
        if(deliver)ClothingWarmMenu59.Deliver(item);
    }
    sealed record Supply(bool Pending,bool Retry);
    static void Build(Pawn p,List<Apparel> shown,IReadOnlyList<Apparel> worn,string shape,Part bodyPart,Outfit state) {
        state.WaitingForFit=false;state.RetryAfter=int.MaxValue;state.AutoFailure=false;state.FailedItem=null;
        state.Items=shown.Select(item=>new Item{Apparel=item,Asset=assets[item.def.defName],
            Part=new(){Label=item.Label,anchor=item.Hat?"head":"body"}}).ToArray();
        state.MountedItems=state.Items.Where(i=>i.Apparel.Mount).ToArray();
        state.StowedMounts=state.MountedItems.Select(i=>new WornMount(i.Apparel)).ToArray();
        state.Envelopes=shown.Where(i=>!i.Hat).Select(i=>new GarmentEnvelope59{Label=i.Label}).ToArray();
        state.Hands=state.MountedItems.FirstOrDefault() is {} mount?new(){Label=mount.Apparel.Label}:null;
        state.HasHeadgear=shown.Any(i=>i.Hat);state.Shape=shape;state.AgeYears=p.ageTracker.AgeBiologicalYears;
        state.Hair=p.story.hairDef.defName;state.Gender=p.gender;
        /*FIT_CHANGED*/
        foreach(var item in shown.OrderBy(i=>i.Hat)){
            if(!pendingItems.Contains(item))continue;
            var fit=new Supply(true,refused.Contains(item));
            if(!fit.Retry)ClothingWarmMenu59.Attach(item,fitChanged);
            if(item.Hat){
                var pending=fit;
                /*HEAD_PENDING*/
                break;
            }
            /*PANEL_PENDING*/
        }
    }
    internal static int FixtureBuilds=>CacheBuilds;
    internal static Action CaptureResourceRetirement(Pawn pawn,Apparel item){
        var part=Get(pawn).DrawItems.Single(i=>i.Apparel==item).Part;
        return ()=>part.mesh=null;
    }
    internal static void RemoveDrawResource(Pawn pawn,Apparel item)=>Get(pawn).DrawItems.Single(i=>i.Apparel==item).Part.mesh=null;
    internal static string[] Drawn(Pawn pawn)=>Get(pawn).DrawItems.Where(i=>i.Part!=null).Select(i=>i.Part.Label).ToArray();
    internal static bool Extra(Pawn pawn,Apparel item)=>DrawNativeEquipment(new ThingComp{parent=item});
}
