"""Synthetic moving captions. No access to game, audio or desktop."""
from time import perf_counter as clock,sleep
from PIL import Image,ImageFont,ImageDraw


def cards():
    font=ImageFont.truetype("arialbd.ttf",34)
    for fg,bg in [((157,246,102),(206,205,166)),((246,178,96),(190,205,222)),
                  ((155,180,248),(155,193,155)),((242,242,242),(27,28,29))]:
        for i in range(15):
            s=["We should","We should wait","We should wait for","We should wait for her.",
               "We should wait for her. I","We should wait for her. I think",
               "We should wait for her. I think she","We should wait for her. I think she knows.",
               "We should wait for her. I think she knows.","We should wait for her. I think she knows.",
               "Take care!","Take care!","Take care!","",""][i]
            im=Image.new("RGB",(1280,720),bg)
            draw=ImageDraw.Draw(im)
            draw.rectangle((10,20+i,36,65+i),fill=(28,34,38))
            if s:
                draw.text((105,580),s,font=font,fill=fg,stroke_width=1,stroke_fill=(40,39,34))
            if 5<=i<=12:
                draw.text((910,90),"OPTIONS",font=font,fill="white",stroke_width=2,stroke_fill="black")
            yield im,s,5<=i<=12


def vision():
    from pipeline import Pipeline
    p=Pipeline()
    p.global_mode=True
    end=clock()+15
    try:
        while not p.ready:
            p.pump()
            if clock()>end:raise TimeoutError()
            sleep(.01)
        rows=[]
        ims=list(cards())
        start=clock()
        last=-1
        while (t:=clock()-start)<len(ims)*.15:
            n=int(t/.15)
            if n!=last and p.ocr_started is None:
                if n//15!=last//15:p.reset()
                last=n
                im,s,option=ims[n]
                p.frame(im if getattr(p,"rgb",False) else im.convert("L"),clock())
            p.pump()
            if p.ocr_started is None and (not rows or rows[-1]["n"]!=last):
                live=[r.reading.text for r in p.tracks.values() if r.reading and r.missing is None]
                shown=[z for _,r,z in p.outputs() if r.box[1]>400]
                rows.append(dict(n=last,source=s,read=live,exact=(not s or s in live),
                                 option=option,found="OPTIONS" in live,shown=shown,
                                 ms=round(p.ocr_ms,1),local=getattr(p,"local_reads",0)))
            sleep(.003)
        return rows
    finally:
        p.close()
