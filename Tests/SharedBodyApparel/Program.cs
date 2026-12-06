using HarmonyLib;
using RimWorld;
using SharedFigureRuntime;
using Verse;

var body = new BodyDef();
ThingDef Race(string name, BodyDef shared) =>
    new() { defName = name, category = ThingCategory.Pawn, race = new() { body = shared } };
var a = Race("A", body);
var b = Race("B", body);
var foreign = Race("C", new BodyDef());
DefDatabase<ThingDef>.AllDefsListForReading.AddRange([a, b, foreign]);
var item = new Apparel { def = new() };
var worn = new Apparel { def = new() };
ApparelRuntime.RegisterSlot("fixture.exclusive", true, null);
ApparelRuntime.RegisterSlot("fixture.shared", false, null);
bool enabledA = true, enabledB = true, conflictB = false;
void Register(ThingDef race, Func<bool> enabled, Func<bool> conflict) =>
    ApparelRuntime.Register(race, enabled,
        def => [conflict() || def == item.def ? "fixture.exclusive" : "fixture.shared"], (_, _) => {});
Register(a, () => enabledA, () => true);
Register(foreign, () => true, () => false);
bool Body(BodyDef bodyDef, bool native = true) {
    ApparelUtility.Postfix(item.def, worn.def, bodyDef, ref native);
    return native;
}
const string Exclusive = "exclusive-slot-conflict";
string Failure(ThingDef race) => ApparelRuntime.SlotFailure(new Pawn { def = race }, item, [worn]);
int fails = 0;
void Check(string name, bool pass) {
    Console.WriteLine($"{(pass ? "PASS" : "FAIL")} {name}");
    if (!pass) fails++;
}
Check("unregistered sibling preserves native permission", Body(body) && Failure(a) == Exclusive && Failure(b) == null);
Register(b, () => enabledB, () => conflictB);
Check("sibling disagreement preserves native permission and distinct pawn results", Body(body) && Failure(a) == Exclusive && Failure(b) == null);
conflictB = true;
Check("unanimous enabled siblings veto only their own body", !Body(body) && Body(foreign.race.body) && Failure(a) == Exclusive && Failure(b) == Exclusive);
enabledB = false;
Check("disabled second profile abstains and clears only its pawn result", Body(body) && Failure(a) == Exclusive && Failure(b) == null);
enabledB = true;
enabledA = false;
Check("disabled first profile leaves the second pawn conflict intact", Body(body) && Failure(a) == null && Failure(b) == Exclusive);
enabledB = false;
Check("existing native denial survives even when both profiles abstain", !Body(body, false) && Failure(a) == null && Failure(b) == null);
return fails == 0 ? 0 : 1;

// The fixture supplies definitions and dispatches the registered Harmony postfix.
// Grouping races, testing conflicting slots and choosing a provider are production code.
namespace IsoRim { class FigureFrame {} }
namespace UnityEngine { struct Matrix4x4 {} }
namespace Verse {
    class StaticConstructorOnStartup : Attribute {}
    enum ThingCategory { Item, Pawn }
    class BodyDef {}
    class RaceProperties { public BodyDef body; }
    class ThingDef { public ThingCategory category; public RaceProperties race; public string defName; }
    class Pawn { public ThingDef def; }
    static class DefDatabase<T> { public static readonly List<T> AllDefsListForReading = new(); }
    static class LongEventHandler { public static void ExecuteWhenFinished(Action callback) => callback(); }
}
namespace RimWorld {
    class Apparel { public ThingDef def; }
    static class ApparelUtility {
        internal delegate void BodyCheck(ThingDef first, ThingDef second, BodyDef body, ref bool result);
        internal static BodyCheck Postfix;
        public static bool CanWearTogether(ThingDef first, ThingDef second, BodyDef body) => true;
    }
}
namespace HarmonyLib {
    static class AccessTools {
        public static System.Reflection.MethodInfo Method(Type type, string name, Type[] args) => type.GetMethod(name, args);
    }
    record HarmonyMethod(Type Type, string Name);
    class Harmony {
        public Harmony(string id) {}
        public void Patch(System.Reflection.MethodInfo method, HarmonyMethod postfix) {
            if (method.DeclaringType != typeof(ApparelUtility) || method.Name != nameof(ApparelUtility.CanWearTogether))
                throw new InvalidOperationException("Unexpected host hook");
            var hook = postfix.Type.GetMethod(postfix.Name, System.Reflection.BindingFlags.Static | System.Reflection.BindingFlags.NonPublic);
            ApparelUtility.Postfix = hook.CreateDelegate<ApparelUtility.BodyCheck>();
        }
    }
}
