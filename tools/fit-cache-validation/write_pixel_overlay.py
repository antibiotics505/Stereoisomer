"""Prepare opt-in QA copies; never replace either source checkout or game install."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from pixel_witness import change

HERE=Path(__file__).resolve().parent
TRACE='global::SharedFigureRuntime.Contracts.WritePixelTrace'

def prepare(caller,core,out):
    out.mkdir(parents=True,exist_ok=False)
    c=out/'caller';k=out/'core';k.mkdir()
    subprocess.run([sys.executable,HERE/'pixel_witness.py','--caller',caller,'--out',c],check=True)
    for name in ('ReferenceAdapter59','AutomaticClothingFit59','SheetFitWork59','FitWork59','FitStore.Writer','FitStore.Replay'):
        shutil.copy2(caller/'Source'/(name+'.cs'),c)
    shutil.copy2(core/'SharedCore/Source/FitCacheDatabaseV2.cs',k)
    shutil.copy2(HERE/'WritePixelTrace.cs',k)
    def patch(file,old,new):
        change(file,old,new.replace('@trace',TRACE))
    patch(c/'Clothing59.cs','   BuildAppearance(p,draft,selection,shape,body);',
          '   using(@trace.View(pixelDraft)) BuildAppearance(p,draft,selection,shape,body);')
    w=c/'PixelWitness.cs'
    patch(w,'internal static void Observe(int actor){','internal static void Observe(int actor){\n        @trace.Beat();')
    patch(w,'string.Join(",",items)}','string.Join(",",items),@trace.Run}')
    patch(w,r'wear\titems"',r'wear\titems\twriteRun"')
    panel=c/'ReferenceAdapter59.cs';sheet=c/'SheetFitWork59.cs'
    patch(panel,'if(fittedPanels.TryGetValue(key,out var old))return old;\n        var state=',
          '@trace.Dependency(FitStore.WriteAddress(request.Receipt?.Slot,key),key,5); @trace.Capture(request);\n        if(fittedPanels.TryGetValue(key,out var old))return old;\n        var state=')
    auto=c/'AutomaticClothingFit59.cs'
    patch(auto,'if(cache.TryGetValue(key,out var old)){Hits++;return old;}',
          'if(p.mode=="drape") @trace.Dependency(ClothingCache.FitStore.WriteAddress(sheetReceipt?.Slot,key),key,15);\n  if(cache.TryGetValue(key,out var old)){Hits++;return old;}')
    patch(sheet,'  MarkLatest(job);','  @trace.Capture(input);\n  MarkLatest(job);')
    patch(sheet,'  return new(data,envelope,hit,epoch,','  @trace.Carry(input,publication);\n  return new(data,envelope,hit,epoch,')
    patch(sheet,'     OfferSheet(fitted,','     @trace.Carry(answer.Publication,fitted);\n     OfferSheet(fitted,')
    patch(sheet,'  fitted.WriteCompletion=publication.Submit(retry.History',
          '  @trace.Carry(fitted,publication);\n  fitted.WriteCompletion=publication.Submit(retry.History')
    patch(sheet,'   disk.Writer.TryEnqueue(Address,','   using var qaOwner=@trace.Owner(this);\n   disk.Writer.TryEnqueue(Address,')
    patch(c/'FitWork59.cs','                return new(key,result,address,epoch,publication);',
          '                @trace.Carry(input,publication);\n                return new(key,result,address,epoch,publication);')
    patch(c/'FitStore.Replay.cs','        var actual=disk.QueuePanel(',
          '        using var qaOwner=@trace.Owner(this);\n        var actual=disk.QueuePanel(')
    w=c/'FitStore.Writer.cs'
    patch(w,'        internal readonly Identity Id=id;','        internal @trace.Ticket? QaTicket;\n        internal readonly Identity Id=id;')
    patch(w,'        var id=new Identity(address,key,epoch,format);','        var qaTicket=@trace.Issue(address,key,epoch,format);\n        var id=new Identity(address,key,epoch,format);')
    for admission,mark in [('Joined','joined'),('Busy','declined')]:
        result='return FitWriteAdmission.'+admission+';'
        patch(w,result,'@trace.Mark("'+mark+'",qaTicket); '+result)
    for indent in (12,16):
        old='cancelled++;\n'+' '*indent+'job.Completion.TrySetResult(FitWriteOutcome.Cancelled);'
        patch(w,old,old.replace('job.Completion','@trace.Mark("prunedCancelled",job.QaTicket); job.Completion'))
    patch(w,'var job=new Job(id,retainedBytes,persist,token,generation,panel);','var job=new Job(id,retainedBytes,persist,token,generation,panel){QaTicket=qaTicket};')
    patch(w,'        return FitWriteAdmission.Accepted;', '        @trace.Mark("admitted",qaTicket);\n        return FitWriteAdmission.Accepted;')
    patch(w,'                            outcome=job.Persist(scope.Token)?',
          '                            using var qaWorker=@trace.Background(job.QaTicket);\n                            @trace.Mark("worker",job.QaTicket);\n                            outcome=job.Persist(scope.Token)?')
    patch(w,'                job.Completion.TrySetResult(outcome);','                @trace.Mark(outcome.ToString(),job.QaTicket);\n                job.Completion.TrySetResult(outcome);')
    f=k/'FitCacheDatabaseV2.cs'
    patch(f,'using (EnterLoadTransition()) token.ThrowIfCancellationRequested();\n        db.Run("COMMIT");',
          'using (EnterLoadTransition()) token.ThrowIfCancellationRequested();\n        @trace.Commit("commitEnter");\n        try { db.Run("COMMIT"); } catch { @trace.Commit("commitFailed"); throw; }\n        @trace.Commit("commitReturn");')
    return c,k

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('caller','core','out'):p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args();prepare(a.caller.resolve(),a.core.resolve(),a.out.resolve())
