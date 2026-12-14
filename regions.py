"""Group OCR words without flattening columns, menus and timers."""
from __future__ import annotations
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Scene:
    blocks: tuple
    obstacles: tuple = ()


def union(a,b):
    return min(a[0],b[0]),min(a[1],b[1]),max(a[2],b[2]),max(a[3],b[3])


def split_lines(lines,scale,repairs=None):
    from engines import Reading
    blocks,obstacles=[],[]
    def emit(run,box):
        if not run:
            return
        s=" ".join(run).strip()
        s=re.sub(r"\s+([?.!,;:%\]}])",r"\1",s)
        s=re.sub(r"([\[{])\s+",r"\1",s)
        # Do not submit a ticking clock with each new frame of a choice.
        s=re.sub(r"\s+\d{1,2}:\d{2}$","",s)
        if (len(re.findall('[A-Za-z]',s))<2 or
                re.fullmatch(r"[\[\(]?\w{1,2}[\]\)]?",s) and s.lower() not in {"go","no","on","ok","up","do"}):
            obstacles.append(box)
        else:
            blocks.append(Reading(s,box))

    # Retain short words until same-baseline fragments have been reassembled.
    # WinRT can return each word of a coloured subtitle as a different line.
    runs=[]
    for line in lines:
        run,box=[],None
        for word in line.words:
            w=word.bounding_rect
            b=tuple(round(v/scale) for v in (w.x,w.y,w.x+w.width,w.y+w.height))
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
    for line in sorted(blocks,key=lambda v:(v.box[1],v.box[0])):
        l,t,r,b=line.box
        h=b-t
        for i in reversed(range(len(groups))):
            prev=groups[i]
            a,u,c,v=prev.box
            # Only join tight, aligned continuations. Never concatenate a list of choices.
            if (0 <= t-v < .85*h and (abs(l-a)<h or abs(l+r-a-c)<2*h)
                    and len(prev.text)>16 and not re.search(r"[.!?:;]$",prev.text)
                    and re.match(r"[a-z]",line.text) and not re.match(r"^[\[\d•>-]",prev.text)):
                groups[i]=Reading(prev.text+" "+line.text,union(prev.box,line.box))
                break
        else:
            groups.append(line)
    return Scene(tuple(groups),tuple(obstacles))
