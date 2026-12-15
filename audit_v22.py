"""Review synthetic reports only. No desktop input or audio."""
from pathlib import Path
from collections import Counter
from statistics import median
import json, re, math

def load(name):
    return json.loads(Path("reports","v22-"+name+".json").read_text("utf8"))


def stats(values):
    if not values:
        return [0,None,None]
    return [len(values),median(values),sorted(values)[math.ceil(len(values)*.95)-1]]


def punctuation(data):
    marks=[r for r in data if r["group"]=="marks"]
    controls=[r for r in data if r["group"]=="control"]
    def symbols(s):
        table=str.maketrans('“”’？！。','""\'?!.')
        return re.findall(r"""[.!?"']""",(s or '').translate(table).replace('……','...'))
    out={}
    for field in ('raw','read','output'):
        correct=returned=expected=exact=0
        for r in marks:
            a,b=symbols(r['source']),symbols(r.get(field))
            if field=='output':
                a=[s for s in a if s!="'"]  # English contractions need no Chinese apostrophe
            exact+=a==b
            correct+=sum((Counter(a)&Counter(b)).values())
            returned+=len(b)
            expected+=len(a)
        out[field]=dict(exact=exact,correct=correct,returned=returned,expected=expected,
                        precision=round(correct/max(1,returned),3),recall=round(correct/expected,3))
    nums=lambda s:re.findall(r'\d+(?:[.:]\d+)?',s or "")
    out["controls"]=dict(n=len(controls),read=sum(bool(r["read"]) for r in controls),
        number_changes=[r["source"] for r in controls if r["read"] and
                       nums(r["source"])!=nums(r["output"])],
        skipped=[r["source"] for r in controls if not r["read"]])
    return out


def replay(name):
    d=load("play-"+name)
    times=[]
    spare=[]
    gaps=0
    fragments=flips=prompts=calls=0
    sign_times=[]
    residual=[]
    shops=iter(("电视","宠物","书店","玩具","鞋店","杂货","五金","家具","糖果","药"))
    correct_times=[]
    partial_returns=0
    for r in d["rows"]:
        if r["text"]:
            times.extend(t for t in r["hits"] if t is not None)
            for j,t in enumerate(r["hits"]):
                spare.append((len(r["hits"])*4+2-4*j-1)*140-t if t is not None else 0)
            gaps+=len(r["holes"])
            continue
        calls+=r["requests"]
        category=next(shops)
        correct=False
        once=False
        prev=()
        seen=False
        prompt=False
        for t,_,items in r["history"]:
            prompt|=any(s.lower()=="wait!" and "等" in z for s,z in items)
            signs=tuple(z for s,z in items if s.lower()!="wait!")
            if t<700 and signs!=prev:
                flips+=1
                fragments+=bool(signs)
                partial_returns+=int(bool(signs) and not prev and once)
                once|=bool(signs)
            if not correct and 700<=t<1540 and any(
                    s.lower().endswith(" store") and category in z and "店" in z
                    for s,z in items):
                correct_times.append(t-700)
                correct=True
            if not seen and 700<=t<1540 and any(s.lower().endswith(" store") for s,z in items):
                sign_times.append(t-700)
                seen=True
            if seen and t>=1540 and not signs:
                residual.append(t-1540)
                seen=False
            prev=signs
        prompts+=prompt
    return dict(total=d["n"],completed=stats(times),after_start=stats([t+140 for t in times]),
                spare=round(sum(spare)/len(spare),1),holes=gaps,overlap=d['overlap'],
                partial_changes=flips,partial_per_min=round(flips*60/7,1),
                partial_shown=fragments,partial_returns=partial_returns,
                sign_correct=stats(correct_times),sign_visible=stats(sign_times),
                sign_exit_ms=stats(residual),prompt=prompts,model_items=calls,cpu=d['cpu'])


def quick(prefix):
    keys=("A","B","C")
    results=[]
    for key in keys:
        base,new=load("old"+key),load("final"+key)
        data=base if prefix=="old" else new
        common=set(dict(base["warm_replay"]))&set(dict(new["warm_replay"]))
        values=[v for s,v in data["warm_replay"] if s in common and v is not None]
        slowest=max(data['rows'],key=lambda r:r['at'] or 0)
        results.append(dict(**data['total'],cpu=data["cpu_s"],peak=data["peak_mib"],
                            startup=data["ready_ms"],warm=stats(values),
                            slowest=[slowest["source"],slowest["at"]],gaps=data['blank_ticks'],
                            stale=data['stale_ticks'],overlap=data["transient_overlaps"]))
    return results


def meaning():
    # Manual review of these frozen outputs only. Do not reuse verdicts
    # on future engine runs. A changed timed result needs separate review.
    pairs=load('holdout')
    review=[]
    for key,version in [('old','v21'),('final','v22')]:
        marks=load('marks-'+key)[:45]
        timed=load('timed-'+key)['rows']
        cases=[(r['source'],r['read'],r['output']) for r in marks]
        cases.extend((r['source'],*r[version]) for r in pairs)
        assert len(cases)==len(timed)==60
        for i,((src,read,out),row) in enumerate(zip(cases,timed)):
            assert row['text']==[src]
            if key=='old':
                review.append(dict(source=src))
            first=next(((t,z) for t,_,items in row['history'] if t<700
                        for s,z in items if s.casefold()==src.casefold()),None)
            review[i][version]=dict(read=read,output=out,first=first,
                                    matches=bool(first and first[1]==out))
    return review


if __name__=="__main__":
    data={s:dict(quick=quick(s),marks=punctuation(load("marks-"+s)),play=replay(p))
          for s,p in (("old","before"),("final","stops"))}
    data['paired']=meaning()
    Path("reports/v22-audit.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    for s in ('old','final'):
        values=data[s]
        print(s,values["marks"],values["play"],[r["median"] for r in values["quick"]])
