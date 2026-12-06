using System.Runtime.CompilerServices;
using System.Text.Json;
using SharedFigureRuntime.Contracts;
using UnityEngine;
namespace SharedFigureRuntime;

// Cached orthographic depth maps of actual supports, built only at an outfit
// change. Each labelled panel keeps its shape and is posed as a rigid piece.
internal static class RigidPanelContact {
 public sealed class PanelRule {
  public int id{get;set;} public int axis{get;set;}=2;public int sign{get;set;}=1;
  public string pivot{get;set;}="top";public int rotationSign{get;set;}
  public int angleMin{get;set;}=-36;public int angleMax{get;set;}=36;public int angleStep{get;set;}=3;
  public float clearance{get;set;}=.0064f;public bool shortenToHem{get;set;}
 }
 public sealed class JointRule {
  public int outer{get;set;} public int inner{get;set;}
  public float minOverlap{get;set;}=.0055f;public float clearance{get;set;}=.0037f;
  public float maxShift{get;set;}=.037f;public float halfWidth{get;set;}=.115f;
 }

 sealed record ContactMap(Vector3[] Points,Depth Front,Depth Side);

 sealed class ProviderCache {
  internal readonly ConditionalWeakTable<object,ContactMap> Maps=new();
  internal long Hits,Builds;
 }

 const int MaxAngleSamples=361;
 static readonly ConditionalWeakTable<object,ProviderCache> caches=new();

 static void ValidateAngleSearch(PanelRule rule){
  if(rule==null)throw new InvalidDataException("Rigid panel rule cannot be null.");
  if(rule.angleStep<=0)throw new InvalidDataException($"Rigid panel {rule.id}: angleStep must be positive.");
  if(rule.angleMin>rule.angleMax)throw new InvalidDataException($"Rigid panel {rule.id}: angleMin must not exceed angleMax.");
  long span=(long)rule.angleMax-rule.angleMin;
  if(span/rule.angleStep+1>MaxAngleSamples)
   throw new InvalidDataException($"Rigid panel {rule.id}: angle range exceeds {MaxAngleSamples} samples. Narrow the range or increase angleStep.");
 }

 internal static (long Hits,long Builds) CacheStatistics(object provider){
  return caches.TryGetValue(provider,out var cache)
   ?(Interlocked.Read(ref cache.Hits),Interlocked.Read(ref cache.Builds)):(0,0);
 }

 internal static (Vector3[] positions,Vector3[] normals,RigidPoseDiagnosticV1[] poses,bool pass,string reason) Fit(
  object provider,Vector3[] basis,Vector3[] normals,int[] triangles,int[] labels,
  IEnumerable<(object Identity,Func<(Vector3[] Points,int[] Triangles)> Snapshot)> contacts,
  string rulesJson,string jointJson,CancellationToken cancellation){
  var rules=JsonSerializer.Deserialize<PanelRule[]>(rulesJson)
   ??throw new InvalidDataException("Missing panel constraints");
  foreach(var rule in rules)ValidateAngleSearch(rule);
  var joint=jointJson==null?null:JsonSerializer.Deserialize<JointRule>(jointJson);
  var cache=caches.GetOrCreateValue(provider);
  var supports=new List<(Depth front,Depth side)>();
  var lower=new List<Vector3[]>();
  foreach(var contact in contacts){
   cancellation.ThrowIfCancellationRequested();
   if(cache.Maps.TryGetValue(contact.Identity,out var map))Interlocked.Increment(ref cache.Hits);
   else map=cache.Maps.GetValue(contact.Identity,_=>{
    var (points,indices)=contact.Snapshot();
    var result=new ContactMap(points,new Depth(points,indices,2,cancellation),new Depth(points,indices,0,cancellation));
    Interlocked.Increment(ref cache.Builds);
    return result;
   });
   if(supports.Count>0)lower.Add(map.Points);
   supports.Add((map.Front,map.Side));
  }
  return SolveData(basis,normals,triangles,labels,lower.ToArray(),supports,rules,joint,cancellation);
 }

