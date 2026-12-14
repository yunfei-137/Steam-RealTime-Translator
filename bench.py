"""Repeatable synthetic benchmark. Run this script with the build under test as cwd."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
import ctypes as c
import statistics as stats
from time import perf_counter as clock, sleep, process_time
import json
from PIL import Image, ImageDraw, ImageFont
import desktop as d
from verify import SENTENCES
from engines import Recognizer, Translator
from pipeline import Pipeline

CASES = [
 "Resume game","Main menu","New game","Load game","Subtitles","Sound effects",
 "Are you sure?", "I don't trust him.", "We should leave.", "I'll wait for you.",
 "Don't go in there.", "Where is the key?", "We can't stay here.", "Turn left at the bridge.",
 "Press [E] to talk.", "You need 4 tickets.", "Look behind the door.",
 "I can help you.", "Stay with me.", "There are 3 boats left.",
 "Continue", "Audio settings", "Return to main menu", "I won't leave you.",
 "Can you keep a secret?", "We have to go now.", "She isn't here.",
 "Press [Q] to open the map.", "Find 2 batteries.", "Wait for {name}.",
 "Don't turn right.", "I'll be back soon."
]


def quality():
    engine=Translator()
    return [dict(source=s,output=engine(s),group="development" if i<20 else "holdout")
            for i,s in enumerate(CASES)]


def memory():
    fields=(c.c_size_t*12)()
    fields[0]=c.sizeof(fields)
    if not c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(-1),c.byref(fields),c.sizeof(fields)):
        raise c.WinError()
    return round(fields[1]/1048576,1)


def timed(cls,label,times):
    original=cls.__call__
    def wrap(self, item):
        t=clock()
        result=original(self,item)
        times[label]+=clock()-t
        return result
    cls.__call__=wrap


def sample(s, multi):
    if multi:
        from practice import fixture
        return fixture(0, first=s)
    im=Image.new("L",(888,200),36)
    ImageDraw.Draw(im).text((20,32),s,font=ImageFont.truetype("segoeui.ttf",30),fill=255)
    return im


def benchmark(multi=False):
    start=clock()
    times={"ocr":0,"translation":0}
    timed(Recognizer,"ocr",times)
    timed(Translator,"translation",times)
    p=Pipeline()
    p.global_mode=multi
    try:
        while not p.ready:
            p.pump()
            assert clock()-start < 30
            sleep(.005)
        startup=round((clock()-start)*1000,1)
        rows=[]
        def trial(s):
            p.reset()
            im=sample(s,multi)
            count=p.translation_count
            times.update(ocr=0,translation=0)
            t=clock()
            p.frame(im,t)
            first=None
            painted=0
            while clock()-t<4:
                p.pump()
                if multi:
                    items=p.outputs()
                    if len(items)>painted:
                        from interface import arrange
                        plans=arrange(items,p.reserved(),im.size,22,80)
                        painted=len(plans)
                        if painted and first is None:
                            first=clock()-t
                        if painted==6:
                            break
                elif p.dialogue.output:
                    d.panel(p.dialogue.output,26,78,860)
                    first=clock()-t
                    break
                sleep(.004)
            total=clock()-t
            ok=bool(first and p.translation_count>count)
            if multi:
                from practice import scene
                ok=ok and painted==6 and sorted(v.text for _,v,_ in items)==sorted(
                    text for _,_,text in scene(0,first=s) if text!='15')
            else:
                ok=ok and p.dialogue.reading.text==s
            return dict(text=s,ms=round(total*1000,2),first=round((first or 0)*1000,2),
                        ok=ok,requests=p.translation_count-count,
                        **{k:round(v*1000,2) for k,v in times.items()})
        trial("Welcome home.")
        wall,cpu=clock(),process_time()
        for _ in range(3):
            for s in SENTENCES:
                p.dialogue.cache.clear()
                rows.append(trial(s))
        duration=clock()-wall
        cpu=process_time()-cpu
        hit=trial(SENTENCES[-1])
        total=sorted(r['ms'] for r in rows)
        return dict(startup_ms=startup,p50=round(stats.median(total),2),p95=total[56],
                    first_p50=round(stats.median(r['first'] for r in rows),2),
                    under_1s=sum(ms<1000 for ms in total),failures=sum(not r['ok'] for r in rows),
                    seconds=round(duration,2),cpu_seconds=round(cpu,2),peak_working_set_mib=memory(),
                    cached_ms=hit["ms"],cache_requests=hit["requests"],samples=rows)
    finally:
        p.close()


if __name__=="__main__":
    mode=sys.argv[1]
    data=quality() if mode=="quality" else benchmark(mode=="multi")
    output=Path(sys.argv[2])
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    if mode!="quality":
        print({k:v for k,v in data.items() if k!="samples"})
