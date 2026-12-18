"""Review the frozen v2.3 synthetic comparison, never read private game files."""
import json
from math import ceil
from pathlib import Path
from statistics import median

def load(name):
    return json.loads(Path("reports","v23-"+name+".json").read_text("utf8"))

def stats(values):
    data=sorted(values)
    return [len(data),round(median(data),1),data[ceil(.95*len(data))-1]] if data else [0,None,None]


def dialogue(name):
    rows=load("adapt-talk" if name=="adapt-talk" else "dialogue-"+name)["rows"]
    result=[]
    for i,r in enumerate(rows):
        for field in ("first","second"):
            src=r[field]
            start=0 if field=="first" else r["full_ms"]
            stop=r["full_ms"]-120 if field=="first" and r["roll"] else r["exit_ms"]
            marks=[]
            for ms,units in r["events"]:
                z=next((u[1] for u in units if u[0]==src),None)
                if marks and marks[-1][1]==z: continue
                marks.append((ms,z))
            marks.append((stop,None))
            intervals=[(max(t,start),min(stop,end),z) for (t,z),(end,_) in zip(marks,marks[1:])
                       if z and max(t,start)<min(stop,end)]
            # Manual review for this frozen corpus. Do not infer quality from an OCR hit.
            good=[(a,b,z) for a,b,z in intervals if not any(bad in z for bad in
                  ("时已来迟","药已入囊","离开没有她","道被一树所阻","出家出家"))]
            longest=max((b-a for a,b,z in good),default=0)
            total=sum(b-a for a,b,z in good)
            result.append(dict(clip=i,part=field,read=bool(intervals),shown=bool(good),
                               first_word_ms=0 if field=="first" else 360,
                               complete_ms=start,exit_ms=stop,
                               first_good_ms=good[0][0] if good else None,
                               last_good_ms=good[-1][1] if good else None,
                               gap_ms=sum(b[0]-a[1] for a,b in zip(good,good[1:])),
                               gap_count=max(0,len(good)-1),total_ms=total,longest_ms=longest,
                               cps=round(len(good[0][2])*1000/longest,1) if longest else None,
                               latency=good[0][0]-start if good else None,
                               from_first_word=good[0][0]-(0 if field=="first" else 360) if good else None))
    return dict(complete=sum(x["read"] for x in result),accepted=sum(x["shown"] for x in result),
                gaps=sum(x['gap_count'] for x in result),n=len(result),
                longest=stats([x['longest_ms'] for x in result]),
                from_first_word=stats([x["from_first_word"] for x in result if x['shown']]),
                latency=stats([x["latency"] for x in result if x['shown']]),
                cps=stats([x["cps"] for x in result if x['shown']]),items=result)


def meaning():
    old=load("semantic-old")["rows"]
    new=load("semantic-final")["rows"]
    # Manual judgments on this set only. For ambiguous examples, scene assumptions
    # are: save menu, real person by name, object not taken, crane as machine.
    wrong={1,3,4,5,9,10,11,12,20,28,40,47,49,52,53,56,57}
    remaining={47,49,52,53,56,57}
    result=[]
    for i,(a,b) in enumerate(zip(old,new)):
        assert a["text"]==b["text"]
        result.append(dict(source=a["text"],hold=a["hold"],before=a['out'],after=b['out'],
                           old_ok=i not in wrong,new_ok=i not in remaining,
                           old_read=a['text'].casefold()==a['read'].casefold(),
                           new_read=b['text'].casefold()==b['read'].casefold()))
    return result


def quick(prefix,first=1):
    runs=[]
    for i in range(first,first+3):
        r=load(prefix+str(i))
        runs.append(dict(**r["total"],cpu_s=r["cpu_s"],peak_mib=r["peak_mib"],
                         warm_ms=stats([ms for _,ms in r["warm_replay"] if ms is not None]),
                         blank=r["blank_ticks"],stale=r["stale_ticks"],overlap=r["transient_overlaps"],
                         worst_ms=max(x["at"] or 0 for x in r["rows"])))
    return dict(runs=runs,median=median(r['median'] for r in runs),p95=median(r['p95'] for r in runs))


if __name__=="__main__":
    data={n:dialogue(n) for n in ('old','final','verified','adapt-talk')}
    for k,v in data.items():
        print(k,{n:t for n,t in v.items() if n!='items'})
    data["meaning"]=meaning()
    data["quick"]={n:quick(n,2 if n=="race" else 1)
                   for n in ("old","new","peer","race","control","adaptive","light","select")}
    for name,r in data["quick"].items():
        print(name,r["median"],r["p95"])
    Path("reports/v23-review.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
