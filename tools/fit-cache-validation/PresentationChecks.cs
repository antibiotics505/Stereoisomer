using System.Text.Json;

namespace RatkinFacePlaybackTest;

static class PresentationChecks {
    static int itemId,pawnId;
    static Apparel Item(string id,bool hat=false,bool mount=false,string def=null,bool registered=true) {
        var item=new Apparel{thingIDNumber=++itemId,Label=id,DrawColor=id+"/dye",Hat=hat,Mount=mount,
            def=new(){defName=def??id,apparel=new(){layers=[hat?ApparelLayerDefOf.Overhead:ApparelLayerDefOf.Shell],
                bodyPartGroups=[hat?BodyPartGroupDefOf.UpperHead:BodyPartGroupDefOf.Torso]}}};
        if(registered)Clothing59.Register(item);
        return item;
    }
    static Pawn Pawn()=>new(){thingIDNumber=++pawnId};
    static void Wear(Pawn pawn,params Apparel[] items) {
#if SLOT_CHRONOLOGY
        var additions=items.Where(a=>!pawn.apparel.WornApparel.Contains(a)).ToArray();
#endif
        foreach(var old in pawn.apparel.WornApparel)if(!items.Contains(old))old.Wearer=null;
        foreach(var item in items)item.Wearer=pawn;
        pawn.apparel.WornApparel=items.ToList();
#if SLOT_CHRONOLOGY
        foreach(var added in additions)SharedApparel.Worn(pawn,added);
#endif
    }
    sealed record Frame(string Mode,bool CanDraw,string[] Shown,string[] DrawParts,string Shell,string[] Mounted,string[] Envelopes,string[] WorkerNative,string[] Portrait,
        string[] SubmittedParts,string[] SubmittedColors,string[] Remembered,string[] LiveMountPose,string LiveGrip,
        bool HostSubmitted,bool WeaponObserved,string[] WornExtras,float[] WorldX);
    static Frame Sample(Pawn p,params Apparel[] probes)=>SampleFrame(p,new FigureFrame{Pawn=p},probes);
    static Frame SampleFrame(Pawn p,FigureFrame live,params Apparel[] probes) {
        Time.frameCount++;
        var mode=PawnFigureOwnership.Route(p).ToString();
        bool draw=Clothing59.CanDraw(p);
        var shown=Clothing59.RenderedApparel(p).Select(i=>i.Label).ToArray();
        string[] mesh=Clothing59.Drawn(p);
        var shell=HeadwearRuntime59.SelectedShell(live);
        LooseApparel59.Remembered.Clear();Clothing59.PoseQueries.Clear();
        var faces=Clothing59.DrawPrefix(live);var grip=Clothing59.ResolveEquipmentHands(live,default);
        int observations=WeaponEquipment59.Observations;
        PlaybackMod.Submitted=false;
        PawnFigureOwnership.FigurePass(live);
        var mounted=Clothing59.StowedApparel(p).Select(i=>i.Item.Label).ToArray();
        var envelopes=Clothing59.FigureEnvelopes(p).Select(i=>i.Label).ToArray();
        // Run the native-node consumer on an actual different managed thread.
        string[] native=Task.Run(()=>{
            UnityData.IsInMainThread=false;
            try{return probes.Where(i=>ApparelVisibility59.NativeNode(p,i,false)).Select(i=>i.Label).ToArray();}
            finally{UnityData.IsInMainThread=true;}
        }).GetAwaiter().GetResult();
        var portrait=probes.Where(i=>ApparelVisibility59.NativeNode(p,i,true)).Select(i=>i.Label).ToArray();
        var extras=probes.Where(a=>ReferenceEquals(a.Wearer,p)&&Clothing59.ShowsNativeItem(p,a)).Select(a=>a.Label).ToArray();
        return new(mode,draw,shown,mesh,shell,mounted,envelopes,native,portrait,
            faces.Select(x=>x.Label).ToArray(),faces.Select(x=>x.Color).ToArray(),LooseApparel59.Remembered.ToArray(),
            Clothing59.PoseQueries.ToArray(),grip.Item?.Label,PlaybackMod.Submitted,WeaponEquipment59.Observations>observations,extras,faces.Select(x=>x.WorldX).ToArray());
    }
    sealed class Observation {
        public List<object> Checks {get;}=[];
        public List<string> Failures {get;}=[];
        public void Check(string label,bool good,object observed) {
            Checks.Add(new {label,pass=good,observed});
            if(!good)Failures.Add(label);
        }
        public void Human(string label,Frame f,params Apparel[] expected) {
            var ids=expected.Select(i=>i.Label).ToArray();
            Check(label,f.Mode=="Human"&&f.CanDraw&&f.DrawParts.SequenceEqual(ids)&&f.Shown.SequenceEqual(ids)&&
                    f.SubmittedParts.SequenceEqual(ids)&&f.HostSubmitted&&
                    f.Shell==expected.FirstOrDefault(i=>i.Hat)?.Label&&
                    f.Envelopes.SequenceEqual(expected.Where(i=>!i.Hat).Select(i=>i.Label)),f);
        }
        public void Native(string label,Frame f,params Apparel[] expected) {
            var ids=expected.Select(i=>i.Label).ToArray();
            Check(label,f.Mode=="Card"&&f.WorkerNative.SequenceEqual(ids)&&f.Portrait.SequenceEqual(ids),f);
            Check(label+" leaves native figure and equipment in host ownership",
                !f.HostSubmitted&&!f.WeaponObserved&&f.SubmittedParts.Length==0,f);
        }
    }
    static void HeadwearAndCommit(Observation r) {
        var p=Pawn();var a=Item("old-coat");var oldHat=Item("old-hat",hat:true);var oldMount=Item("old-grip",mount:true);
        var b=Item("new-coat");var newHat=Item("new-hat",hat:true);var newMount=Item("new-grip",mount:true);
        Apparel[] probe=[a,oldHat,oldMount,b,newHat,newMount];
        Wear(p,a,oldHat,oldMount);r.Human("initial complete",Sample(p,probe),a,oldHat,oldMount);
        Clothing59.WaitFor(b);Clothing59.WaitFor(newHat);
        Wear(p,b,newHat,newMount);
        // Actual current flags now hide the hat and tint the removed item differently.
        // Published garment/head state must stay paired up until the replacement is complete.
        oldHat.DrawColor="mutated after removal";
        var blocked=SampleFrame(p,new(){Pawn=p,HeadgearShown=false,HairShown=false},probe);
        r.Human("body pending holds entire published outfit",blocked,a,oldHat,oldMount);
        r.Check("removed equipment has no live stow/grip/pose ownership",blocked.Mounted.Length==0&&
            blocked.LiveGrip==null&&blocked.LiveMountPose.Length==0,blocked);
        r.Check("held visual has no native duplicate or loose appearance side effect",
            blocked.Remembered.Length==0&&blocked.WornExtras.Length==0,blocked);
        r.Check("removed hat keeps committed dye and original visible head flag",
            blocked.SubmittedColors.SequenceEqual(new[]{a.Label+"/dye",oldHat.Label+"/dye",oldMount.Label+"/dye"}),blocked);
        r.Check("portrait uses current inventory",blocked.Portrait.SequenceEqual(new[]{b.Label,newHat.Label,newMount.Label}),blocked.Portrait);
        Clothing59.Ready(b);
        r.Human("head pending after body finished still holds published outfit",Sample(p,probe),a,oldHat,oldMount);
        Clothing59.Ready(newHat);
        var committed=Sample(p,probe);r.Human("body head and mounted gear publish together",committed,b,newHat,newMount);
        r.Check("new mount becomes live at commit",committed.Mounted.SequenceEqual(new[]{newMount.Label})&&committed.LiveGrip==newMount.Label&&
            committed.LiveMountPose.SequenceEqual(new[]{newMount.Label,newMount.Label}),committed);
    }
    static void NoPrior(Observation r) {
        var p=Pawn();var coat=Item("first-coat");var hat=Item("first-hat",hat:true);var absent=Item("never-worn");
        Wear(p,coat,hat);Clothing59.WaitFor(hat);
        var worker=Task.Run(()=>{
            UnityData.IsInMainThread=false;
            try{return PawnFigureOwnership.Route(p);}
            finally{UnityData.IsInMainThread=true;}
        }).GetAwaiter().GetResult();
        r.Check("owner absent on first worker query chooses native",worker==FigureMode.Card,worker.ToString());
        var first=Sample(p,coat,absent,hat);
        r.Native("first pending returns current native item identities",first,coat,hat);
        r.Check("first native snapshot exposes no partial custom mesh",first.DrawParts.Length==0&&first.Shell==null,first);
        Clothing59.Ready(hat);r.Human("first complete snapshot",Sample(p,coat,hat),coat,hat);
    }
    static void RapidSwap(Observation r) {
        var p=Pawn();var a=Item("A/original",def:"SharedCoat");var b=Item("B/intermediate",def:"SharedCoat");
        var a2=Item("A/re-equipped",def:"SharedCoat");
        Wear(p,a);r.Human("A complete",Sample(p),a);
        Clothing59.WaitFor(b);Wear(p,b);
        r.Human("B pending",Sample(p),a);
        var stale=ClothingWarmMenu59.Take(b);
        Clothing59.WaitFor(a2);Wear(p,a2);
        r.Human("second A pending with same Def and different object",Sample(p),a);
        int builds=Clothing59.FixtureBuilds;
        Clothing59.Ready(b,false);foreach(var changed in stale)changed();
        r.Human("late B cannot publish under second A",Sample(p),a);
        r.Check("obsolete callback cannot dirty or rebuild current generation",Clothing59.FixtureBuilds==builds,
            new{before=builds,after=Clothing59.FixtureBuilds});
        Clothing59.Ready(a2);r.Human("second A publishes its own geometry",Sample(p),a2);
        foreach(var changed in stale)changed();
        r.Human("delayed callback after completed second A",Sample(p),a2);
    }
    static void Cancel(Observation r) {
        var p=Pawn();var a=Item("stable");var b=Item("cancelled");var c=Item("target");
        Wear(p,a);Sample(p);Clothing59.WaitFor(b);Wear(p,b);Sample(p);
        var stale=ClothingWarmMenu59.Take(b);
        ClothingWarmMenu59.EndSession();
        Clothing59.WaitFor(c);Wear(p,c);r.Human("cancel holds prior while replacement waits",Sample(p),a);
        Clothing59.Ready(b,false);foreach(var changed in stale)changed();
        r.Human("completion from cancelled request cannot replace visible outfit",Sample(p),a);
        Clothing59.Ready(c);r.Human("fresh target delivered",Sample(p),c);
    }
    static void SilentCancel(Observation r) {
        var p=Pawn();var a=Item("active");var b=Item("waiting-for-cleared-listener");
        Wear(p,a);Sample(p);
        Clothing59.WaitFor(b);Wear(p,b);Sample(p);
        ClothingWarmMenu59.EndSession(); // clears the registered callback without delivering it
        Clothing59.Ready(b,false);
        r.Human("cleared queue with no callback rebuilds current target",Sample(p),b);
    }
    static void Refused(Observation r) {
        var p=Pawn();var a=Item("worn");var hat=Item("not-admitted",hat:true);
        Wear(p,a);Sample(p);Wear(p,a,hat);Clothing59.WaitFor(hat,true);
        r.Human("declined admission keeps prior",Sample(p),a);
        Clothing59.Ready(hat,false);Time.frameCount+=31;
        r.Human("admission retry finishes without old callback",Sample(p),a,hat);
    }
    static void Load(Observation r) {
        var p=Pawn();var old=Item("save-one");var b=Item("stale-inflight");var next=Item("save-two");
        Wear(p,old);Sample(p);Clothing59.WaitFor(b);Wear(p,b);Sample(p);
        var stale=ClothingWarmMenu59.Take(b);
        ClothingWarmMenu59.GameChanged(null);ClothingWarmMenu59.QueueLoad(true);
        ClothingWarmMenu59.GameChanged(new Game());
        Wear(p,next);Clothing59.WaitFor(next);
        // Reuse the exact pawn reference across a new Game. An ID-only policy also fails.
        var first=Sample(p,old,b,next);
        r.Native("loaded game cannot display prior game on reused pawn object",first,next);
        r.Check("no old or partial custom resources in loaded session",first.DrawParts.Length==0&&first.Shell==null,first);
        Clothing59.Ready(b,false);foreach(var changed in stale)changed();
        r.Native("late pre-load callback does not cross game",Sample(p,old,b,next),next);
        Clothing59.Ready(next);r.Human("new save commits",Sample(p),next);
    }
    static void CrossPawn(Observation r) {
        var p=Pawn();var q=Pawn();q.thingIDNumber=p.thingIDNumber;
        var a=Item("pawn-one");var b=Item("pawn-two",hat:true);var c=Item("pawn-one-pending");
        Wear(p,a);Sample(p);Wear(q,b);Clothing59.WaitFor(b);
        r.Native("same numeric pawn id does not inherit another actor",Sample(q,a,b),b);
        Wear(p,c);Clothing59.WaitFor(c);Sample(p);
        Clothing59.Ready(b);r.Human("other actor finishes its own hat",Sample(q,b),b);
        r.Human("other actor callback does not alter first actor",Sample(p),a);
    }
    static void LostMesh(Observation r) {
        var p=Pawn();var old=Item("disposed-hat",hat:true);var next=Item("pending-after-resource-loss",hat:true);
        Wear(p,old);Sample(p);Clothing59.RemoveDrawResource(p,old);
        Wear(p,next);Clothing59.WaitFor(next);
        r.Native("cannot hold released mesh from previous displayed outfit",Sample(p,old,next),next);
        Clothing59.Ready(next);r.Human("new hat recovers",Sample(p,next),next);
    }
    static void LostDuringHold(Observation r) {
        var p=Pawn();var old=Item("held-garment");var next=Item("unready-garment");
        Wear(p,old);Sample(p);var retireHeld=Clothing59.CaptureResourceRetirement(p,old);
        Wear(p,next);Clothing59.WaitFor(next);
        r.Human("keeps last complete while its resource exists",Sample(p),old);
        // Old version already exposes a different draft under Card, so the original
        // resource is explicitly captured before advancing the fixture.
        retireHeld();
        r.Native("lost mesh during wait withdraws invalid snapshot",Sample(p,old,next),next);
        Clothing59.Ready(next);r.Human("fresh resources publish after mid-hold loss",Sample(p),next);
    }
    static void BodyChanged(Observation r) {
        var p=Pawn();var old=Item("old-body");var next=Item("new-body-wait");
        Wear(p,old);Sample(p);Wear(p,next);p.story.bodyType=new BodyTypeDef();Clothing59.WaitFor(next);
        r.Native("changed body type cannot reuse prior geometry",Sample(p,old,next),next);
        Clothing59.Ready(next);r.Human("new body publishes",Sample(p,next),next);
    }
    static void RetainedEquipment(Observation r) {
        var p=Pawn();var coat=Item("old");var same=Item("still-equipped",mount:true);var next=Item("incoming");
        Wear(p,coat,same);Sample(p);
        Wear(p,next,same);Clothing59.WaitFor(next);
        var f=Sample(p,coat,same,next);
        r.Human("unchanged equipment remains in complete held picture",f,coat,same);
        r.Check("unchanged current equipment keeps live stow grip and pose",
            f.Mounted.SequenceEqual(new[]{same.Label})&&f.LiveGrip==same.Label&&
            f.LiveMountPose.SequenceEqual(new[]{same.Label,same.Label})&&f.Remembered.SequenceEqual(new[]{same.Label}),f);
        Clothing59.Ready(next);r.Human("unchanged equipment survives atomic change",Sample(p),next,same);
    }
    static void RetainedMountVisibility(Observation r) {
        var pawn=Pawn();var mount=Item("old-mount",mount:true);var target=Item("new-fitting");
        Wear(pawn,mount);var initial=SampleFrame(pawn,new(){Pawn=pawn,RootX=3});
        r.Check("equipped mount uses its live world pose",initial.WorldX.SequenceEqual(new[]{10f}),initial);
        Clothing59.WaitFor(target);Wear(pawn,target);
        var retained=SampleFrame(pawn,new(){Pawn=pawn,RootX=20});
        r.Check("recorded local pose follows the current root with no equipment callback",
            retained.SubmittedParts.SequenceEqual(new[]{mount.Label})&&retained.WorldX.SequenceEqual(new[]{27f})&&retained.LiveMountPose.Length==0,retained);
        var carried=SampleFrame(pawn,new(){Pawn=pawn,Carried=true});
        r.Check("a carried actor cannot replay a removed mount",carried.SubmittedParts.Length==0,carried);
        var dead=SampleFrame(pawn,new(){Pawn=pawn,Dead=true});
        r.Check("a dead actor cannot replay a removed mount",dead.SubmittedParts.Length==0,dead);
        pawn.Drafted=false;
        var stowed=Sample(pawn);
        r.Check("a held pose cannot become a fabricated stow pose",stowed.SubmittedParts.Length==0,stowed);
        Clothing59.Ready(target);r.Human("latest complete appearance replaces the historical mount",Sample(pawn),target);

        var p=Pawn();p.Drafted=false;var another=Item("stowed-at-first",mount:true);var waiting=Item("new-stowed-fit");
        Wear(p,another);Sample(p);
        p.Posture=PawnPosture.Laying;
        var hidden=SampleFrame(p,new(){Pawn=p,Lying=true});
        r.Check("equipped nonstanding mount follows its original visibility rule",hidden.SubmittedParts.Length==0,hidden);
        Clothing59.WaitFor(waiting);Wear(p,waiting);
        p.Posture=PawnPosture.Standing;
        var noLastPose=Sample(p);
        r.Check("an intervening hidden live frame invalidates the recorded pose",noLastPose.SubmittedParts.Length==0,noLastPose);

        var fresh=Pawn();var unseen=Item("never-submitted-mount",mount:true);var fitting=Item("awaiting-first-mount");
        Wear(fresh,unseen);
        var first=SampleFrame(fresh,new(){Pawn=fresh,Carried=true});
        r.Check("original mount stays hidden when first seen carried",first.SubmittedParts.Length==0,first);
        Clothing59.WaitFor(fitting);Wear(fresh,fitting);
        var absent=Sample(fresh);
        r.Check("a mount with no previous pose never acquires one after removal",absent.SubmittedParts.Length==0,absent);
    }
    static void LoadWasSuppressed(Observation r) {
        var p=Pawn();var a=Item("before-declined-transition");var b=Item("awaiting-declined-transition");
        Wear(p,a);Sample(p);Wear(p,b);Clothing59.WaitFor(b);
        r.Human("snapshot before suppressed load queue",Sample(p),a);
        ClothingWarmMenu59.QueueLoad(false);
        var listeners=ClothingWarmMenu59.Take(b);
        r.Check("suppressed load preserves queued completion",listeners.Length==1,listeners.Length);
        Clothing59.Ready(b,false);foreach(var ready in listeners)ready();
        r.Human("completion after suppressed load",Sample(p),b);
    }
    static void Missing(Observation r) {
        var p=Pawn();var registered=Item("registered");var unknown=Item("genuinely-unsupported",registered:false);
        Wear(p,registered);Sample(p);Wear(p,unknown);
        r.Native("genuinely unsupported current garment retains native compatibility",Sample(p,registered,unknown),unknown);
    }
#if SLOT_CHRONOLOGY
    static void SlotChronology(Observation r) {
        var first=Item("slot-winner",mount:true);var second=Item("other-slot-claim",mount:true);var p=Pawn();
        SharedApparel.RegisterSlot("exclusive-fixture",true,null);
        SharedApparel.Register(PlaybackMod.Race,()=>true,
            def=>ReferenceEquals(def,first.def)||ReferenceEquals(def,second.def)?["exclusive-fixture"]:[],
            (frame,root)=>{});
        Wear(p,first,second);Clothing59.WaitFor(first);
        var pending=Sample(p,first,second);
        r.Check("first native frame filters rejected slot",pending.Mode=="Card"&&
            pending.WorkerNative.SequenceEqual(new[]{first.Label})&&pending.WornExtras.SequenceEqual(new[]{first.Label}),pending);
        Clothing59.Ready(first);
        var ready=Sample(p,first,second);
        r.Check("first 3D publication uses the native slot winner",ready.Mode=="Human"&&
            ready.SubmittedParts.SequenceEqual(new[]{first.Label}),ready);
        // No rendering between these native events. The final array and item identities are identical.
        Wear(p,second);Wear(p,first,second);
        var reordered=Sample(p,first,second);
        r.Check("rewear of same item invalidates slot winner",reordered.Mode=="Human"&&
            reordered.SubmittedParts.SequenceEqual(new[]{second.Label}),reordered);
#if !FILE_CACHE_UAT
        Wear(p,first);Wear(p,first,second);Clothing59.WaitFor(first);
        var held=Sample(p,first,second);
        r.Check("slot change holds legal 3D while next winner fits",held.Mode=="Human"&&held.CanDraw,held);
        r.Check("still-worn slot loser owns no live equipment or extras during hold",held.LiveGrip==null&&
            held.Mounted.Length==0&&held.WornExtras.Length==0&&held.Remembered.Length==0,held);
        Clothing59.Ready(first);
        r.Check("new slot winner installs once ready",Sample(p,first,second).SubmittedParts.SequenceEqual(new[]{first.Label}),held);
#endif
    }
#endif
    public static void Main(){
        PlaybackMod.Init();ClothingWarmMenu59.GameChanged(new Game());
        var cases=new Dictionary<string,Observation>();
        void Run(string name,Action<Observation> test){var r=new Observation();cases[name]=r;test(r);}
#if FILE_CACHE_UAT
        Run("rapid_swap",RapidSwap);Run("cancel",Cancel);Run("load",Load);
#else
        Run("body_head_equipment",HeadwearAndCommit);Run("first_frame",NoPrior);Run("rapid_swap",RapidSwap);
        Run("cancel",Cancel);Run("queue_cancel_no_callback",SilentCancel);Run("reservation_refused",Refused);
        Run("load",Load);Run("per_pawn",CrossPawn);Run("legitimate_native",Missing);
        Run("missing_prior_mesh",LostMesh);Run("body_changed",BodyChanged);
        Run("mesh_lost_mid_hold",LostDuringHold);Run("retained_gear",RetainedEquipment);Run("retained_mount_visibility",RetainedMountVisibility);Run("suppressed_load",LoadWasSuppressed);
#endif
#if SLOT_CHRONOLOGY
        Run("slot_chronology",SlotChronology);
#endif
        Console.WriteLine(JsonSerializer.Serialize(cases));
    }
}
