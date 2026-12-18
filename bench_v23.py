"""Offline comparison. All cases are invented, no game capture or audio."""
import argparse
import json
import os
from pathlib import Path
import sys
from time import perf_counter as clock, process_time, sleep

DEV = """New Game
DELETE
Delete
Episode 2
Game 3
SAVE
Chapter 9
New Name
New Gang
SODA FOUNTAIN
Kenny, Katjaa, and Duck
Talk To Alex and Duck
Ask Sam
Open the door.
Talk to the guard
Look at the window
Check the car
Wait for us.
Follow her.
I saw a duck.
Duck!
The weather took a turn for the worse.
His condition took a turn for the better.
Tell me if she gets worse.
Please turn around.
It's your turn.
Take a break.
We are going to rest for a bit.
She has a broken radio.
The car broke down.
He does not know her.
Don't open the door.
We have 11 bottles.
I can't hear him.
Turn left.
We need a new tire.
I will come back.
Please come inside.
They have no food.
The shop is closed.""".splitlines()
# Separate scene families. Keep sealed during development.
HOLD = """Slot 6
Continue
Are you sure?
Cancel
Speak with Max and Rose
Help Jack
A rose for you.
The crane is broken.
Press the button twice.
He isn't my brother.
Don't move!
We have two minutes left.
She didn't take it.
I have your back.
You can count on me.
This is getting out of hand.
It's getting dark.
The power is out.
He is running out of time.
The keys are on the table.""".splitlines()

# 30 distinct utterances. Each head/tail boundary moves while text grows.
PAIRS = [
    ("Wait!", "We should go back to", "the farm."),
    ("Stop!", "I think we can help", "the others."),
    ("Listen!", "The kids are waiting for", "their parents."),
    ("I know.", "We need to talk about", "the plan."),
    ("I'm sorry.", "He was looking for", "his sister."),
    ("Look out!", "He ran out of", "the house."),
    ("No.", "We don't have enough", "clean water."),
    ("Stay here.", "I left the keys in", "the truck."),
    ("Why?", "The weather took a turn for", "the worse."),
    ("Go now.", "Her condition took a turn for", "the better."),
    ("Help!", "We are going to", "the station."),
    ("Quiet!", "There is someone behind", "the door."),
    ("Thanks.", "I have to check on", "my brother."),
    ("Come on!", "They went back to", "the store."),
    ("Hurry!", "We are running out of", "time."),
    ("It's late.", "She needs to get some", "sleep."),
    ("Run!", "They are coming through", "the gate."),
    ("I'm fine.", "The medicine is in", "the bag."),
    ("Let's go!", "We must get out of", "this town."),
    ("Stay here.", "We should wait for", "the doctor."),
    ("Go now.", "We can stay here for", "a while"),
    ("I know.", "We need a little more", "time"),
    ("Wait!", "I think we should leave", "now"),
    ("Help!", "She is still in", "the car"),
    ("Stop!", "He doesn't have any", "food"),
    ("Look out!", "The road is blocked by", "a tree."),
    ("Why?", "We can't get across", "the river."),
    ("No.", "We can't leave without", "her."),
    ("Thanks.", "She will be back in", "an hour."),
    ("I'm sorry.", "We couldn't find", "your friend."),
]


def semantic():
    from bench_v22 import canvas
    from engines import Recognizer, Translator
    from interface import arrange
    from pipeline import Pipeline
    from unittest.mock import patch,Mock
    from time import perf_counter
    rec,tr=Recognizer(),Translator()
    rows=[]
    # Stage isolation here. Real timed queue measured in dialogue().
    with patch("pipeline.Worker",side_effect=[Mock(),Mock()]):
        p=Pipeline()
    p.global_mode=True
    p.translate.receive.return_value=p.recognize.receive.return_value=[]
    for text in DEV+HOLD:
        p.reset()
        im=canvas([text])
        start=clock()
        scene=rec((im,True))
        p.observe(scene,start)
        p.pump(start+.1)
        read=' '.join(b.text for b in scene.blocks)
        shown=p.outputs()
        out=shown[0][2] if shown else tr([read])[0] if read else None
        plan=arrange([(0,scene.blocks[0],out)],p.reserved(),im.size,26,78) if out else {}
        elapsed=round((clock()-start)*1000,1)
        rows.append(dict(text=text,read=read,out=out,ms=elapsed,placed=bool(plan),
                         direct=tr([text])[0],hold=text in HOLD))
    return rows


