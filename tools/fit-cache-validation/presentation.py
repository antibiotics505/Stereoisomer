"""Run the public pawn figure selection and outfit presentation code with a controlled fit supplier."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
UAT = "5126839fd92cb984569fc9a7d41723572f21e9ce"
UAT_CORE = "00096011a00ba23bb57d876812c9c96cce39c1aa"
BEFORE = "94cd7cbb3beacb9f222418ff9a38eb7827100b41"
BEFORE_CORE = "0595f324c7db3fbe64c6df9b73d07ee444aca186"


def declaration(code, start):
    """Copy one full C# declaration, including expression-bodied or single-line members."""
    pattern = re.compile(r"^( *)" + re.escape(start), re.M)
    found = list(pattern.finditer(code))
    if len(found) != 1:
        raise ValueError(f"Expected one declaration {start!r}, found {len(found)}")
    i = found[0].start()
    indentation = found[0].group(1)
    lines = code[i:].splitlines()
    # Public sources use a closing brace aligned with the declaration start.
    if lines[0].rstrip().endswith((";", "}")):
        return lines[0] + "\n"
    for n, line in enumerate(lines[1:], 1):
        if line == indentation + "}" or ("=>" in lines[0] and line.rstrip().endswith(";")) or (lines[0].find("{") < 0 and
                not any("{" in x.split("//")[0] for x in lines[:n]) and line.rstrip().endswith(";")):
            return "\n".join(lines[:n+1]) + "\n"
    raise ValueError(f"Unterminated {start!r}")


def cmd(*args, **kw):
    return subprocess.check_output([str(a) for a in args], text=True, **kw)


def execute(path, dotnet, major):
    proc = subprocess.run([dotnet,"build",str(path/"Runner.csproj"),"-c","Release","--nologo","-v","quiet"],
                          text=True, capture_output=True, timeout=90)
    if proc.returncode:
        raise RuntimeError(proc.stdout + proc.stderr)
    return json.loads(cmd(dotnet, path/f"bin/Release/net{major}.0/Runner.dll", timeout=30))


