"""Clock-driven synthetic sequence through App.track. Never opens a game or grabs the desktop."""
import argparse
import json
import math
import re
import statistics
import sys
from pathlib import Path
from time import perf_counter as clock, process_time, sleep
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image, ImageFont, ImageDraw
from bench_v12 import peak_memory

# The rules check key meaning. Review the saved translations too.
LINES = [
    ("Wait!", "等|慢着"), ("Take the flashlight", "拿|带|取 手电"), ("Where is the exit?", "出口 哪"),
    ("We need a spark plug.", "我们|咱 需要|得 火花塞"),
    ("Run!", "跑|快逃"), ("Go back inside", "回 屋|里面|室内|进去|里边"),
    ("Open the gate.", "开 门"), ("Don't leave me here.", "别|不要|不 抛|留|丢|扔|让 这"),
    ("Spark Plug", "火花塞"), ("Look at the engine", "看|检查 发动机|引擎"),
    ("We should wait.", "我们|咱 等"), ("You can trust me.", "你 信 我"),
    ("Not now.", "现在|暂时 不|别|没"), ("Check the battery", "检查|查看|看看 电池|电瓶"),
    ("We have to go.", "我们|咱 走|离开"), ("We have to stay.", "我们|咱 留|待"),
    ("Stop!", "停|站住"), ("Fire Hydrant", "消防栓|消火栓"),
    ("The door is locked.", "门 锁"), ("We need to find some water.", "我们|咱 找 水"),
    ("Get out!", "出去|滚|走开|下车"), ("Use a wrench.", "用 扳手"),
    ("Go back outside", "回 外|出去"), ("She is safe now.", "她 安全|没事"),
    ("No!", "不|别"), ("[E] Spark Plug", r"\[E\] 火花塞"),
    ("Can you hear me?", "你 听 我"), ("He is waiting for us.", "他 等 我们"),
    ("Help!", "救|帮"), ("Take the car keys", "拿|带|取 钥匙"),
    ("I don't trust him.", "我 不 信 他"), ("Stay away from the window.", "离|远离|靠近 窗"),
]
DURATIONS = (.5,.8,1.2,1.6)
SIZE = (1280,720)


def frame(n,partial):
    s = LINES[n][0]
    image = Image.new("L", SIZE, 25)
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("arialbd.ttf", 36)
    if n in (3,19,27):
        s = s.rsplit(" ",2)[0] if partial else s
    def draw_line(x,y,text,fg=240):
        draw.text((x,y),text,font=font,anchor="mm",fill=fg,stroke_width=1,stroke_fill=0)
    if n in (7,23):
        left,right=s.split(" ",1)
        draw_line(640,536,left)
        draw_line(640,580,right)
    else:
        draw_line(640,580-(n%2)*34,s,239 if n%3 else 188)
    if n//4 in (2,5):
        for k,word in enumerate(("Settings","Options","Controls","Exit")):
            draw_line(200,80+75*k,word,255 if n%4==k else 160)
    return image


def ms(s):
    return round(s*1000,1)


def counts(rows):
    good=sorted(row["at"] for row in rows if row["at"] is not None)
    return dict(n=len(rows),on_time=len(good),read=sum(r["read"] is not None for r in rows),
                shown=sum(bool(r["zh"]) for r in rows),
                wrong=sum(bool(r["zh"]) and r["at"] is None for r in rows),
                median=round(statistics.median(good),1) if good else None,
                p95=good[math.ceil(.95*len(good))-1] if good else None,
                mean_spare_ms=round(sum(r["remaining"] for r in rows)/len(rows),1))


class VirtualOverlay:
    live={}
    overlaps=0

    def __init__(self):
        self.hwnd=id(self)

    def show(self,image,x,y):
        from interface import intersects
        box=(x,y,x+image.width,y+image.height)
        type(self).overlaps+=sum(intersects(box,b) for k,b in self.live.items() if k!=self.hwnd)
        self.live[self.hwnd]=box

    def hide(self):
        self.live.pop(self.hwnd,None)

    close=hide


