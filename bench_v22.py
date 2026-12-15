"""Repeatable synthetic captions, signs, quote and meaning controls. No desktop access."""
import argparse, json, re, sys
from pathlib import Path
from statistics import median
from time import perf_counter as clock, sleep, process_time
from PIL import Image, ImageFont, ImageDraw, ImageFilter

SIZE=(1280,720)
# Independent keywords for each sentence. Actual strings saved for review.
SAY=[
 ("Go now.","走|去|出发"),("I can help.","帮"),("Run!","跑|逃"),
 ("Wait!","等|慢着"),("Are you okay?","好|没事"),("I'm fine.","好|没事|很好"),
 ("No.","不|没"),("I know.","知道|懂"),("Stay here.","留|待|呆"),
 ("Come on!","来|快|走|加油"),("We have to go.","走|离开"),("Hurry!","快|赶紧"),
 ("Why?","为什|干嘛"),("I trust you.","信"),("Look out!","小心|当心|注意"),
 ("Stop!","停|住手"),("I can't see him.","不|没"),("Help!","救|帮"),
 ("It's late.","晚|迟"),("We need food.","吃|食物"),("Keep moving.","走|前进|继续"),
 ("Quiet!","安静|嘘|别出声"),("He is waiting.","等"),("Listen!","听"),
 ("I'm sorry.","抱歉|对不起|对不住"),("We should leave.","离开|走"),("Not now.","不|别|没"),
 ("Thanks.","谢"),("I am here.","在|这"),("Let's go","走|出发|去")]
SHOPS=['TV','Pet','Book','Toy','Shoe','Grocery','Hardware','Furniture','Candy','Drug']
DEV=[n+' Store' for n in SHOPS]+[
 'TV STORE','TV-store','tv store','Room 11','Store the water.','Store some food.',
 'Data store','Storage','Go to the TV store.','The hardware store is closed.',
 'I need a spark plug.','Fire hydrant','Stay here.','Leave now.','Why?',
 'Open the gate.','Look out!','Are you okay?', 'We should leave.',"Let's go!"]
HOLD=['Music store','Clothing store','Electronics Store','Coffee shop','Flower shop',
      'Room 23','Check the book store.','We can store these boxes here.','Storage room',
      'I need a spare tire.',"Don't leave me.",'Can you hear me?', 'The pet store is open.',
      'He is waiting for us.',"I don't trust her."]
SYMBOLS=['He said "Wait."','She asked, "Why?"','“Turn back!”',"I can't see.",
         'Where is Lee?', 'Go now!', 'Wait...','"Help!"','Really?!','Don’t move.']
DIGITS=['Room 11','11:30','It costs $11.','11%','3.5','[F11]','11 batteries','Chapter 11',
        'Version 2.1','Mr. Jones','Dr. Lee','U.S. Army','Level 11','Gate 11','11 minutes left.',
        '11:45 AM','Part II','Floor 11','Call 911','Box 11']
def canvas(lines,px=32,fg=232,bg=28):
    im=Image.new("L",SIZE,bg)
    font=ImageFont.truetype("arialbd.ttf",px)
    for j,line in enumerate(reversed(lines)):
        ImageDraw.Draw(im).text((640,604-44*j),line,font=font,fill=fg,anchor='mm',stroke_width=1,stroke_fill=0)
    return im

def quality():
    from engines import Translator,Recognizer
    class Measured(Recognizer):
        def regions(self,lines,scale):
            self.raw=" ".join(line.text for line in lines)
            return super().regions(lines,scale)
    tr,ocr=Translator(),Measured()
    rows=[]
    for n,s in enumerate(DEV+HOLD+SYMBOLS*4+DIGITS):
        group='dev' if n<30 else 'hold' if n<45 else 'marks' if n<85 else 'control'
        k=(n-45)//10 if group=='marks' else 0
        im=canvas([s],(33,19,28,42)[k],(232,192,120,204)[k])
        scene=ocr((im,True))
        raw=" ".join(b.text for b in scene.blocks)
        words=tr([raw])[0] if raw else None
        rows.append(dict(group=group,source=s,raw=ocr.raw,read=raw,output=words,
                         literal=tr([s])[0] if s!=raw else words))
    return rows

