"""Component ablations, fixed input, synthetic probes. Uses the real output planner."""
import json,sys,os
from pathlib import Path
from unittest.mock import Mock,patch
from time import perf_counter as clock
mode=sys.argv[1]
if mode=="A":
    sys.path.insert(0,str(Path(".local/v30-control").resolve()))
os.environ["YINGCI_V32"]=mode
from engines import Reading,Translator
from regions import Scene
from interface import arrange
from pipeline import Pipeline
from local_mt import backend
from quality24 import clean
from test_v32 import BAD,GOOD
from bench32 import CROSS

samples="""Poor little dog.
My goodness!
Oh!
You got it!
Fine.
Lucky boy!
It didn't work!
That won't work.
Is everyone 0k?
Locked gates
Boarded-up doors
She runs the show.
The crane is broken.
The cable is broken.
A wire is dangling from the ceiling.
I didn't take the key.
She didn't take it.
Are they all right?
He left us behind.
I never saw him again.
She is on watch.
Get down!
You saved my life.
Did he make it?
Keep an eye on them.
They've been running the show.
I am in charge.
We should stop before the sun sets.
He's helping us.
What a mess!""".splitlines()
tr=Translator()
rows=[]
for s in samples:
    start=clock()
    z=tr([s])[0]
    rows.append([s,z,round(1000*(clock()-start),2)])
with patch("pipeline.Worker",side_effect=[Mock(),Mock()]):
    p=Pipeline()
p.global_mode=True
p.translate.receive.return_value=p.recognize.receive.return_value=[]
def observe(t,*readings):
    p.observe(Scene(tuple(Reading(*r) for r in readings)),t)
    p.pump(t)
    return p.outputs()
box=(100,480,640,512)
a="The road is clear."
p.cache[("v32/"+mode+"/"+backend.status,"dialogue",a,True) if backend.status=="混元对白" else a]="路上安全。"
observe(.1,(a,box))
dup=observe(.2,(a,box),(a,(107,481,639,514)))
far=observe(.3,(a,box),(a,(100,121,640,153)))
p.reset()
p.translate.send.reset_mock()
observe(.1,("The economy took a turn for",box))
p.pump(.6)
premature=p.translate.send.called
p.reset()
trace=[]
last={}
for n in range(3):
    r=Reading(a+" I think we can go on."*n,(100,485,810,517+n*36))
    z="路上安全。"+"我觉得可以继续走了。"*n
    plan=arrange([(1,r,z)],[r.box],(1280,720),26,78,last)
    img,x,y=plan[1]
    trace.append([n,x,y,img.height,"above" if y<485 else "below"])
    last={1:(plan[1],r.box,(z,26,78))}
from continuity import Continuity
def join(head,tail):
    flow=Continuity()
    for i in range(2):flow.advance([Reading(head,box)],i*.1)
    return flow.advance([Reading(tail,box)],.2)[0].text!=tail
negative=["He is safe.","Stop!","no.","what happened?","[E] Read","EXIT","2 days","Go on.","...","i know.","please stop.","sorry."]
out=dict(rows=rows,rejected=sum(not clean(s,z) for s,z in BAD),preserved=sum(clean(s,z)==z for s,z in GOOD),
         duplicate=len(dup),independent=len(far),premature=premature,anchor=trace,
         joined=sum(join(h,t) for _,h,t in CROSS),false_join=sum(join("She walked into the",t) for t in negative),
         enhanced=backend.used,late=backend.late,fallbacks=backend.fallbacks)
print({k:v for k,v in out.items() if k!="rows"})
Path("reports/v32-probe-"+sys.argv[-1]+".json").write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf8")
