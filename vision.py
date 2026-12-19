"""Bounded second view for coloured text, with periodic full-window discovery."""
from dataclasses import dataclass,replace
import re
from PIL import ImageChops
from regions import Scene
from quality32 import RISK, clarify
from text_rules import reconcile_quotes


@dataclass
class WindowFrame:
    gray: object
    rgb: object
    hints: tuple
    previous: object
    partial: bool
    cut: bool
    walking: bool=False


def band(scene,size):
    if scene is None:
        return None
    w,h=size
    candidates=[b for b in scene.blocks if b.box[1]>.45*h and
                len(b.text)>=5 and (" " in b.text or b.text.endswith(("!","?",".")))]
    if not candidates or len(candidates)>3:
        return None
    _,t,_,b=max(candidates,key=lambda v:len(v.text)).box
    height=max(18,min(54,b-t))
    return (0,max(0,t-height*2),w,min(h,b+height*2))


def ink_view(image):
    """Isolate bright saturated ink. No fixed subtitle colour."""
    from PIL import Image
    sample=image.resize((max(1,image.width//3),max(1,image.height//3)),Image.Resampling.NEAREST)
    # Quantise the thumbnail rather than importing a numeric runtime on first OCR.
    colors=sample.point([i//24*24 for i in range(256)]*3).getcolors(2048) or []
    count=sample.width*sample.height
    for n,color in sorted(colors,reverse=True):
        if n<.002*count:
            break
        spread=max(color)-min(color)
        if n>.29*count or spread<70 or max(color)<144:
            continue
        order=sorted(range(3),key=lambda i:color[i])
        # Contrast between channels suppresses white text, dark outlines and shadows.
        channels=image.split()
        # Keep soft glyph edges. A binary threshold erased thin strokes on
        # photographed screens. Use the runner-up where the hue is distinct.
        low,mid,top=order
        other=ImageChops.lighter(channels[mid],channels[low]) if color[top]-color[mid]>=36 else channels[low]
        contrast=ImageChops.subtract(channels[top],other)
        if contrast.getextrema()[1]<36:
            continue
        return contrast,(top,low)
    return None,None


def matches_band(block,area):
    return area[1] <= (block.box[1]+block.box[3])/2 < area[3]


def quality(s):
    return (sum(len(word) for word in re.findall(r"[A-Za-z]{2,}",s))
            - 3*len(re.findall(r"\b[b-hj-z]\b",s)) + int(s.endswith(("!","?",".")))
            - 2*len(re.findall(r"[^\x00-\x7f]|[a-z]\d|\d[a-z]",s)))


async def recognize(engine,job):
    scene=await standard(engine,job)
    if job.walking:
        from game_ink import refine
        return await refine(engine,job,scene)
    return scene


async def standard(engine,job):
    from engines import Reading
    from difflib import SequenceMatcher
    gray=job.gray
    roi=band(job.previous,gray.size) if job.partial else None
    if roi:
        # Only reuse other areas until the next scheduled full scan.
        keep=[b for b in job.previous.blocks if not matches_band(b,roi)]
        others=[b for b in job.previous.obstacles if not roi[1]<=(b[1]+b[3])/2<roi[3]]
        crop=gray.crop(roi)
        ink,hue=ink_view(job.rgb.crop(roi))
        sub=await engine.read((ink if ink else crop,True))
        if sub.blocks and (ink is None or all(quality(b.text)>0 for b in sub.blocks)):
            def shift(box):
                l,t,r,b=box
                return (l,t+roi[1],r,b+roi[1])
            inside=[Reading(b.text,shift(b.box)) for b in sub.blocks]
            if any(b.box[1]<=2 or b.box[3]>=crop.height-2 for b in sub.blocks):
                inside=[]
            if inside and not ink:
                return Scene(tuple(keep+inside),tuple(others+[shift(b) for b in sub.obstacles]),
                             sub.quote_checks,local=True)
            if (len(inside)==1 and ink and len([b for b in job.previous.blocks if matches_band(b,roi)])==1
                    and any(job.previous.voices)) :
                return Scene(tuple(keep+inside),tuple(others+[shift(b) for b in sub.obstacles]),
                             sub.quote_checks,(None,)*len(keep)+(hue,)*len(inside),local=True)
    full=await engine.read((gray,True,job.hints))
    result=replace(full,cut=job.cut)
    roi=band(full,gray.size) or (None if job.cut else band(job.previous,gray.size))
    if not roi:
        return result
    ink,hue=ink_view(job.rgb.crop(roi))
    if ink is None:
        return result
    sub=await engine.read((ink,True))
    rows=list(full.blocks)
    voices=[None]*len(rows)
    fixes=0
    for item in sub.blocks:
        l,t,r,b=item.box
        box=(l,t+roi[1],r,b+roi[1])
        candidates=[i for i,old in enumerate(rows) if abs(old.box[1]-box[1])<max(12,(b-t)*.6)
                    and min(old.box[2],r)-max(old.box[0],l)>.4*min(r-l,old.box[2]-old.box[0])]
        if len(candidates)==1:
            i=candidates[0]
            old=rows[i].text
            if not re.search(r"[A-Za-z]{2}",item.text):
                continue
            if SequenceMatcher(None,old.casefold(),item.text.casefold()).ratio()<.55:
                continue
            voices[i]=hue
            # For ambiguous glyphs, require spatial agreement, a second reading
            # and (for digits) independent evidence from the previous frame.
            if RISK and not job.cut:
                fixed=reconcile_quotes(old,item.text)
                candidate=re.sub(r"^(?:1|l)(?= (?:am|was|have|will|could|would|think|know)\b)","I",old)
                if candidate!=old and candidate==item.text and job.previous and any(
                        p.text==candidate and abs(p.box[1]-box[1])<max(10,b-t)
                        and min(p.box[2],r)>max(p.box[0],l) for p in job.previous.blocks):
                    fixed=candidate
                if fixed!=old or (old!=clarify(old) and clarify(old).lower()==item.text.lower()):
                    rows[i]=Reading(item.text,box)
                    fixes+=1
                    continue
            if (quality(item.text)>=quality(old) and len(item.text)>=.78*len(old)
                    and not re.search(r"\d",old) or
                    quality(item.text)>quality(old) and not re.search(r"[1-9]",old)
                    and re.search(r"(?:[a-z]0[a-z ]|[a-z] 0\b)",old)):
                rows[i]=Reading(item.text,box)
                fixes+=int(item.text!=old)
        elif not candidates and job.previous and not job.cut and quality(item.text)>=2:
            if any(matches_band(prev,roi) and abs(prev.box[1]-box[1])<b-t
                   for prev in job.previous.blocks):
                rows.append(Reading(item.text,box))
                voices.append(hue)
                fixes+=1
    return replace(result,blocks=tuple(rows),voices=tuple(voices),recovered=full.recovered+fixes)