def play(timed_meaning=False):
    from pipeline import Pipeline
    from bench_v21 import VirtualOverlay
    from interface import Layers
    from unittest.mock import patch
    p=Pipeline()
    p.global_mode=True
    layers=Layers()
    rows=[]
    start=clock()
    try:
        while not p.ready:
            p.pump()
            if clock()-start>20: raise TimeoutError()
            sleep(.01)
        ready=round(1000*(clock()-start))
        clips=[]
        for n in range(30):
            script=[SAY[(n%10)*3+j] for j in range(2 if n%3==0 else 3)]
            # Vary the order across the two layouts, including two-sentence clips.
            if n>=10: script=script[1:]+script[:1]
            frames=[]
            for j,(s,_) in enumerate(script):
                for suffix in [s.split()[0][:2] if len(s)>5 else s[:1],s,s,s]:
                    ls=[v for v,_ in script[:j]]+[suffix]
                    frames.append(canvas(ls if n%2 else [" ".join(ls)]))
            frames.extend([frames[-1]]*2)
            clips.append((script,frames))
        for i,noun in enumerate(SHOPS):
            full=noun.upper()+' STORE'
            frames=[]
            for k,s in enumerate([full[:-3],full[:-2],full[:-1],full[:-2],full[:-3]]+[full]*6+['']*3):
                im=canvas(["Wait!"],bg=28+k)
                if s:
                    tile=Image.new("L",(450,66),28+k)
                    ImageDraw.Draw(tile).text((225,33),s,anchor="mm",fill=200,
                        font=ImageFont.truetype("arialbd.ttf",22 if i%3 else 28))
                    if k<5:
                        if i%2: tile=tile.rotate(5,fillcolor=28+k)
                        if i%3: tile=tile.filter(ImageFilter.GaussianBlur(.6))
                    im.paste(tile,(-194+k*48 if i%2 and k<5 else 130+k*6,150))
                frames.append(im)
            clips.append(([],frames))
        if timed_meaning:
            from review_v22 import HOLDOUT
            # Count layer presence independently of the semantic review.
            clips=[([(s,".")],[canvas([s])]*5) for s in DEV+HOLD+HOLDOUT]
        cpu=process_time()
        with patch("interface.d.Overlay",VirtualOverlay):
            for idx,(script,frames) in enumerate(clips):
                p.reset()
                layers.update([],(),SIZE,(0,0),26,78)
                start=clock()
                last=-1
                history=[]
                events=[]
                ids={}
                seen=set()
                def event(kind,t,key):
                    if (kind,key) not in seen:
                        events.append([kind,ids[key],round((t-start)*1000),p.frames])
                        seen.add((kind,key))
                hits=[None]*len(script)
                holes=set()
                calls=p.translation_count
                while (dt:=clock()-start)<len(frames)*.14:
                    k=int(dt/.14)
                    if k!=last and p.ocr_started is None:
                        p.frame(frames[k],clock())
                        last=k
                    p.pump()
                    active=[]
                    for region,tr in p.live().items():
                        if not tr.reading or tr.missing is not None:
                            continue
                        for unit in getattr(tr,"parts",None) or [tr]:
                            ticket=getattr(unit,"ticket",(region,unit.serial))
                            if ticket not in ids:
                                ids[ticket]=len(ids)
                                events.append(["ocr",ids[ticket],round((clock()-start)*1000),p.frames,
                                               p.epoch,region,unit.serial,unit.reading.text,round(p.ocr_ms,1)])
                            if unit.requested is not None:
                                event("request",unit.requested,ticket)
                            if unit.output:
                                event("translated",clock(),ticket)
                                active.append((region,ticket))
                    items=p.outputs()
                    layers.update(items,p.reserved(),SIZE,(0,0),26,78)
                    for region,ticket in active:
                        if region in layers.windows:
                            event("layer",clock(),ticket)
                    visible=[(r.text,z) for i,r,z in items if i in layers.windows]
                    ms=round((clock()-start)*1000)
                    read=[t.reading.text for t in p.live().values() if t.reading and t.missing is None]
                    if not history or history[-1][1:]!=[read,visible]:
                        history.append([ms,read,visible])
                    for j,(s,pattern) in enumerate(script):
                        ok=any(s.casefold() in src.casefold() and re.search(pattern,z) for src,z in visible)
                        if hits[j] is not None and not ok: holes.add(j)
                        visible_at=0 if timed_meaning else (4*j+1)*140
                        if ok and hits[j] is None and visible_at<=ms<len(frames)*140:
                            hits[j]=ms-visible_at
                    sleep(.009)
                rows.append(dict(text=[s for s,_ in script],hits=hits,holes=sorted(holes),
                                 requests=p.translation_count-calls,history=history,events=events))
        times=[t for row in rows for t in row['hits'] if t is not None]
        return dict(n=sum(len(r['hits']) for r in rows),hits=len(times),holes=sum(len(r['holes']) for r in rows),
                    median=median(times) if times else None,cpu=round(process_time()-cpu,2),
                    ready=ready,overlap=VirtualOverlay.overlaps,rows=rows)
    finally:
        layers.close()
        p.close()

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("--engine",type=Path)
    parser.add_argument("--quality",action="store_true")
    parser.add_argument("--meaning",action="store_true")
    opts=parser.parse_args()
    if opts.engine:
        assert (opts.engine/'pipeline.py').is_file()
        sys.path.insert(0,str(opts.engine.resolve()))
    data=quality() if opts.quality else play(opts.meaning)
    print(len(data) if opts.quality else {k:v for k,v in data.items() if k!='rows'})
    Path('reports',opts.name+'.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
