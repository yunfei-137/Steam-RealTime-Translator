"""Group OCR words without flattening columns, menus and timers."""
from __future__ import annotations
from dataclasses import dataclass
import re
from vocabulary import fix_key,RETAIL


@dataclass(frozen=True)
class Scene:
    blocks: tuple
    obstacles: tuple = ()
    quote_checks: int = 0
    voices: tuple = ()
    cut: bool = False
    local: bool = False
    recovered: int = 0


def union(a,b):
    return min(a[0],b[0]),min(a[1],b[1]),max(a[2],b[2]),max(a[3],b[3])


def normalize_punctuation(text):
    """Join only observed marks, with no guesses about missing letters."""
    text=re.sub(r"\s+([?.!,;:%\]}])",r"\1",text)
    text=re.sub(r"([\[{])\s+",r"\1",text)
    text=re.sub(r"(?<=[a-zA-Z])\s*['’]\s*(?=(?:m|d|ll|ve|re|s|t)\b)","'",text,flags=re.I)
    return re.sub(r'"\s*([^"\n]+?)\s*"',r'"\1"',text)


def split_lines(lines,scale,repairs=None):
    from engines import Reading
    blocks,obstacles=[],[]
    def emit(run,box):
        if not run:
            return
        s=normalize_punctuation(" ".join(run).strip())
        s=re.sub(r"(?i:\b(running|runs|run|ran)) Iow(?= on\b)",r"\1 low",s)
        # Do not submit a ticking clock with each new frame of a choice.
        s=re.sub(r"\s+\d{1,2}:\d{2}$","",s)
        if (len(re.findall('[A-Za-z]',s))<2 or
                re.fullmatch(r"[\[\(]?\w{1,2}[\]\)]?",s) and s.lower() not in {"go","no","on","ok","up","do","ui","aa","rv","tv"}):
            obstacles.append(box)
        else:
            blocks.append(Reading(fix_key(s),box))

    # Retain short words until same-baseline fragments have been reassembled.
    # WinRT can return each word of a coloured subtitle as a different line.
    runs=[]
    for line in lines:
        run,box=[],None
        for word in line.words:
            w=word.bounding_rect
            b=tuple(round(v/scale) for v in (w.x,w.y,w.x+w.width,w.y+w.height))
            if re.fullmatch(r"(?:\d{1,4}[-/.]){2}\d{1,4}|\d{1,2}:\d{2}(?::\d{2})?",word.text):
                if run:
                    runs.append((box,run))
                    run,box=[],None
                obstacles.append(b)
                continue
            if box and b[0]-box[2] > max(14,1.4*max(box[3]-box[1],b[3]-b[1])):
                runs.append((box,run))
                run,box=[],None
            run.append(word.text)
            box=union(box,b) if box else b
        if run:
            runs.append((box,run))

    rows=[]
    for box,words in sorted(runs,key=lambda pair:pair[0][0]):
        l,t,r,b=box
        options=[]
        for row in rows:
            x,y,a,z=row[0]
            h=max(z-y,b-t,1)
            gap=l-a
            if (-.15*h<=gap<=2.9*h and abs(b-z)<.36*h and
                    min(z-y,b-t)>.45*h and not words[0].isdigit() and
                    not row[1][-1].isdigit()):
                options.append((gap,row))
        if not options:
            rows.append([box,words,[(box,words)],0])
        else:
            gap,row=min(options,key=lambda p:p[0])
            row[0]=union(row[0],box)
            row[1]=row[1]+words
            row[2].append((box,words))
            row[3]=max(row[3],gap)
    for box,words,parts,gap in rows:
        count=len(parts)
        # Do not join two separated menu labels solely on vertical proximity.
        if count==2 and gap>1.25*(box[3]-box[1]):
            for part,original in parts:
                emit(original,part)
            continue
        before=len(blocks)
        emit(words,box)
        if repairs is not None and count>=3 and len(blocks)>before:
            repairs.append(box)

    groups=[]
    tails=[]
    for line in sorted(blocks,key=lambda v:(v.box[1],v.box[0])):
        l,t,r,b=line.box
        h=b-t
        for i in reversed(range(len(groups))):
            prev=groups[i]
            if (prev.text.casefold() in RETAIL and line.text.casefold() in {"store","shop"}
                    and 0<=t-prev.box[3]<h and abs(l+r-prev.box[0]-prev.box[2])<2*h):
                groups[i]=Reading(prev.text+" "+line.text,union(prev.box,line.box))
                tails[i]=line.box
                break
            # Measure spacing from the immediately preceding row. A combined
            # rectangle grows with each line and would absorb unrelated text.
            a,u,c,v=tails[i]
            # Only join tight, aligned continuations. Never concatenate a list of choices.
            # Split subjects and auxiliary verbs lose negation when translated
            # independently. Only join closely aligned, lower-case continuations.
            fragment=re.fullmatch(r"(?:I|You|We|He|She|They|It|Do|Don['’]t|Can['’]t|Won['’]t)",prev.text,re.I)
            if re.fullmatch(r"(?:no|any|some|every)(?:one|body|thing)|no one",prev.text,re.I):
                fragment=re.match(r"^(?:is|was|has|had|will|can|could|would|should|does|did)\b",line.text)
            aligned=abs(l-a)<h or abs(l+r-a-c)<2*h
            # A short lowercase auxiliary often has no ascenders, so its ink
            # starts further down than the next line's normal cap height.
            auxiliary=re.match(r"^(can|could|will|would|must|have|are|should|do|did)\b",line.text)
            linker=re.search(r"\b(where|why|what|whether|because|unless|when|if|until|"
                             r"before|after|while|that|how|think|said|told|asked|and|but|so)$",prev.text,re.I)
            subject=linker and re.match(r"^(?:I(?:['’]\w+)?\s|[A-Z][a-z]+\s+[a-z])",line.text)
            spacing=1.3 if auxiliary and abs(l-a)<h else (1.1 if linker else .9)
            if (0 <= t-v < spacing*max(h,v-u) and aligned
                    and (len(prev.text)>16 or fragment) and not re.search(r"[.!?:;]$",prev.text)
                    and (re.match(r"[a-z]",line.text) or subject) and not re.match(r"^[\[\d•>-]",prev.text)):
                groups[i]=Reading(prev.text+" "+line.text,union(prev.box,line.box))
                tails[i]=line.box
                break
        else:
            groups.append(line)
            tails.append(line.box)
    return Scene(tuple(groups),tuple(obstacles))


