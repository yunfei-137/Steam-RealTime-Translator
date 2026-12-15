"""Independent generated labels and held-out dialogue. No game content."""
import argparse
import json
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

TERMS={
    "spark plug":"火花塞","fire hydrant":"消防栓|消火栓","wrench":"扳手","screwdriver":"螺丝刀|改锥",
    "jumper cables":"搭电线|跨接电缆","car battery":"汽车电瓶|汽车蓄电池|汽车电池","engine":"发动机|引擎",
    "flashlight":"手电","car keys":"车钥匙|汽车钥匙","fuel tank":"油箱","generator":"发电机",
    "first aid kit":"急救包|急救箱","walkie-talkie":"对讲机","backpack":"背包","padlock":"挂锁",
    "fuse box":"保险丝盒|保险盒","spare tire":"备胎","toolbox":"工具箱","bandage":"绷带","water bottle":"水瓶|水壶"
}
UNSEEN=[
    "She left the spare tire by the well.",
    "I found the bandage in the car.",
    "Did he bring the toolbox?",
    "They forgot the flashlight.",
    "The generator is broken.",
    "We cannot leave the backpack here.",
    "Your car battery is dead.",
    "There is a water bottle on the table.",
    "Kenny: Where did you put the car keys?",
    "Please give her the screwdriver."
]

# Separate from the ten examples reviewed while comparing terminology strategies.
HOLDOUT=[
    "Do you still have my flashlight?",
    "The gate is open.",
    "I can't find the car keys.",
    "We left our water bottles at the motel.",
    "She needs a new spark plug.",
    "Check the generator before we go.",
    "Have you seen a first aid kit?",
    "Lee: Is the train station far from here?",
    "There are two ladders by the barn.",
    "Don't touch the fuse box."
]


def measure():
    import re
    from engines import Recognizer,Translator
    from interface import arrange
    rec,tr=Recognizer(),Translator()
    face=ImageFont.truetype("arialbd.ttf",36)
    rows=[]
    for key,expect in TERMS.items():
        for source in (key.title(),"[E] "+key.upper()):
            img=Image.new("L",(1280,720),25)
            ImageDraw.Draw(img).text((180,480),source,font=face,fill=240)
            scene=rec((img,True))
            raw=" ".join(r.text for r in scene.blocks)
            zh=tr([raw])[0] if raw else None
            ok=raw.casefold()==source.casefold()
            correct=bool(zh and re.search(expect,zh) and ("[E]" not in source or "[E]" in zh))
            planned=bool(zh and len(scene.blocks)==1 and
                         arrange([(1,scene.blocks[0],zh)],[r.box for r in scene.blocks],img.size,26,78))
            rows.append(dict(source=source,raw=raw,zh=zh,read=ok,correct=correct,planned=planned))
    result=dict(n=len(rows),ocr=sum(r["read"] for r in rows),
                translated=sum(r["read"] and r["correct"] for r in rows),
                visible_plan=sum(r["read"] and r["correct"] and r["planned"] for r in rows))
    return dict(counts=result,rows=rows,review=list(zip(UNSEEN,tr(UNSEEN))),
                holdout=list(zip(HOLDOUT,tr(HOLDOUT))))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("--engine",type=Path)
    args=parser.parse_args()
    if args.engine:
        assert (args.engine/"engines.py").is_file()
        sys.path.insert(0,str(args.engine.resolve()))
    data=measure()
    print(data["counts"])
    Path("reports",args.name+".json").write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
