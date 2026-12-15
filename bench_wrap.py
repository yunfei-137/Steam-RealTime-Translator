"""Two/three-row captions. Synthetic pixels only. Keep the literal punctuation in scoring."""
import argparse
from pathlib import Path
import json
import re
from time import perf_counter
from PIL import Image,ImageDraw,ImageFont
from engines import Recognizer,Translator
from interface import arrange

LINES=[
    ("What are we going to do if", "they don't come back tonight?"),
    ("I don't know where he went,", "but we have to find him", "before it gets dark."),
    ("If we keep moving, do you think", "we can reach the station", "before the sun goes down?"),
    ("Can you tell me where", "I can find the spare tire?"),
    ("We'll stay here until", "Lee gets back with the others."),
    ("I'm going back to the house", "before it gets dark."),
    ("We need to get everyone", "out of this building", "as fast as we can!"),
    ("Don't open that door,", "or we'll all be in trouble!"),
    ("What if we can't find a car?", "How are we going to get home?"),
    ("We need to know if you", "can help us fix the engine", "before we leave."),
]
SIZE=(1600,900)


def render(rows,pitch=46):
    font=ImageFont.truetype("arialbd.ttf",33)
    image=Image.new("L",SIZE,32)
    draw=ImageDraw.Draw(image)
    for i,line in enumerate(rows):
        draw.text((800,775-(len(rows)-i-1)*pitch),line,font=font,fill=225,stroke_width=2,
                  stroke_fill=0,anchor="mm")
    return image


def words(s):
    return re.findall("[a-z0-9]+",s.casefold())


def run():
    ocr,model=Recognizer(),Translator()
    results=[]
    for pitch in (40,46):
        for lines in LINES:
            source=" ".join(lines)
            image=render(lines,pitch)
            start=perf_counter()
            scene=ocr((image,True))
            cost=round((perf_counter()-start)*1000,1)
            chunks=[r.text for r in scene.blocks]
            outputs=model(chunks) if chunks else []
            visible=arrange([(i,r,z) for i,(r,z) in enumerate(zip(scene.blocks,outputs)) if z],
                         tuple(r.box for r in scene.blocks)+scene.obstacles,SIZE,26,78)
            raw=" ".join(chunks)
            one=len(chunks)==1
            read=words(raw)==words(source)
            exact=raw.replace("’","'").casefold()==source.casefold()
            results.append(dict(pitch=pitch,source=source,chunks=chunks,zh=outputs,read=read,
               exact=exact,one=one,together=one and read and 0 in visible,ocr_ms=cost))
    return {"summary":dict(n=len(results),**{k:sum(row[k] for row in results)
                           for k in ("read","exact","one","together")}),"rows":results}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("name")
    data=run()
    print(data["summary"])
    Path("reports",parser.parse_args().name+".json").write_text(
        json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
