"""Compile live lower-layer selection and the public session transition into the managed owner probe."""
import hashlib
from pathlib import Path
import subprocess

import provider_ab

def method(source,marker):
    start=source.index(marker);end=source.index('{',start)+1
    depth=1
    while depth:
        char=source[end];end+=1
        if char=='{':depth+=1
        if char=='}':depth-=1
    return source[start:end]

def source(caller,revision,name):
    path='Source/'+name+'.cs'
    return subprocess.check_output(['git','-C',caller,'show',revision+':'+path],text=True) if revision else (caller/path).read_text()

def checksums(caller,revision=None):
    sources={}
    for name,markers in {
        'ReferenceCatalog59':('static float SupportFitCost(','static FitBasis SelectFitBasis(','static FitBasis SelectLocalFitBasis('),
        'ClothingWarmMenu59':('static void SyncGame()',),
        'ReferenceAdapter59':('internal static void ClearFittedParts(',),
        'AutomaticClothingFit59':(),
        'ClothingFitCache59':(),
    }.items():
        text=source(caller,revision,name)
        sources[name]=dict(productionTextSha256=hashlib.sha256(text.encode()).hexdigest(),
            extractedMethods={m:hashlib.sha256(method(text,m).encode()).hexdigest() for m in markers})
    return sources

def attach(src,caller,revision):
    text=Path(__file__).with_name('LayerLifetime.cs').read_text()
    catalog=source(caller,revision,'ReferenceCatalog59')
    text=text.replace('// CHARACTERIZED_SELECTOR','\n'.join(method(catalog,m) for m in (
        'static float SupportFitCost(','static FitBasis SelectFitBasis(','static FitBasis SelectLocalFitBasis(')))
    text=text.replace('// CHARACTERIZED_SESSION',method(source(caller,revision,'ClothingWarmMenu59'),'static void SyncGame()'))
    (src/'LayerLifetime.cs').write_text(text)
    change=provider_ab.change
    fixture=src/'GameFixture.cs'
    change(fixture,'public struct Bounds { public Vector3 size; }','''public struct Bounds {
        public Vector3 size,center;
        public readonly Vector3 min=>center-size*.5f;
        public readonly Vector3 max=>center+size*.5f;
        public void Encapsulate(Bounds other){
            var a=min;var b=max;var c=other.min;var d=other.max;
            a=new(MathF.Min(a.x,c.x),MathF.Min(a.y,c.y),MathF.Min(a.z,c.z));
            b=new(MathF.Max(b.x,d.x),MathF.Max(b.y,d.y),MathF.Max(b.z,d.z));
            center=(a+b)*.5f;size=b-a;
        }
        public readonly bool Intersects(Bounds other)=>min.x<=other.max.x && max.x>=other.min.x
            &&min.y<=other.max.y && max.y>=other.min.y && min.z<=other.max.z && max.z>=other.min.z;
    }''')
    change(fixture,'bounds=new(){size=b-a};','bounds=new(){center=(a+b)*.5f,size=b-a};')
    change(fixture,'bounds=new(){size=new(radius*2,1,radius*2)}','bounds=new(){center=new(0,.5f,0),size=new(radius*2,1,radius*2)}')
    change(fixture,'internal static void DropOwnerFits()', '''internal static bool LookupEnvelope(Part part,out GarmentEnvelope59 envelope)=>envelopes.TryGetValue(part,out envelope);
        internal static void DropOwnerFits()''')
    perf=src/'FramePerf.cs'
    change(perf,'AllocationWitness.Start();','LayerLifetime.Enter();AllocationWitness.Start();')
    change(perf,'var bodies=new Part[n];','LayerLifetime.SetOuter(Cylinder(verts,.20f),Cylinder(verts,.22f));var bodies=new Part[n];')
    change(perf,'AllocationWitness.Track(r);','using(Observe("selectOuterBasis"))LayerLifetime.Install(r.Part);AllocationWitness.Track(r);')
    change(perf,'var allocationWitness=AllocationWitness.Report();','var layerLifetime=LayerLifetime.Report();var allocationWitness=AllocationWitness.Report();')
    change(perf,'allocationWitness,mode,rows=n','layerLifetime,allocationWitness,mode,rows=n')
