using System.Text.Json;
using RatkinFacePlaybackTest;

internal static class VisibilityFastChecks {
    static int Main(){
        const string front="front",back="back",middle="middle";
        string[] vocabulary=["unknown","actor-A","actor-B","actor-C","tie"];
        ApparelVisualRules59.Rule Rule(string def,int rank,string[] hides,string[] shows)=>new(){
            defName=def,priority=rank,hidesTags=hides,displayTags=shows};
        var policies=new ApparelVisualRules59.Rule[][]{
            [],
            [Rule("actor-B",5,[],[back]),Rule("not-worn",9,[back],[])],
            [Rule("actor-B",5,[front],[]),Rule("actor-C",4,[],[back])],
            [Rule("actor-A",9,[back],[front]),Rule("actor-B",8,[middle],[back]),Rule("actor-C",2,[],[middle])],
            [Rule("tie",4,[front],[front]),Rule("actor-A",4,[front],[front]),Rule("actor-B",4,[back],[back])],
            [Rule("actor-A",-3,[middle,back],[front]),Rule("actor-C",6,[front],[back])]
        };
        int cases=0,hidden=0,duplicates=0;
        foreach(var policy in policies){
            ApparelVisualRules59.Validate(policy);
            var rules=policy.ToDictionary(r=>r.defName,StringComparer.Ordinal);
            for(int length=0;length<=4;length++){
                int end=(int)Math.Pow(vocabulary.Length,length);
                for(int mask=0;mask<end;mask++){
                    var worn=new string[length];int n=mask;
                    for(int i=0;i<length;i++){worn[i]=vocabulary[n%vocabulary.Length];n/=vocabulary.Length;}
                    var expected=ApparelVisualRules59.Resolve(worn,rules).Where(d=>d.hiddenBy==null).Select(d=>worn[d.index]).ToArray();
                    var actual=ApparelVisualRules59.VisibleIds(worn,rules);
                    if(!actual.SequenceEqual(expected,StringComparer.Ordinal)||ReferenceEquals(actual,worn))
                        throw new InvalidDataException("Different ordered visual selection or caller-owned array");
                    cases++;
                    if(actual.Length<worn.Length)hidden++;
                    if(worn.Distinct().Count()!=length)duplicates++;
                }
            }
        }
        if(hidden==0||duplicates==0)throw new InvalidDataException("Inadequate negative cases");
        Console.WriteLine(JsonSerializer.Serialize(new{cases,withHiddenItems=hidden,withDuplicateNames=duplicates,orderedIdsIdentical=true,returnsIndependentArray=true}));
        return 0;
    }
}
