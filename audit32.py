"""Local review. Never read game content or images."""
import ast
import json
from pathlib import Path
from control30 import CONTROL,REV

def load(key):
    return json.loads(Path("reports/v32-"+key+".json").read_text("utf8"))

def layers(file):
    return ast.dump(next(n for n in ast.parse(file.read_text("utf8")).body
                         if isinstance(n,ast.ClassDef) and n.name=="Layers"))

def intervals(key):
    rows=load(key)["rows"]
    result=[]
    for i,r in enumerate(rows):
        for is_tail in (False,True):
            source=r["second" if is_tail else "first"]
            start=r["full_ms"] if is_tail else 0
            end=r["full_ms"]-120 if r["roll"] and not is_tail else r["exit_ms"]
            spans=[]
            duplicate=0
            events=r["events"]+[[end,[]]]
            for (t,items),(u,_) in zip(events,events[1:]):
                a,b=max(start,t),min(end,u)
                if a>=b:
                    continue
                matches=[x for x in items if x[0]==source and x[1]]
                if matches:
                    duplicate+=int(len(matches)>1)
                    if spans and spans[-1][1]==a:
                        spans[-1][1]=b
                    else:
                        spans.append([a,b])
            result.append(dict(row=i,tail=is_tail,longest=max((r-l for l,r in spans),default=0),
                               duplicate=duplicate,interruptions=max(0,len(spans)-1)))
    return dict(n=len(result),visible300=sum(r["longest"]>=300 for r in result),
                interruptions=sum(r["interruptions"] for r in result),
                duplicate=sum(r["duplicate"] for r in result),rows=result)

if __name__=="__main__":
    same={f:Path(f).read_text("utf8")== (CONTROL/f).read_text("utf8")
          for f in ("desktop.py","window_feed.py","window_mode.py","input_mode.py")}
    same["Layers"]=layers(Path("interface.py"))==layers(CONTROL/"interface.py")
    same["affinity"]=load("affinity-old")==load("affinity-new")
    assert all(same.values()),same
    result=dict(control=REV,checks=same,ev_file_verified=False)
    for name in ("old-cross","cross","old-talk","talk"):
        result[name]=intervals(name)
        print(name,{k:v for k,v in result[name].items() if k!="rows"})
    for name in ("base","quick","confirm"):
        result[name]=load(name)["total"]
        print(name,result[name])
    Path("reports/v32-summary.json").write_text(json.dumps(result,indent=2),encoding="utf8")
