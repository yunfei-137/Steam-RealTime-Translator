"""Synthetic scrolling dialogue on a fixed clock. No game or screen access."""
import argparse
import json
from pathlib import Path
import re
from time import perf_counter as clock, sleep, process_time
from PIL import Image, ImageDraw, ImageFont
from pipeline import Pipeline,signature
from interface import arrange

# Distinct word/character reveals. Endings are brief. The movie advances regardless of load.
CASES=[
    ("We should head back to the station before the rain starts.", "车站|站 雨"),
    ("I thought we could wait until everyone else gets here.", "等 所有人|大家|其他人|每个人|每个"),
    ("If we find some food we can share it with the others.", "食 分享|分给|分"),
    ("I need you to stay here and look after my little brother.", "这里|这儿 弟"),
    ("We have to make sure that nobody gets left behind.", "没有人|没人|任何人|每个人|都 不|落|掉|留下"),
    ("Do you know where we can find another working radio?", "哪|哪里|何处 收音机|无线电|电台"),
    ("I didn't have enough time to tell you what happened.", "没|不 时间 告诉"),
    ("The lights are on but there is nobody inside the house.", "灯 没人|没有人|空无一人"),
    ("You need to get back to the car as fast as you can.", "快|尽|迅速 车"),
    ("We can cross the river when the water goes down.", "河 水")
]
SIZE=(1600,900)
STEP=.16
LENGTH=2.24


def frames(n,text):
    # Two adjacent subtitle rows have the same left origin. The visible letters grow.
    font=ImageFont.truetype("arialbd.ttf",33)
    parts=text.split()
    split=len(parts)//2
    tail=" ".join(parts[split:])
    boundary=text.index(tail)
    result=[]
    for k in range(14):
        if n%2:
            s=text[:min(len(text),5+int((len(text)-5)*k/9))]
        else:
            s=" ".join(parts[:min(len(parts),2+int((len(parts)-2)*k/9))])
        image=Image.new("L",SIZE,25+k)
        draw=ImageDraw.Draw(image)
        for row,line in enumerate([s[:boundary].strip(),s[boundary:].strip()]):
            if line:
                draw.text((350,705+42*row),line,font=font,fill=175 if n%3 else 240,
                          stroke_width=2,stroke_fill=0)
        result.append(image)
    return result


def run():
    p=Pipeline()
    p.global_mode=True
    start=clock()
    try:
        while not p.ready:
            p.pump()
            if clock()-start>15:
                raise TimeoutError()
            sleep(.01)
        samples=[frames(i,t) for i,(t,_) in enumerate(CASES)]
        rows=[]
        for t,_ in CASES:
            rows.append(dict(source=t,read_ms=None,full_ms=None,meaning=False,early_phrases=[],
                             complete=[],extra_layers=0,gaps=0,observations=[]))
        cpu=process_time()
        start=clock()
        last=-1
        prev=None
        while (t:=clock()-start)<LENGTH*len(rows):
            n=int(t/LENGTH)
            k=min(13,int((t-n*LENGTH)/STEP))
            frame=n*14+k
            if frame>last and p.ocr_started is None:
                p.frame(samples[n][k],clock())
                last=frame
            p.pump()
            dt=round((clock()-start-n*LENGTH)*1000)
            row=rows[n]
            goal,rules=CASES[n]
            items=p.outputs()
            plans=arrange(items,p.reserved(),SIZE,26,78)
            visible=[(r.text,s) for i,r,s in items if i in plans]
            texts=[r.reading.text for r in p.live().values() if r.reading and r.missing is None]
            if not row["observations"] or texts!=row["observations"][-1][1]:
                row["observations"].append([dt,texts])
            if any(signature(s)==signature(goal) for s in texts) and row["read_ms"] is None:
                row["read_ms"]=dt
            if len(visible)>1:
                row["extra_layers"]+=1
            if prev==n and not visible:
                row["gaps"]+=1
            prev=n if visible else None
            for s,z in visible:
                if signature(s)==signature(goal):
                    if row["full_ms"] is None:
                        row["full_ms"]=dt
                    if z not in row["complete"]:
                        row["complete"].append(z)
                    row["meaning"]|=all(re.search(pattern,z) for pattern in rules.split())
                elif z not in row["early_phrases"]:
                    row["early_phrases"].append(z)
            sleep(.012)
        return dict(read=sum(r["read_ms"] is not None for r in rows),
                    full=sum(r["full_ms"] is not None for r in rows),
                    meaning=sum(r["meaning"] for r in rows),
                    gaps=sum(r["gaps"] for r in rows),
                    extra_layers=sum(r["extra_layers"] for r in rows),
                    fragments=sum(len(r["early_phrases"]) for r in rows),
                    requests=p.translation_count,discarded=p.discarded,frames=p.frames,
                    previews=getattr(p,"previews",0),
                    seconds=round(clock()-start,2),cpu=round(process_time()-cpu,2),rows=rows)
    finally:
        p.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("name")
    args=parser.parse_args()
    values=run()
    print({k:v for k,v in values.items() if k!="rows"})
    Path("reports",args.name+".json").write_text(json.dumps(values,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
