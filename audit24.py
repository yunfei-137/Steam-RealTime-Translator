"""Frozen, manually reviewed synthetic timelines. No runtime translation rules."""
from pathlib import Path
import json
from statistics import median
from math import ceil

def load(s):
    return json.loads(Path("reports/v24-"+s+".json").read_text("utf8"))

def distribution(values):
    values=sorted(v for v in values if v is not None)
    if not values:return None
    return dict(n=len(values),median=median(values),p95=values[ceil(.95*len(values))-1],worst=values[-1])

def run(prefix):
    rows=[]
    for n in '123':
        r=load(prefix+n)
        rows.append(dict(**r["total"],ready=r["ready_ms"],cpu=r["cpu_s"],peak=r["peak_mib"],
                         warm=distribution([t for _,t in r["warm_replay"]]),
                         worst=max(x["at"] or 0 for x in r["rows"]),
                         stale=r["stale_ticks"],blank=r["blank_ticks"],overlap=r["transient_overlaps"]))
    return dict(median=median(x['median'] for x in rows),p95=median(x['p95'] for x in rows),runs=rows)

def review(name,rejected):
    rows=[]
    for i,r in enumerate(load(name)["rows"]):
        for part in ('first','second'):
            first=0 if part=='first' else 360
            complete=0 if part=='first' else r['full_ms']
            stop=r['full_ms']-120 if part=='first' and r["roll"] else r["exit_ms"]
            source=r[part]
            marks=[]
            for ms,units in r['events']:
                item=next((u for u in units if u[0]==source),None)
                if marks and marks[-1][1]==item:continue
                marks.append((ms,item))
            marks.append((stop,None))
            times=[(max(t,complete),min(stop,e),item) for (t,item),(e,_) in zip(marks,marks[1:])
                   if item and max(t,complete)<min(stop,e)]
            accepted=times if (i,part) not in rejected else []
            longest=total=stretch=holes=gap=jump=0
            end=None
            prev=None
            for a,b,u in accepted:
                if end is not None and a>end:
                    holes+=1
                    gap+=a-end
                if prev and prev[2:]!=u[2:]:jump+=1
                stretch=(stretch if a==end and prev[1]==u[1] else 0)+b-a
                total+=b-a
                longest=max(stretch,longest)
                prev=u
                end=b
            start=accepted[0][0] if accepted else None
            rows.append(dict(clip=i,part=part,source=source,first_word_ms=first,complete_ms=complete,
                             exit_ms=stop,first_good_ms=start,last_good_ms=end,
                             outputs=list(dict.fromkeys(u[1] for a,b,u in times)),
                             read=bool(times),accepted=bool(accepted),
                             latency_ms=start-complete if accepted else None,
                             from_first_ms=start-first if accepted else None,
                             holes=holes,gap_ms=gap,moves=jump,longest_ms=longest,total_ms=total,
                             cps=round(len(accepted[0][2][1])*1000/longest,2) if longest else None))
    return dict(n=len(rows),**{k:sum(x[k] for x in rows) for k in ("accepted","read","holes","gap_ms","moves")},
                **{k:distribution([x[k] for x in rows]) for k in ("longest_ms","total_ms","cps","latency_ms","from_first_ms")},items=rows)

def meaning(name,errors):
    rows=load(name)["rows"]
    data=[]
    for i,r in enumerate(rows):
        timed="zh" in r
        read=r["read"] is not None if timed else r["read"].casefold()==r["text"].casefold()
        visible=bool(r['zh']) if timed else r["placed"]
        data.append(dict(source=r["source"] if timed else r["text"],output=r["zh"] if timed else r["out"],
                         read=read,visible=visible,ok=bool(read and visible and i not in errors)))
    return dict(n=len(data),read=sum(x['read'] for x in data),ok=sum(x['ok'] for x in data),
                timed=timed,items=data)

if __name__=="__main__":
    report={n:run(n) for n in ("a","b","base","final","pair-old","pair-new")}
    report.update(original=review("original",{(15,"first"),(17,"second"),(25,"second")}),
                  before_subject_fix=review("last-talk",set()),
                  current=review("confirm",set()),
                  long_old=review("long-old",{(1,"second"),(5,"first"),(6,"second"),(8,"second")}),
                  long_new=review("confirm-long",set()),
                  semantic_old=meaning("terms-old",{47,49,52,53,56,57}),
                  semantic_new=meaning("last-terms",{47,52}),
                  hold_old=meaning("hold-old",{1,7,9,10,12}),
                  hold_first=meaning("hold-new",{7,9,10,12}),
                  hold_retest=meaning("last-hold",{7,10,12}))
    for name,summary in report.items():
        print(name,{k:v for k,v in summary.items() if k in ("read","accepted","n","ok","median","p95","holes","moves")})
    Path("reports/v24-summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