def value_gaps(scene,size):
    """Infer missing right-column slots from repeated, aligned pairs of boxes."""
    width,height=size
    if len(scene.blocks)<5:
        return []
    # Adjacent words in the same caption are much closer than two menu columns.
    columns=[]
    for item in sorted(scene.blocks,key=lambda r:r.box[0]):
        x,y,a,b=item.box
        if not columns or x-columns[-1][0].box[0]>max(9,b-y):
            columns.append([])
        columns[-1].append(item)
    gaps=[]
    for left,right in zip(columns,columns[1:]):
        if min(len(left),len(right))<3:
            continue
        anchor=min(r.box[0] for r in right)
        matched=0
        candidates=[]
        for item in left:
            x,y,a,b=item.box
            h=max(12,b-y)
            if anchor-a<2*h:
                continue
            if any(abs((top+bottom)-(y+b))<h for l,top,r,bottom in
                   (v.box for v in right)):
                matched+=1
            elif not any(l<=anchor+h and r>=anchor-h and top<b and bottom>y
                         for l,top,r,bottom in scene.obstacles):
                candidates.append((max(0,anchor-h//2),max(0,y-h//2),
                                   min(width,anchor+10*h),min(height,b+h//2)))
        if matched>=3:
            gaps.extend(candidates)
    return gaps
