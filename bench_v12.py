"""Offline measurements. No desktop input, window capture or user data."""
import argparse
import json
import re
import statistics
import sys
import time
import ctypes as c
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont

PAGES=[
    [('Full Screen','On'),('Resolution','1920 x 1080'),('Display Mode','Windowed'),
     ('Voice Volume','80%'),('Music Volume','50%'),('Show Subtitles','Off'),
     ('Graphics Quality','High'),('Invert Y Axis','No'),('Apply Changes','Back')],
    [('Master Volume','90%'),('Sound Effects','On'),('SFX Volume','65%'),
     ('Audio Language','English'),('Dialogue Volume','70%'),('Subtitles','Off'),
     ('Music Volume','40%'),('Speaker Setup','Stereo'),('Reset to Defaults','Back')],
    [('Mouse Sensitivity','60%'),('Controller','On'),('Invert Y Axis','No'),
     ('Vibration','Off'),('Controls','Keyboard'),('Move Forward','[W]'),
     ('Move Backward','[S]'),('Interact','[E]'),('Save Changes','Back')]
]


def menu(index,phase=0):
    img=Image.new("L",(1280,800),25+phase%8)
    draw=ImageDraw.Draw(img)
    face=ImageFont.truetype("segoeui.ttf",32)
    for n,(label,value) in enumerate(PAGES[index]):
        y=45+n*80
        draw.text((140,y),label,font=face,fill=255 if phase and phase%9==n else 235)
        draw.text((850,y),value,font=face,fill=165)
    return img


def peak_memory():
    """Own process peak working set only, including both workers."""
    class Stats(c.Structure):
        _fields_=[("size",c.c_uint32),("faults",c.c_uint32),("peak",c.c_size_t),
                  ("rest",c.c_size_t*7)]
    counters=Stats()
    counters.size=c.sizeof(counters)
    if c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(-1),c.byref(counters),counters.size):
        return round(counters.peak/1048576,1)
    return None


def evaluate():
    from engines import Recognizer,Translator
    from interface import arrange,intersects
    from pipeline import Pipeline
    from practice import fixture,scene
    from verify import SENTENCES
    rec,tr=Recognizer(),Translator()
    pages=[]
    for i,rows in enumerate(PAGES):
        view=rec((menu(i),True))
        values=[r.text for r in view.blocks]
        zh=tr(values)
        labels=[t for row in rows for t in row if re.search("[A-Za-z]{2}",t)]
        items=[(k,r,z) for k,(r,z) in enumerate(zip(view.blocks,zh)) if z]
        occupied=[r.box for r in view.blocks]+list(view.obstacles)
        plans=arrange(items,occupied,(1280,800),26,78)
        collisions=0
        for img,x,y in plans.values():
            rect=(x,y,x+img.width,y+img.height)
            collisions+=int(any(intersects(rect,other) for other in occupied))
            occupied.append(rect)
        shown=[view.blocks[k].text for k in plans]
        missing=[s for s in labels if s not in shown]
        protected=sum(any(l<=900 and r>839 and abs((t+b)/2-(64+n*80))<27
                          for l,t,r,b in occupied[:len(view.blocks)+len(view.obstacles)])
                      for n,(_,s) in enumerate(rows) if not re.search("[A-Za-z]{2}",s))
        pages.append(dict(expected=len(labels),missing=missing,collisions=collisions,
                          kept=protected,keep_expected=18-len(labels),translations=list(zip(values,zh))))
    del tr,rec
    clock=time.perf_counter
    start=clock()
    p=Pipeline()
    p.global_mode=True
    samples=[]
    try:
        while not p.ready:
            p.pump()
            if clock()-start>20:raise TimeoutError("engines")
            time.sleep(.005)
        ready=round(1000*(clock()-start),1)
        cpu=time.process_time()
        for n,s in enumerate(["The lights are still on."]+SENTENCES):
            inputs=fixture(0,first=s)
            expected=sorted(t for _,_,t in scene(0,first=s) if not t.isdigit())
            p.reset()
            p.cache.clear()
            t0=clock()
            p.frame(inputs,t0)
            first=None
            elapsed=None
            while clock()-t0<3:
                p.pump()
                items=p.outputs()
                if items:
                    plans=arrange(items,p.reserved(),inputs.size,26,78)
                    if plans and first is None:first=round((clock()-t0)*1000,1)
                    if len(plans)==6:
                        elapsed=round((clock()-t0)*1000,1)
                        break
                time.sleep(.008)
            ok=bool(elapsed and sorted(v.text for _,v,_ in p.outputs())==expected and
                    all(re.search("[一-鿿]",z) for _,_,z in p.outputs()))
            if n==0:
                cold_ms=round((clock()-start)*1000,1)
                cpu=time.process_time()
            else:
                samples.append(dict(first=first,all=elapsed,ok=ok,source=s,
                                    results=sorted((v.text,z) for _,v,z in p.outputs())))
        cpu=round(time.process_time()-cpu,3)
    finally:
        p.close()
    def metrics(name):
        times=sorted(row[name] if row[name] is not None else 3000 for row in samples)
        return dict(median=round(statistics.median(times),1),p95=times[18])
    return dict(ready=ready,cold=cold_ms,first=metrics("first"),all=metrics("all"),cpu=cpu,
                peak_working_set_mib=peak_memory(),
                failures=sum(not row["ok"] for row in samples),pages=pages,samples=samples)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--baseline",action="store_true",help="Use local verified v1.1 archive")
    opts=parser.parse_args()
    if opts.baseline:
        old=Path(".local/verify-asset11").resolve()
        if not (old/"pipeline.py").is_file():raise SystemExit("Local v1.1 snapshot not found")
        sys.path.insert(0,str(old))
    result=evaluate()
    out=Path("reports")/("v21-legacy.json" if opts.baseline else "v21-menu-after.json")
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print({k:v for k,v in result.items() if k not in ("pages","samples")})
    for page in result["pages"]:
        print(page["expected"],"missing",page["missing"],"protected",page["kept"],"/",page["keep_expected"])
