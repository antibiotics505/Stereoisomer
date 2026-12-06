namespace SharedFigureRuntime;

// Short breathing-like accents, in game seconds. Randomness is per actor and
// advances only on scheduling, never once per rendered frame or via global RNG.
internal sealed class IdleMotion {
 public float Amount{get;private set;} public float Secondary{get;private set;}
 public int Pulses{get;private set;}
 public float Start=>(float)start; public float Duration{get;private set;}
 public float Scale{get;private set;} public float Next=>(float)next;
 public bool Quiet{get;private set;}
 uint random;bool initialized,seeded,fading;
 const double TicksPerSecond=60;
 double time,lastTick,fadeStart,start=-1,next=double.PositiveInfinity;
 public void Reset(){initialized=false;start=-1;Amount=Secondary=0;Quiet=false;next=double.PositiveInfinity;}
 float Random01(){random^=random<<13;random^=random>>17;random^=random<<5;return (random>>8)*(1f/16777216f);}
 static float Smooth(float x){x=Math.Clamp(x,0,1);return x*x*(3-2*x);}
 public void Sample(double now,bool eligible,bool quiet,int seed){
  // Recover a whole tick only if it reproduces the supplied seconds exactly.
  // External seconds clocks keep their own precision between those samples.
  double nearest=Math.Round(now*TicksPerSecond);
  SampleAt(now,nearest/TicksPerSecond==now?nearest:double.NaN,eligible,quiet,seed);
 }
 internal void SampleTicks(double tick,bool eligible,bool quiet,int seed)=>
  SampleAt(tick/TicksPerSecond,tick,eligible,quiet,seed);

 void SampleAt(double now,double tick,bool eligible,bool quiet,int seed){
  if(!double.IsFinite(now)||!eligible){Reset();return;}
  double elapsed=double.IsFinite(tick)&&double.IsFinite(lastTick)
      ?(tick-lastTick)/TicksPerSecond:now-time;
  time=now;lastTick=tick;
  if(!seeded){random=unchecked((uint)seed*747796405u+2891336453u);if(random==0)random=1;seeded=true;}
  if(!initialized||elapsed<0||elapsed>.25){
   initialized=true;start=-1;Amount=Secondary=0;Quiet=quiet;fading=false;next=quiet?now+4.5f+3f*Random01():double.PositiveInfinity;return;
  }
  // The caller may change activity and draw again at the same simulation time.
  if(elapsed==0&&quiet==Quiet)return;
  if(!quiet&&Quiet){
   if(!fading){fadeStart=now;fading=true;}
   next=double.PositiveInfinity;
  }
  if(quiet&&!Quiet)next=now+4.5f+3f*Random01();
  Quiet=quiet;
  if(start>=0&&now>=start+Duration){
   double end=start+Duration;start=-1;
   if(quiet)next=end+4.5f+3f*Random01();
  }
  // Comparable average cadence to DG's ear flick (128 ticks,30% chance),
  // with a bounded quiet gap and our own smooth one-second spring waveform.
  if(quiet&&start<0&&now>=next){start=next;Duration=.90f+.20f*Random01();Scale=.50f+.15f*Random01();fading=false;Pulses++;}
  float fade=fading?1-Smooth((float)(now-fadeStart)/.12f):quiet?1:0;
  if(fade==0)start=-1;
  float t=start<0?-1:(float)(now-start)*(.7f/Duration);
  Amount=start<0?0:Clip(t)*Scale*fade;
  Secondary=start<0?0:Clip(t-.045f)*Scale*fade;
 }

 internal static object Create()=>new IdleMotion();
 internal static void Reset(object state)=>((IdleMotion)state).Reset();
 internal static (float,float,int,float,float,float,float,bool) Sample(object state,float now,bool eligible,bool quiet,int seed){
  var motion=(IdleMotion)state;
  motion.Sample(now,eligible,quiet,seed);
  return (motion.Amount,motion.Secondary,motion.Pulses,motion.Start,motion.Duration,motion.Scale,motion.Next,motion.Quiet);
 }
 internal static float Clip(float t){
  if(t<=0||t>=.7f)return 0;
  ReadOnlySpan<float> times=[0,.10f,.23f,.36f,.50f,.70f];
  ReadOnlySpan<float> values=[0,-.22f,.10f,-.04f,.015f,0];
  for(int i=1;i<times.Length;i++)if(t<=times[i]){float a=(t-times[i-1])/(times[i]-times[i-1]);a=a*a*(3-2*a);return values[i-1]+(values[i]-values[i-1])*a;}
  return 0;
 }
}