def stage(tmp, args, version):
    path = tmp / version
    path.mkdir()
    digest = {}
    base_core,base_caller=(UAT_CORE,UAT) if version=="uat" else (BEFORE_CORE,BEFORE)
    def read(name, core=False):
        repo = args.core if core else args.caller
        ref = (base_core if core else base_caller) if version in ("before","uat") else (args.core_ref if core else args.caller_ref)
        f = ("SharedCore/Source/" if core else "Source/") + name
        data = cmd("git","-C",repo,"show",ref+":"+f) if ref else (repo / f).read_text()
        digest[f] = hashlib.sha256(data.encode()).hexdigest()
        return data
    rule = read("ApparelVisualRules59.cs")
    (path/"Rules.cs").write_text(rule)
    def members(code, *names):
        return "".join(declaration(code,n) for n in names)
    cl = read("Clothing59.cs")
    carton = read("CartonCompatibility59.cs")
    playback = read("Playback.cs")
    head = read("HeadwearRuntime59.cs")
    equip = read("EquipmentMount59.cs")
    vis = read("ApparelVisibility59.cs")
    m = read("ClothingWarmMenu59.cs")
    sheet = read("SheetFitWork59.cs") if version!="uat" else ""
    owner = read("PawnFigureOwnership.cs",True)
    facade = read("ConsumerContractsV1.cs",True)

    chunks = {"Clothing59": members(cl, "public static bool Fallback(", "static Outfit Get(",
                "static bool RefreshOutfit(", "public static bool CanDraw(", "public static bool HeadgearAdapted(",
                "internal static Part WornHeadwearPart(", "internal static GarmentEnvelope59[] FigureEnvelopes(",
                "public static HandPlacement.Result HandPlacementFor(") +
              members(carton,"sealed record NativeOutfit(", "static void ResolveAppearance(",
                "internal static string RenderedStyle(", "internal static List<Apparel> RenderedApparel(",
                "internal static bool AllowsNativeRequest(", "internal static bool ShowsNativeItem(",
                "internal static bool SkipsHead(", "static bool RejectedFit(") +
              members(equip,"internal static WornMount[] StowedApparel(", "static bool DrawNativeEquipment(", "internal static EquipmentGrips ResolveEquipmentHands("),
        "ApparelVisibility59": members(vis,"public sealed class Selection {", "static bool AppendRequests(",
            "internal static bool VisibleNative(", "public static Selection Resolve(", "internal static Selection ResolveStyles(",
            "public static Selection Get("),
        "PlaybackMod": members(playback,"static void RegisterSharedFigure(","static void DrawOwnedFigure("),
        "HeadwearRuntime59": members(head,"public static void Begin("),
        "ClothingWarmMenu59": members(m,"static void EnterLoadQueue(","static void LeaveLoadQueue(","static void DidQueueLoad(", "static void EndMenuWork(", "static void SyncGame("),
        "PawnFigureOwnership": members(owner,"internal sealed class Registration(", "internal static object Register(",
            "static Registration GetProvider(", "static bool Eligible(", "static FigureMode Select(", "static void Draw(", "internal static bool Owns("),
        "AutomaticClothingFit59": members(sheet,"internal static void CancelSheets(") if sheet else ""
    }
    # Keep the exact callback installed by Build, and the actual pending/retry decisions
    # for a panel row and a standing/downed head item. Geometry supply is the fixture boundary.
    if sheet:
        fit_changed = re.search(r"^ *Action fitChanged=.*?;\s*$", cl, re.M)[0]
        head_pending = re.search(r"^ *if\(pending!=null\)\{state.WaitingForFit=true;.*$", cl, re.M)[0]
    else:
        callback = re.search(r"fitOutfit,item.FitBasisId,(state.PrivateFitChanged.*?),track\?",cl)[1]
        fit_changed = "Action fitChanged="+callback+";"
        # The UAT sheet path is synchronous. Only its genuinely asynchronous panel path is exercised.
        head_pending = 'throw new InvalidOperationException("UAT has no detached sheet request");'
    panel = declaration(cl, "if(fit.Pending){")
    build = (HERE/"PresentationHost.cs").read_text()
    build = build.replace("/*FIT_CHANGED*/", fit_changed).replace("/*PANEL_PENDING*/", panel).replace("/*HEAD_PENDING*/",head_pending)
    if "static bool HoldsMount(" in equip:
        chunks["Clothing59"] += members(equip,"static bool HoldsMount(", "static bool MountVisible(")
    else:
        # The earlier Pose method contains these two predicates inline.
        pose = declaration(equip,"public bool Pose(FigureFrame")
        held = re.search(r"held=(.*?);",pose,re.S)[1]
        hidden = re.search(r"if\(([^\n]*frame.Carried[^\n]*)\)return false;",pose)[1]
        chunks["Clothing59"] += f"static bool HoldsMount(FigureFrame frame){{var p=frame.Pawn;return {held};}}\n"
        chunks["Clothing59"] += f"static bool MountVisible(FigureFrame frame,bool held){{var p=frame.Pawn;return !({hidden});}}\n"
    if "OutfitPresentation59<Outfit>" in cl:
        (path/"OutfitPresentation59.cs").write_text(read("OutfitPresentation59.cs"))
        chunks["Clothing59"] += members(cl, "static Outfit Published(", "static void ReleaseOutfit(", "static bool CanRetain(", "static void HoldPresentation(", "static bool LiveApparel(",
            "static Outfit NativeFirstFrame(", "static bool NeedsRefresh(", "static void BuildAppearance(", "static void DetachedFitReady(",
            "internal static void ObserveHeadVisibility(", "internal static bool HeadgearVisible(", "internal static bool HairVisible(")
        chunks["AutomaticClothingFit59"] += declaration(sheet,"internal static long PresentationEpoch")
    outfits = re.search(r"^ *static readonly ConditionalWeakTable<Pawn,Outfit[^;]+ outfits=new\(\);",cl,re.M)[0]
    outfit_fields = cl[cl.index(" sealed class Outfit {"):cl.index(" static readonly Dictionary<string,Asset> assets=")]
    chunks["Clothing59"] += outfits + "\n" + outfit_fields
    section = cl[cl.index(" public static void Draw(FigureFrame f,Matrix4x4 root){"):]
    draw = section[section.index("  foreach(var item in outfit.DrawItems){"):section.index("   drawMesh=FinalGarmentMesh(")]
    build = build.replace("/*DRAW_PREFIX*/",draw)
    chunks["Clothing59"] += declaration(cl,"const string RejectedOriginalVariant=")

    flags = []
    if "WearRevision(" in carton:
        runtime = read("ApparelRuntime.cs",True)
        # Compile the public slot resolver and wear chronology; the fixture supplies game types
        # and calls the real native Wear postfix after changing a synthetic worn list.
        start = runtime.index("    sealed record Slot(")
        fields = runtime[start:runtime.index("    static ApparelRuntime()")]
        slot_members = members(runtime,"static void AfterWear(", "internal static void RegisterSlot(",
            "internal static int Revision(", "internal static long WearRevision(", "internal static void Register(",
            "internal static IReadOnlyDictionary<Apparel,string> ResolveSlots(", "internal static string SlotFailure(")
        (path/"SlotRuntime.cs").write_text(
            "using System.Collections.Concurrent;\nusing System.Runtime.CompilerServices;\n"
            "using Pawn_ApparelTracker = RatkinFacePlaybackTest.ApparelTracker;\nnamespace RatkinFacePlaybackTest;\n"
            "static partial class SharedApparel {\n"+fields+slot_members+"}\n")
        flags.append("SLOT_CHRONOLOGY")
    if version=="uat":
        flags.append("FILE_CACHE_UAT")
    (path/"Host.cs").write_text(build)
    preamble = "using Color = System.String;\nusing System.Runtime.CompilerServices;\nnamespace RatkinFacePlaybackTest;\n"
    core_registration = declaration(facade,"public sealed class FigureRegistrationV1")
    actual = preamble+core_registration+"\n".join("static partial class "+n+" {\n"+body+"}\n" for n,body in chunks.items())
    (path/"Decisions.cs").write_text(actual)
    shutil.copy2(HERE/"PresentationChecks.cs",path)
    major = int(cmd(args.dotnet,"--version").split(".")[0])
    (path/"Runner.csproj").write_text(f'<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net{major}.0</TargetFramework><OutputType>Exe</OutputType><ImplicitUsings>enable</ImplicitUsings><WarningLevel>0</WarningLevel><DefineConstants>{";".join(flags)}</DefineConstants></PropertyGroup></Project>')
    (path/"NuGet.Config").write_text('<configuration><packageSources><clear /></packageSources></configuration>')
    rows = execute(path,args.dotnet,major)
    fingerprint = hashlib.sha256()
    for file in sorted(path.glob("*.cs")):
        fingerprint.update(file.name.encode() + b"\0" + hashlib.sha256(file.read_bytes()).digest())
    return dict(revision=[(base_core if version in ("before","uat") else (args.core_ref or cmd("git","-C",args.core,"rev-parse","HEAD").strip())),
                          (base_caller if version in ("before","uat") else (args.caller_ref or cmd("git","-C",args.caller,"rev-parse","HEAD").strip()))],
                compiledProjectHash=fingerprint.hexdigest(), sourceFiles=digest, scenarios=rows,
                fromWorkingTree=version=="candidate" and not(args.core_ref and args.caller_ref))


