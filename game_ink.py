"""Game-specific colour pass. Never match on the contents of dialogue."""
import re
from dataclasses import replace
from PIL import Image


def broken(text):
    return bool(re.search(r"[^\x00-\x7f’“”‘’…–—]|[a-z][0-9]|[0-9][a-z]|(?<!['’])\b[b-hj-z]\b",text))


def row_group(rows,size):
    w,h=size
    band=[r for r in rows if .59*h<r.box[1]<.89*h and
          .2*w<r.box[0]<.6*w and r.box[2]<.8*w]
    for top in band:
        x,y,z,b=top.box
        if abs(x+z-w)>.09*w or b-y<.017*h:
            continue
        group=[r for r in band if y-.012*h<=r.box[1]<=y+.112*h]
        if (any(.028*h<r.box[1]-y<.062*h for r in group) and
                any(.069*h<r.box[1]-y<.112*h for r in group)):
            # A fourth spoken reply sometimes replaces the silent ellipsis.
            return group+[r for r in band if .113*h<r.box[1]-y<.16*h
                          and abs(r.box[0]+r.box[2]-w)<.055*w]
    return []


async def refine(engine,job,scene):
    import cv2
    import numpy as np
    from engines import Reading
    w,h=job.rgb.size
    left,top=round(.184*w),round(.681*h)
    crop=job.rgb.crop((left,top,w-left,round(.925*h)))
    rgb=np.asarray(crop)
    # Loading labels are often recognised as arbitrary place names.
    # Only with the bottom-right location and the observed LOAD prefix.
    if len(scene.blocks)==1:
        row=scene.blocks[0]
        if (row.box[0]>.73*w and row.box[1]>.73*h and
                re.fullmatch(r"LOAD[A-Z]{2,3}[.]*",row.text)):
            scene=replace(scene,blocks=(Reading("Loading",row.box),))
    group=row_group(scene.blocks,(w,h))
    if group:
        gold=cv2.inRange(rgb,(125,119,87),(185,180,145))
        white=cv2.inRange(rgb,(207,207,199),(255,255,255))
        mask=gold|white
    else:
        mask=cv2.inRange(rgb,(160,65,150),(255,192,255))
        # Require a horizontal run of bright pink ink, even on a full OCR miss.
        if cv2.countNonZero(mask)<.001*mask.size or cv2.countNonZero(mask)>.18*mask.size:
            return scene
    view=Image.fromarray(cv2.medianBlur(mask,3) if h>=1100 else mask)
    sub=await engine.read((view,True))
    rows=list(scene.blocks)
    voices=list(scene.voices or (None,)*len(rows))
    repairs=0
    for item in sub.blocks:
        x,y,z,b=item.box
        box=x+left,y+top,z+left,b+top
        if broken(item.text) or len(item.text.split())<2 or b-y>.075*h:
            continue
        if group:
            if abs(box[0]+box[2]-w)>.046*w or not any(abs(r.box[1]-box[1])<.017*h for r in group):
                continue
        elif abs(box[0]-.234*w)>.045*w or box[1]<.76*h:
            continue
        match=[i for i,r in enumerate(rows) if abs(r.box[1]-box[1])<(.017 if group else .026)*h and
               min(r.box[2],box[2])>max(r.box[0],box[0])]
        if match:
            old=max((rows[i].text for i in match),key=len)
            if len(item.text)<.88*len(old) or re.findall(r'\d+',old)!=re.findall(r'\d+',item.text):
                continue
            for i in reversed(match):
                rows.pop(i)
                voices.pop(i)
        elif group or not item.text.endswith(('.','!','?')):
            continue
        rows.append(Reading(item.text,box))
        voices.append(None if group else (0,1))
        repairs+=1
    order=sorted(range(len(rows)),key=lambda i:rows[i].box[1])
    return replace(scene,blocks=tuple(rows[i] for i in order),voices=tuple(voices[i] for i in order),
                   recovered=scene.recovered+repairs)
