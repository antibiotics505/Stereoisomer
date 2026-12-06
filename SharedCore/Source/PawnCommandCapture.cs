using Verse;
using Waylith.Rendering;

namespace SharedFigureRuntime {
    internal sealed class PawnCommandCapture {
        readonly List<MeshDrawCommand> commands = new();
        readonly DrawPropertyArena properties = new(128);
        bool inFlight;
        internal static object Open() => new PawnCommandCapture();

        internal static bool TryDraw(object capture, Pawn actor, Func<Pawn,bool> draw,
            Func<IReadOnlyList<MeshDrawCommand>, DrawPropertyArena, bool> submit) =>
            ((PawnCommandCapture)capture).Capture(actor, draw, submit);

        bool Capture(Pawn actor, Func<Pawn,bool> draw,
            Func<IReadOnlyList<MeshDrawCommand>,DrawPropertyArena,bool> submit) {
            if (inFlight || actor == null || actor.Spawned || MeshDrawSubmission.IsCapturing) return false;
            inFlight = true;
            try {
                using (MeshDrawSubmission.BeginCapture(commands))
                using (MeshDrawSubmission.UsePropertyArena(properties)) {
                    if (!draw(actor) || commands.Count == 0) return false;
                }
                return submit(commands,properties);
            } finally {
                commands.Clear();
                properties.Clear();
                inFlight = false;
            }
        }
    }
}