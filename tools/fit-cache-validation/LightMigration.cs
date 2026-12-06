// Validation only. Record whole update boundaries and migration lifetime without adding
// probes to production hot methods. Frame waiting and queue/RSS sampling follow the end stamp.
using RatkinFacePlaybackTest.ClothingCache;

namespace RatkinFacePlaybackTest.ClothingCache {
    public sealed partial class FitStore {
        // Older snapshots return void. Observe the task they started without starting a second one.
        internal Task FixtureOldMigrationTask()=>migration??Task.CompletedTask;
    }
}

internal static partial class FramePerf {
    static FitStore? lightStore;
    static bool launchMigration,measureLight;
    static Task? lightTask,lightObserver;
    static double lightLaunch,lightReturned,lightDone;
    static readonly List<double[]> lightFrames=new();

    static bool ConfigureLight(string mode,FitStore store){
        measureLight=mode is "sheet-focus-auto" or "sheet-focus-control";
        launchMigration=mode=="sheet-focus-auto";
        lightStore=store;
        return measureLight;
    }

    static void LightStart(){
        if(frame!=0||!launchMigration)return;
        lightLaunch=Now();
        lightStore!.StartMigration();
        lightReturned=Now();
        lightTask=lightStore.FixtureOldMigrationTask();
        lightObserver=lightTask.ContinueWith(_=>lightDone=Now(),CancellationToken.None,
            TaskContinuationOptions.ExecuteSynchronously,TaskScheduler.Default);
    }

    static void LightWindow(double begin,double end){
        if(measureLight)lightFrames.Add(new[]{begin-start,end-start});
    }

    static object? LightReport(){
        if(!measureLight)return null;
        lightTask?.GetAwaiter().GetResult();
        lightObserver?.GetAwaiter().GetResult();
        return new{launchMs=launchMigration?(double?)(lightLaunch-start):null,
            launchReturnedMs=launchMigration?(double?)(lightReturned-start):null,
            completedMs=launchMigration?(double?)(lightDone-start):null,windows=lightFrames};
    }
}