def negative_controls(path, dotnet):
    major = int(cmd(dotnet,"--version").split(".")[0])
    controls = [
        ("flash-on-wait", "Decisions.cs", "bool hold=draft.WaitingForFit&&CanRetain(owner.Displayed,draft);",
         "bool hold=false;", "body_head_equipment", "body pending holds entire published outfit"),
        ("ignore-generation", "OutfitPresentation59.cs", "&&owner.generation==ticket", "",
         "rapid_swap", "obsolete callback cannot dirty or rebuild current generation"),
        ("ignore-queue-cancel", "Decisions.cs", "++PresentationEpoch;", "// deliberately dropped",
         "queue_cancel_no_callback", "cleared queue with no callback rebuilds current target"),
        ("skip-resource-check", "Decisions.cs", "if(!CanRetain(prior,owner.Requested))", "if(false)",
         "mesh_lost_mid_hold", "lost mesh during wait withdraws invalid snapshot"),
        ("reuse-prior-game", "OutfitPresentation59.cs", "publication=null;", "// deliberately retain previous session",
         "load", "loaded game cannot display prior game on reused pawn object"),
        ("invent-or-replay-hidden-mount", "Host.cs",
         "if(!item.HasMountPose||!MountVisible(f,item.LastHeld)||HoldsMount(f)!=item.LastHeld)continue;", "",
         "retained_mount_visibility", "a carried actor cannot replay a removed mount"),
        ("use-detached-equipment", "Decisions.cs", "if(!LiveApparel(frame.Pawn,outfit,item.Apparel))continue;", "",
         "body_head_equipment", "removed equipment has no live stow/grip/pose ownership"),
    ]
    if (path/"SlotRuntime.cs").exists():
        controls.extend([
            ("ignore-uat-wear-revision","Decisions.cs","state.SlotWearRevision!=SharedApparel.WearRevision(p)||","",
             "slot_chronology","rewear of same item invalidates slot winner"),
            ("treat-frozen-slot-loser-as-live","Decisions.cs","!shown.Frozen||shown.LiveShown.Contains(item)",
             "!shown.Frozen||ApparelVisibility59.Get(p).Visible.Contains(item)",
             "slot_chronology","still-worn slot loser owns no live equipment or extras during hold"),
            ("ignore-first-slot-filter","Decisions.cs","Native=draft.Native,",
             "Native=draft.Native with { Visible=draft.Native.Worn },",
             "slot_chronology","first native frame filters rejected slot"),
        ])
    result = {}
    for name, file, pattern, replacement, case, oracle in controls:
        target = path/file
        original = target.read_text()
        if original.count(pattern) != 1:
            raise RuntimeError(f"Cannot apply negative control {name} exactly once")
        try:
            target.write_text(original.replace(pattern,replacement))
            observed = execute(path,dotnet,major)[case]["Failures"]
            if oracle not in observed:
                raise RuntimeError(f"Negative control {name} escaped oracle {oracle!r}: {observed}")
            result[name] = dict(scenario=case, actualFailures=observed, expectedFailure=oracle)
        finally:
            target.write_text(original)
    return result


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--core",type=Path,default=HERE.parents[1])
    ap.add_argument("--caller",type=Path,required=True)
    ap.add_argument("--uat",action="store_true",help="Also test the public file-cache UAT with its native panel handoff")
    ap.add_argument("--core-ref")
    ap.add_argument("--caller-ref")
    ap.add_argument("--dotnet",default="dotnet")
    ap.add_argument("--output",type=Path)
    args=ap.parse_args()
    versions=("before","candidate","uat") if args.uat else ("before","candidate")
    with tempfile.TemporaryDirectory(prefix="fit-presentation-") as t:
        data={v:stage(Path(t),args,v) for v in versions}
        for case, row in data["candidate"]["scenarios"].items():
            if row["Failures"]:
                raise RuntimeError(f"Candidate {case}: {row['Failures']}")
        if args.uat and data["uat"]["scenarios"]["slot_chronology"]["Failures"]:
            raise RuntimeError("UAT slot chronology control failed")
        required = {"body_head_equipment":"body pending holds entire published outfit",
                    "rapid_swap":"late B cannot publish under second A",
                    "queue_cancel_no_callback":"cleared queue with no callback rebuilds current target",
                    "first_frame":"first native snapshot exposes no partial custom mesh",
                    "cancel":"completion from cancelled request cannot replace visible outfit"}
        for case, label in required.items():
            if label not in data["before"]["scenarios"][case]["Failures"]:
                raise RuntimeError(f"Pinned pre-fix control no longer reproduces {case}: {label}")
        data["negativeControls"] = negative_controls(Path(t)/"candidate",args.dotnet)
    for version in versions:
        seen = data[version]["scenarios"].values()
        data[version]["counts"] = dict(scenarios=len(seen), assertions=sum(len(s["Checks"]) for s in seen),
                                       failedAssertions=sum(len(s["Failures"]) for s in seen))
    data["scope"] = (
        "Actual provider registration/route and frame ownership, production outfit refresh, native request filters, "
        "headwear shell selection, stow and grip ownership, per-garment draw loop through color, head visibility "
        "and mount pose, queue/load cancellation and observer invalidation. Engine meshes, draw calls after "
        "final garment selection, graphics, input jobs, fit supplier and host patch dispatch use typed fixtures. "
        "No commercial assemblies, pixels, GPU capture or frame-time claims.")
    report=json.dumps(data,indent=2)
    if args.output: args.output.write_text(report+"\n")
    print(report)


if __name__=="__main__":
    main()
