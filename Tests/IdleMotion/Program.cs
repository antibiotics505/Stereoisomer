using SharedFigureRuntime;

if(args.Contains("--long-save"))return LongTimeline.Compare();

const int Seed = 17;
int failures = 0;

void Check(string name, bool passes) {
    Console.WriteLine($"{(passes ? "PASS" : "FAIL")} {name}");
    if (!passes) failures++;
}

var idle = new IdleMotion();
idle.Sample(1, true, false, Seed);
Check("active actor starts without an idle pulse scheduled", float.IsPositiveInfinity(idle.Next));
idle.Sample(1, true, true, Seed);
float scheduled = idle.Next;
Check("same-time stop schedules the first quiet pulse", idle.Quiet && scheduled >= 5.5f && scheduled <= 8.5f);
idle.Sample(1, true, true, Seed);
Check("duplicate quiet draw preserves the schedule", idle.Next == scheduled && idle.Pulses == 0);
idle.Sample(1, true, false, Seed);
Check("same-time cancellation disarms the schedule", !idle.Quiet && float.IsPositiveInfinity(idle.Next));

idle = new IdleMotion();
float t = 0;
for (int i = 0; i < 200; i++) {
    t = i * .05f;
    idle.Sample(t, true, true, Seed);
    if (MathF.Abs(idle.Amount) > .04f) break;
}
float start = idle.Start, amount = idle.Amount, secondary = idle.Secondary;
Check("fixture reaches a live pulse", start >= 0 && MathF.Abs(amount) > .04f);
idle.Sample(t, true, false, Seed);
Check("activity changes without advancing or snapping a live pose",
    !idle.Quiet && idle.Start == start && idle.Amount == amount && idle.Secondary == secondary);
idle.Sample(t, true, false, Seed);
Check("paused duplicate leaves both pose channels frozen", idle.Amount == amount && idle.Secondary == secondary);
float halfway = t + .06f;
float phase = (halfway - start) * (.7f / idle.Duration);
float expected = IdleMotion.Clip(phase) * idle.Scale * .5f;
idle.Sample(halfway, true, false, Seed);
Check("fade starts at the observed cancellation", MathF.Abs(idle.Amount - expected) < 1e-5f);
idle.Sample(t + .13f, true, false, Seed);
Check("fade finishes on schedule without another pulse",
    idle.Start < 0 && idle.Amount == 0 && idle.Secondary == 0 && idle.Pulses == 1);

idle = new IdleMotion();
idle.Sample(t + .13f, true, true, Seed);
idle.Sample(t + .13f, false, true, Seed);
Check("ineligible redraw clears a pending pulse", !idle.Quiet && float.IsPositiveInfinity(idle.Next));
idle.Sample(0, true, true, Seed);
Check("new time domain starts with a fresh quiet gap", idle.Start < 0 && idle.Next >= 4.5f && idle.Next <= 7.5f);
// A second cancellation while the first fade is in progress must not restore amplitude.
idle = new IdleMotion();
for (int i = 0; i < 200; i++) {
    t = i * .05f;
    idle.Sample(t, true, true, Seed);
    if (MathF.Abs(idle.Amount) > .04f) break;
}
idle.Sample(t + .01f, true, false, Seed);
idle.Sample(t + .06f, true, false, Seed);
idle.Sample(t + .07f, true, true, Seed);
float beforeToggle = idle.Amount, delayedBeforeToggle = idle.Secondary;
idle.Sample(t + .07f, true, false, Seed);
Check("repeated activity edge preserves both partially faded channels",
    !idle.Quiet && idle.Amount == beforeToggle && idle.Secondary == delayedBeforeToggle);
idle.Sample(t + .14f, true, false, Seed);
Check("repeated cancellation keeps the original fade deadline", idle.Start < 0 && idle.Amount == 0 && idle.Secondary == 0);
return failures == 0 ? 0 : 1;