def unseen():
    # Frozen after choosing the routing policy. No second attempt or direct translation.
    lines="""Keep your voice down.
You were right about him.
Watch your step!
The bridge is gone.
I won't let her down.
I left it by the sink.
Are you hurt?
Nobody is coming.
The coast is clear.
My hands are tied.
It wasn't your fault.
There is no signal.
I owe you one.
They ran out of gas.
We're on our own.
Your son is asleep.
We can't afford to wait.
Stay behind me!
What are you after?
Leave the lights on.""".splitlines()
    return paced(lines)


def paced(lines=None):
    """One attempt per holdout. Evaluate content manually, including names."""
    import bench_v21 as bench
    old=bench.LINES,bench.DURATIONS
    try:
        bench.LINES=[(s,"") for s in (lines or HOLD)]
        bench.DURATIONS=(.8,1.2,.8,1.2)
        return bench.replay()
    finally:
        bench.LINES,bench.DURATIONS=old


def dialogue():
    from engines import Reading
    from regions import Scene
    from pipeline import Pipeline
    from interface import arrange
    p=Pipeline()
    p.global_mode=True
    until=clock()+20
    while not p.ready:
        if clock()>until: raise TimeoutError()
        p.pump()
        sleep(.01)
    rows=[]
    try:
        for j,(a,head,end) in enumerate(PAIRS):
            p.reset()
            t0=clock()
            last=-1
            events=[]
            previous=None
            complete=head+" "+end
            step=.12
            tokens=head.split()
            # Text changes in real time even if a translation is busy.
            inputs=[a]*3+[a+" "+" ".join(tokens[:k]) for k in range(1,len(tokens)+1)]
            if j in (5,15,25): inputs[-3]=None
            inputs+=[a+" "+head]*2
            if j<10:
                inputs+=[end[:3],end]
            else:
                inputs+=[a+" "+head+" "+end[:2],a+" "+complete]
            full=len(inputs)-1
            inputs+=[inputs[-1]]*6
            prev={}
            seen=set()
            while (dt:=clock()-t0)<len(inputs)*step:
                k=int(dt/step)
                if k!=last:
                    last=k
                    s=inputs[k]
                    blocks=[Reading(s,(95,480,95+min(1050,len(s)*14),510))] if s else []
                    if j>=25:blocks.append(Reading("BACK",(65,150,165,180)))
                    p.observe(Scene(tuple(blocks)),clock())
                p.pump()
                visible=p.outputs()
                plan=arrange(visible,p.reserved(),(1280,720),26,78,prev)
                prev={i:(plan[i],r.box,(z,26,78)) for i,r,z in visible if i in plan}
                units=[]
                for i,tr in p.live().items():
                    if not tr.reading or tr.reading.box[1]<400:continue
                    for unit in tr.parts or [tr]:
                        if unit.output and i in plan:
                            units.append([unit.reading.text,unit.output,*plan[i][1:]])
                if units!=previous:
                    events.append([round((clock()-t0)*1000),units])
                    previous=units
                sleep(.009)
            rows.append(dict(first=a,second=complete,full_ms=round(full*step*1000),
                             exit_ms=round(len(inputs)*step*1000),roll=j<10,events=events))
    finally:
        p.close()
    return rows


def regression():
    import bench_terms,bench_wrap,bench_dialogue,bench_v12
    return dict(terms=bench_terms.measure(),wrap=bench_wrap.run(),
                dialogue=bench_dialogue.run(),menu=bench_v12.evaluate())


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument("kind",choices=["semantic","dialogue","regression","vision","paced","unseen"])
    ap.add_argument("name")
    ap.add_argument("--engine",type=Path)
    ap.add_argument("--mode",choices=["A","B","C","BC"],default="BC")
    opts=ap.parse_args()
    os.environ["YINGCI_MODE"]=opts.mode
    if opts.engine:
        assert (opts.engine/"pipeline.py").is_file()
        sys.path.insert(0,str(opts.engine.resolve()))
    if opts.kind=="vision":
        from vision_bench import vision
    start,cpu=clock(),process_time()
    rows=globals()[opts.kind]()
    report=dict(mode=opts.mode,seconds=round(clock()-start,3),cpu=round(process_time()-cpu,3),rows=rows)
    if not opts.engine:
        from local_mt import backend
        report["optional"]=dict(used=backend.used,late=backend.late,errors=backend.fallbacks)
    print(opts.name,len(rows),report['seconds'],report['cpu'])
    Path('reports',opts.name+'.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