def replay():
    from diagnostics import Timeline
    from main import App
    from interface import Layers
    from pipeline import Pipeline
    import desktop as d
    images=[(frame(i,False),frame(i,True)) for i in range(len(LINES))]
    ends=[]
    rows=[]
    for i,(s,_) in enumerate(LINES):
        duration=DURATIONS[i%4]
        ends.append(round((ends[-1] if ends else 0)+duration,3))
        rows.append(dict(source=s,duration=duration,grab=None,read=None,at=None,remaining=0,
                         zh=[],layers=[],raw=[],old_after_read=0,blank_after_correct=0))
    import bisect
    virtual=VirtualOverlay
    virtual.live.clear()
    virtual.overlaps=0
    started=clock()
    p=Pipeline()
    app=App.__new__(App)
    app.__dict__.update(pipe=p,region=(0,0,*SIZE),size=SIZE,valid=lambda:True,target=1,process=2,
        freeze=None,shot=None,check_mode=None,tracking=False,next_frame=0,overlay=virtual(),
        layers=Layers(),hud=None,badge=None,border=SimpleNamespace(matches=lambda *_:False),
        timeline=Timeline(),live_status=lambda *_:None,inspect_live=lambda *_:None,
        px=SimpleNamespace(get=lambda:26),alpha=SimpleNamespace(get=lambda:78),
        capture_seconds=0,paint_count=0,paint_seconds=0)
    p.global_mode=True
    while not p.ready:
        p.pump()
        if clock()-started>20:
            raise TimeoutError("engines")
        sleep(.005)
    ready=ms(clock()-started)
    first_frame={}
    def capture(_):
        t=clock()-start
        i=min(bisect.bisect_right(ends,t),len(rows)-1)
        offset=t-(ends[i-1] if i else 0)
        if rows[i]["grab"] is None:
            rows[i]["grab"]=ms(offset)
            first_frame[i]=p.frames+1
        return images[i][int(offset<.14)]
    def yes(*_):
        return True
    def geometry(*_):
        return (0,0,*SIZE)
    checks=0
    try:
        with patch.multiple(d,visible=yes,clear_view=yes,client=geometry,game_area=geometry,
                            capture=capture,Overlay=virtual):
            cpu=process_time()
            start=clock()
            while clock()-start<ends[-1]:
                app.track(clock())
                t=clock()-start
                i=bisect.bisect_right(ends,t)
                if i>=len(rows):
                    break
                dt=t-(ends[i-1] if i else 0)
                row=rows[i]
                goal,rules=LINES[i]
                raw=[(j,tr) for j,tr in p.live().items() if tr.reading and tr.missing is None
                     and tr.reading.box[1]>400]
                readings=" ".join(tr.reading.text for _,tr in sorted(raw,key=lambda q:q[1].reading.box[1]))
                if readings and readings not in row["raw"]:
                    row["raw"].append(readings)
                if readings.casefold()==goal.casefold() and row["read"] is None:
                    row["read"]=ms(dt)
                    row["trace"]=dict(first_frame=first_frame.get(i),frame=p.frames,
                        tracks=[(j,tr.serial) for j,tr in raw],ocr_ms=round(p.ocr_ms,1))
                shown=[(j,r.text,z) for j,r,z in p.outputs()
                       if j in app.layers.windows and r.box[1]>400]
                if readings.casefold()==goal.casefold() and any(p.tracks[j].missing is not None for j,_,_ in shown):
                    row["old_after_read"]+=1
                    row["old_last_ms"]=ms(dt)
                if row["at"] is not None and not shown:
                    row["blank_after_correct"]+=1
                if shown:
                    layer=" | ".join(z for j,s,z in shown)
                    if layer not in row["layers"]:
                        row["layers"].append(layer)
                if readings.casefold()==goal.casefold():
                    z="".join(tr.output or "" for j,tr in sorted(raw,key=lambda q:q[1].reading.box[1])
                              if j in app.layers.windows)
                    if z and z not in row["zh"]:
                        row["zh"].append(z)
                    # Do not accept obvious source echoes or private-use glyphs.
                    clean = not re.search(r"[A-Za-z]{3,}|[\ue000-\uf8ff]", z)
                    if row["at"] is None and z and clean and all(re.search(w,z) for w in rules.split()):
                        row["at"]=ms(dt)
                        row["remaining"]=ms(ends[i]-t)
                        row["trace"].update(last_model_batch_ms=round(p.translation_ms,1),
                            after_read_ms=round(ms(dt)-row["read"],1),
                            layer_ms=round(app.timeline.paint_ms,1),direct=p.direct,hits=p.hits)
                checks+=1
                sleep(.016 if p.batch is not None or p.ocr_started is not None else .032)
            cpu=round(process_time()-cpu,3)
        metrics=dict(total=counts(rows),groups={str(t):counts([r for r in rows if r["duration"]==t])
             for t in DURATIONS},ready_ms=ready,elapsed=ends[-1],cpu_s=cpu,peak_mib=peak_memory(),
             frames=p.frames,checks=checks,ocr=p.returned,ocr_s=round(p.recognize.seconds,3),
             translate_s=round(p.translate.seconds,3),paints=app.paint_count,
             stale_ticks=sum(r["old_after_read"] for r in rows),
             blank_ticks=sum(r["blank_after_correct"] for r in rows),
             transient_overlaps=virtual.overlaps,rows=rows)
        # Separate warm checks from the timed sequence. Reuse only real cached results.
        hot=[]
        for n,row in enumerate(rows):
            s=row["source"]
            cached=s in p.cache or any(isinstance(key,tuple) and len(key)>2 and key[2]==s for key in p.cache)
            if not cached or row["at"] is None or n in (7,23):
                continue
            p.reset()
            t0=clock()
            p.frame(images[n][0],t0)
            prior=p.hits
            duration=None
            while clock()-t0<1:
                p.pump()
                app.layers.update(p.outputs(),p.reserved(),SIZE,(0,0),26,78)
                if any(r.text==s and j in app.layers.windows and zh in row["zh"]
                       for j,r,zh in p.outputs()) and p.hits>prior:
                    duration=ms(clock()-t0)
                    break
                sleep(.016)
            hot.append([s,duration])
        metrics["warm_replay"]=hot
        return metrics
    finally:
        p.close()
        app.layers.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("--engine",type=Path,help="Use a local v2 source snapshot")
    args=parser.parse_args()
    if args.engine:
        assert (args.engine/"main.py").is_file()
        sys.path.insert(0,str(args.engine.resolve()))
    data=replay()
    Path("reports",args.name+".json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print({k:v for k,v in data.items() if k not in ("rows","warm_replay")})