 sealed class Depth {
  const int N=64;readonly float[] near=new float[N*N],far=new float[N*N];
  readonly int axis,u;readonly float left,bottom,dx,dy;
  public Depth(Vector3[] points,int[] triangles,int axis,CancellationToken cancel=default){
   this.axis=axis;u=axis==2?0:2;
   left=points.Min(p=>p[u])-.001f;bottom=points.Min(p=>p.y)-.001f;
   dx=(points.Max(p=>p[u])-left+.001f)/(N-1);dy=(points.Max(p=>p.y)-bottom+.001f)/(N-1);
   Array.Fill(near,float.PositiveInfinity);Array.Fill(far,float.NegativeInfinity);
   for(int t=0;t<triangles.Length;t+=3){
    if((t & 255)==0)cancel.ThrowIfCancellationRequested();
    var a=points[triangles[t]];var b=points[triangles[t+1]];var c=points[triangles[t+2]];
    float det=(b.y-c.y)*(a[u]-c[u])+(c[u]-b[u])*(a.y-c.y);if(Math.Abs(det)<1e-10)continue;
    int x0=Math.Clamp((int)MathF.Ceiling((Math.Min(a[u],Math.Min(b[u],c[u]))-left)/dx),0,N-1),x1=Math.Clamp((int)MathF.Floor((Math.Max(a[u],Math.Max(b[u],c[u]))-left)/dx),0,N-1);
    int y0=Math.Clamp((int)MathF.Ceiling((Math.Min(a.y,Math.Min(b.y,c.y))-bottom)/dy),0,N-1),y1=Math.Clamp((int)MathF.Floor((Math.Max(a.y,Math.Max(b.y,c.y))-bottom)/dy),0,N-1);
    for(int y=y0;y<=y1;y++)for(int x=x0;x<=x1;x++){
     float px=left+x*dx,py=bottom+y*dy;
     float w0=((b.y-c.y)*(px-c[u])+(c[u]-b[u])*(py-c.y))/det;
     float w1=((c.y-a.y)*(px-c[u])+(a[u]-c[u])*(py-c.y))/det;
     if(w0<0||w1<0||w0+w1>1)continue;
     float d=w0*a[axis]+w1*b[axis]+(1-w0-w1)*c[axis];int i=y*N+x;
     near[i]=Math.Min(near[i],d);far[i]=Math.Max(far[i],d);
    }
   }
  }
  public float Sample(Vector3 p,int sign){
   float x=(p[u]-left)/dx,y=(p.y-bottom)/dy;if(x<0||x>N-1||y<0||y>N-1)return float.NegativeInfinity;
   int a=(int)x,b=(int)y;float value=float.NegativeInfinity;
   for(int j=b;j<=Math.Min(b+1,N-1);j++)for(int i=a;i<=Math.Min(a+1,N-1);i++)value=Math.Max(value,sign>0?far[j*N+i]:-near[j*N+i]);
   return value;
  }
 }
 sealed class Pose {public Vector3[] Points;public Quaternion Rotation;public float Angle,Shift,Scale=1,Score;public Vector3 Pivot;}
 static (Vector3[] positions,Vector3[] normals,RigidPoseDiagnosticV1[] poses,bool pass,string reason) SolveData(Vector3[] basis,Vector3[] originalNormals,int[] tris,int[] labels,Vector3[][] lower,List<(Depth front,Depth side)> supports,PanelRule[] rules,JointRule joint,CancellationToken cancel){
  float Surface(Vector3 q,int axis,int sign){float value=float.NegativeInfinity;foreach(var maps in supports)value=Math.Max(value,(axis==2?maps.front:maps.side).Sample(q,sign));return value;}
  var positions=(Vector3[])basis.Clone();var normals=(Vector3[])originalNormals.Clone();
  var rows=new List<RigidPoseDiagnosticV1>();var candidates=new Dictionary<int,List<Pose>>();var ids=new Dictionary<int,int[]>();var localTriangles=new Dictionary<int,int[]>();
  // Semantic IDs belong to each asset's metadata. Unlisted groups are fixed.
  foreach(var rule in rules){
   int panel=rule.id,axis=rule.axis,sign=rule.sign;var index=Enumerable.Range(0,labels.Length).Where(i=>labels[i]==panel).ToArray();ids.Add(panel,index);
   var map=index.Select((value,i)=>(value,i)).ToDictionary(x=>x.value,x=>x.i);var local=new List<int>();
   for(int t=0;t<tris.Length;t+=3)if(labels[tris[t]]==panel){local.Add(map[tris[t]]);local.Add(map[tris[t+1]]);local.Add(map[tris[t+2]]);}localTriangles.Add(panel,local.ToArray());
   var original=index.Select(i=>positions[i]).ToArray();var pivot=original.Aggregate(Vector3.zero,(a,b)=>a+b)/original.Length;
   pivot.y=rule.pivot=="center"?pivot.y:rule.pivot=="bottom"?original.Min(v=>v.y):original.Max(v=>v.y);
   float scale=1;
   if(rule.shortenToHem&&lower.Length>0){float hem=lower.Min(points=>points.Min(v=>v.y))+.0276f;float bottom=original.Min(v=>v.y);if(bottom<hem)scale=Math.Clamp((pivot.y-hem)/(pivot.y-bottom),.6f,1);}
   var direction=axis==2?Vector3.forward*sign:Vector3.right*sign;var rotationAxis=rule.rotationSign==0?Vector3.Cross(direction,Vector3.up):Vector3.right*rule.rotationSign;
   var poses=new List<Pose>();
   for(long angle=rule.angleMin;angle<=rule.angleMax;angle+=rule.angleStep){
    cancel.ThrowIfCancellationRequested();
    var rotation=Quaternion.AngleAxis(angle,rotationAxis);var q=new Vector3[original.Length];
    for(int i=0;i<q.Length;i++){var v=original[i]-pivot;v.y*=scale;q[i]=pivot+rotation*v;}
    float minimum=float.PositiveInfinity,sum=0;int count=0;
    foreach(var v in q){float surface=Surface(v,axis,sign);if(!float.IsFinite(surface))continue;float gap=v[axis]*sign-surface;minimum=Math.Min(minimum,gap);sum+=gap;count++;}
    for(int t=0;t<local.Count;t+=3){var v=(q[local[t]]+q[local[t+1]]+q[local[t+2]])/3;float surface=Surface(v,axis,sign);if(!float.IsFinite(surface))continue;float gap=v[axis]*sign-surface;minimum=Math.Min(minimum,gap);sum+=gap;count++;}
    if(count==0)continue;float shift=rule.clearance-minimum;if(Math.Abs(shift)>.175f)continue;
    for(int i=0;i<q.Length;i++)q[i]+=direction*shift;
    poses.Add(new Pose{Points=q,Rotation=rotation,Pivot=pivot,Angle=angle,Shift=shift,Scale=scale,Score=sum/count-minimum+.00015f*Math.Abs(angle)+.08f*Math.Abs(shift)});
   }
   if(poses.Count==0)return(positions,normals,rows.ToArray(),false,"No bounded rigid panel pose: "+panel);
   candidates.Add(panel,poses.OrderBy(p=>p.Score).ToList());
  }
  // Chest and abdomen are one ordering problem; independent fits can cross.
  Pose chest=null,abdomen=null;float best=float.PositiveInfinity;
  if(joint!=null){
  var chestDepth=candidates[joint.outer].ToDictionary(p=>p,p=>new Depth(p.Points,localTriangles[joint.outer],2));
  var abdomenDepth=candidates[joint.inner].ToDictionary(p=>p,p=>new Depth(p.Points,localTriangles[joint.inner],2));
  foreach(var a in candidates[joint.outer]){
   cancel.ThrowIfCancellationRequested();
   var upper=chestDepth[a];
   foreach(var b in candidates[joint.inner]){
    float lo=a.Points.Min(v=>v.y),hi=b.Points.Max(v=>v.y);if(hi-lo<joint.minOverlap)continue;
    var bottom=abdomenDepth[b];float gap=float.PositiveInfinity;
    for(int y=0;y<10;y++)for(int x=0;x<15;x++){
     var q=new Vector3(-joint.halfWidth+2*joint.halfWidth*x/14,lo+(hi-lo)*y/9,0);float back=-upper.Sample(q,-1),front=bottom.Sample(q,1);
     if(float.IsFinite(back)&&float.IsFinite(front))gap=Math.Min(gap,back-front);
    }
    if(!float.IsFinite(gap))continue;float shift=Math.Max(0,joint.clearance-gap);if(shift>joint.maxShift)continue;
    float score=a.Score+b.Score+shift;if(score>=best)continue;best=score;
    chest=new Pose{Points=a.Points.Select(v=>v+Vector3.forward*shift).ToArray(),Rotation=a.Rotation,Pivot=a.Pivot,Angle=a.Angle,Shift=a.Shift+shift,Scale=a.Scale};abdomen=b;
   }
  }
  if(chest==null)return(positions,normals,rows.ToArray(),false,"No bounded chest-over-abdomen pose");
  }
  foreach(var rule in rules){
   int panel=rule.id;var pose=joint!=null&&panel==joint.outer?chest:joint!=null&&panel==joint.inner?abdomen:candidates[panel][0];var index=ids[panel];
   for(int i=0;i<index.Length;i++){
    positions[index[i]]=pose.Points[i];var n=normals[index[i]];n.y/=pose.Scale;normals[index[i]]=(pose.Rotation*n).normalized;
   }
   rows.Add(new RigidPoseDiagnosticV1(panel,pose.Angle,pose.Shift,pose.Scale));
  }
  return(positions,normals,rows.ToArray(),true,null);
 }
}
