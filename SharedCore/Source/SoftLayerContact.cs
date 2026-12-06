using UnityEngine;

namespace SharedFigureRuntime;

// The solver consumes immutable mesh geometry and provider-supplied support envelopes.
internal static class SoftLayerContact {
 internal static (Vector3[] Positions,Vector3[] Normals,bool Pass,string Reason,float MaxMove,float MaxStretch,int Changed) Fit(
  Vector3[] basis,Vector3[] sourceNormals,int[] triangles,
  Func<Vector3,float> surfaceRadius,Func<Vector3,float> sourceRadius,Func<Vector3,float> supportRadius,
  float fixedAbove,float clearance,float transportRadius,float maxMove,float maxStretch){

  // One static constraint solve at an equipment change. A small open sheet
  // transports the detailed source; it can move tangentially and vertically,
  // unlike the rejected radius-only inflation field.
  const int H=20,A=33;
  float low=basis.Min(v=>v.y)+.018f,high=fixedAbove,step=(high-low)/(H-1);
  var rest=new Vector3[H*A];var solved=new Vector3[H*A];
  var begin=new float[H];var end=new float[H];
  for(int h=0;h<H;h++){
   float height=low+h*step;
   float first=0,last=2*MathF.PI;
   for(int k=0;k<90;k++){float a=k*MathF.PI/90;if(surfaceRadius(new Vector3(MathF.Sin(a),height,MathF.Cos(a)))>0){first=a;break;}}
   for(int k=0;k<90;k++){float a=2*MathF.PI-k*MathF.PI/90;if(surfaceRadius(new Vector3(MathF.Sin(a),height,MathF.Cos(a)))>0){last=a;break;}}
   begin[h]=first;end[h]=last;
   for(int a=0;a<A;a++){
    float angle=first+(last-first)*a/(A-1);var q=new Vector3(MathF.Sin(angle),height,MathF.Cos(angle));
    float r=surfaceRadius(q);if(r==0)r=sourceRadius(q);
    rest[h*A+a]=new Vector3(q.x*r,height,q.z*r);
   }
  }
  Array.Copy(rest,solved,rest.Length);
  var edges=new List<(int a,int b,float length,float stiffness)>();
  void Edge(int a,int b,float stiffness){edges.Add((a,b,(rest[a]-rest[b]).magnitude,stiffness));}
  for(int h=0;h<H;h++)for(int a=0;a<A;a++){
   int i=h*A+a;
   if(a+1<A)Edge(i,i+1,1);
   if(h+1<H)Edge(i,i+A,1);
   if(a+1<A&&h+1<H){Edge(i,i+A+1,.7f);Edge(i+1,i+A,.7f);}
   if(a+2<A)Edge(i,i+2,.3f);
   if(h+2<H)Edge(i,i+A*2,.3f);
  }
  Vector3 Contact(Vector3 q){
   float radius=supportRadius(q);
   float r=MathF.Sqrt(q.x*q.x+q.z*q.z);
   if(radius==0||r>=radius+clearance||r<.0001f)return Vector3.zero;
   return new Vector3(q.x,0,q.z)*((radius+clearance-r)/r);
  }
  bool contact=false;for(int i=0;i<(H-1)*A;i++)if(Contact(rest[i]).sqrMagnitude>1e-10f){contact=true;break;}
  if(contact)for(int iteration=0;iteration<120;iteration++){
   foreach(var edge in edges){
    float wa=edge.a<(H-1)*A?1:0,wb=edge.b<(H-1)*A?1:0;if(wa+wb==0)continue;
    var vector=solved[edge.b]-solved[edge.a];float length=vector.magnitude;
    if(length>.00001f){var correction=vector*((length-edge.length)*edge.stiffness/((wa+wb)*length));solved[edge.a]+=wa*correction;solved[edge.b]-=wb*correction;}
   }
   for(int i=0;i<(H-1)*A;i++){
    // Small rest attraction retains source folds without locking the free hem
    // back to a waist radius. Gravity biases a loose sheet to hang downward.
    solved[i]=Vector3.Lerp(solved[i],rest[i],.002f);solved[i].y-=.00001f;
    solved[i]+=Contact(solved[i]);
   }
  }
  var delta=new Vector3[rest.Length];for(int i=0;i<rest.Length;i++)delta[i]=solved[i]-rest[i];
  Vector3 Warp(Vector3 v){
   if(v.y>=high)return v;
   if(transportRadius>0){
    // Spatial neighbours give one continuous displacement on both sides of
    // the angular cut, including thickness faces and connected front detail.
    Vector3 offset=Vector3.zero;float total=0,variance=2*transportRadius*transportRadius;
    for(int j=0;j<rest.Length;j++){float weight=MathF.Exp(-(v-rest[j]).sqrMagnitude/variance);offset+=delta[j]*weight;total+=weight;}
    float pin=Math.Clamp((high-v.y)/.06f,0,1);pin=pin*pin*(3-2*pin);
    return v+offset*(pin/Math.Max(total,1e-20f));
   }
   float y=Math.Clamp((v.y-low)/step,0,H-1.001f);int h=(int)y;
   float angle=MathF.Atan2(v.x,v.z);if(angle<0)angle+=2*MathF.PI;
   Vector3 Row(int row){
    float t=Math.Clamp((angle-begin[row])/(end[row]-begin[row])*(A-1),0,A-1.001f);int a=(int)t;
    return Vector3.Lerp(delta[row*A+a],delta[row*A+a+1],t-a);
   }
   return v+Vector3.Lerp(Row(h),Row(h+1),y-h);
  }
  var positions=new Vector3[basis.Length];var normals=new Vector3[basis.Length];
  bool pass=true;string reason=null;float moveMax=0,stretchMax=1;int changed=0;
  const float epsilon=.0005f;
  for(int i=0;i<basis.Length;i++){
   var v=basis[i];positions[i]=Warp(v);float move=(positions[i]-v).magnitude;moveMax=Math.Max(moveMax,move);if(move>.000001f)changed++;
   var x=(Warp(v+Vector3.right*epsilon)-Warp(v-Vector3.right*epsilon))/(2*epsilon);
   var y=(Warp(v+Vector3.up*epsilon)-Warp(v-Vector3.up*epsilon))/(2*epsilon);
   var z=(Warp(v+Vector3.forward*epsilon)-Warp(v-Vector3.forward*epsilon))/(2*epsilon);
   var n=sourceNormals[i];normals[i]=(n.x*Vector3.Cross(y,z)+n.y*Vector3.Cross(z,x)+n.z*Vector3.Cross(x,y)).normalized;
   if(Vector3.Dot(x,Vector3.Cross(y,z))<.2f){pass=false;reason="local foldover";}
  }
  for(int i=0;i<triangles.Length;i++){
   int a=triangles[i],b=triangles[i/3*3+(i+1)%3];float length=(basis[a]-basis[b]).magnitude;
   if(length>.0001f)stretchMax=Math.Max(stretchMax,(positions[a]-positions[b]).magnitude/length);
  }
  if(moveMax>maxMove||stretchMax>maxStretch){pass=false;reason="shape budget exceeded";}
  return (positions,normals,pass,reason,moveMax,stretchMax,changed);
 }
}
