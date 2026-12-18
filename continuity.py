"""Short-lived caption continuations. Never retain pixels or translated strings."""
import os
from quality32 import FLOW
import re
from dataclasses import dataclass
from text_rules import sentences,terminal


def enabled(feature):
    return feature in os.getenv("YINGCI_MODE","BC").upper()


OPEN=re.compile(r"\b(?:for|at|to|into|in|with|by|about|outside|inside|beside|near|toward|towards|of|from|the|a|an|on|through|behind|enough|without|under|over|some|any|because|until|before|after|your|our|my|their|his|her)$",re.I)
INDEPENDENT=re.compile(r"^(?:i|you|he|she|we|they|it|no|yes|wait|why|run|stop|go|what|where|when|who|how)\b",re.I)


def unfinished(text):
    return len(text.split())>=4 and OPEN.search(text) is not None


@dataclass
class Span:
    raw: str
    full: str
    box: tuple
    time: float
    voice: object
    count: int=1
    prefix: str=""


def nearby(a,b):
    x,y,r,u=a
    l,t,z,v=b
    h=min(u-y,v-t)
    return (h>0 and min(abs(x-l),abs((x+r-l-z)/2))<1.7*h
            and min(abs(y-t),abs(u-v))<1.55*h and min(r,z)>max(x,l))


def open_phrase(text):
    return FLOW and not terminal(text) and len(text.split())>=4 and bool(re.search(
        r"\b(?:the|a|an|my|our|their|your|because|if|unless|did not|cannot|"
        r"turn for(?: the)?|waiting for|about to|trying to|going to|out of|in front of)$",text,re.I))


def splice(prev,s):
    # A rolling fragment may grow for several frames after the page changed.
    if FLOW and prev.prefix and s!=prev.raw and INDEPENDENT.search(s) and not INDEPENDENT.search(prev.raw):
        return ""
    if prev.prefix and (s.startswith(prev.raw) or
            (not terminal(prev.raw) and len(s)>len(prev.raw) and
             prev.raw.startswith(s[:min(4,len(prev.raw))]))):
        return prev.prefix
    parts=sentences(prev.full)
    if not parts:
        return ''
    head=parts[-1]
    object_tail=(re.search(r"\b(help|find|see|meet|save|follow|bring|take|carry|open|reach|cross|check|protect|visit|hold|close|repair)\Z",head,re.I)
                 and re.match(r"^(the|a|an|my|his|her|our|their)\b",s))
    if (prev.count<2 or not (unfinished(head) or object_tail) or not re.match("[a-z]",s)
            or INDEPENDENT.search(s) or (s.endswith("?") and not (FLOW and re.match(
                r"^(?:can|could|did|do|does|have|has|is|are|would|will|should|where|why|what|how)\b",head,re.I)))
            or len(s)>len(head)*1.25):
        return ""
    words=head.split()
    tail=s.split()
    for k in range(min(len(words)-1,len(tail),8),1,-1):
        if words[-k:]==tail[:k]:
            return " ".join(words[:-k])+" "
    if (FLOW and len(tail)>=1 and words[-1].casefold()==tail[0].casefold()
            and OPEN.fullmatch(tail[0]) and not terminal(head)):
        return " ".join(words[:-1])+" "
    # With no shared words insist on a real page change, alignment and
    # a short lower-case continuation, never a complete new speaker line.
    if FLOW and re.match(r"^(?:please|thanks|sorry|okay|look|listen|hey|well|don't|let)\b",s,re.I):
        return ""
    if len(tail)>5 or head.startswith(s) or re.search(r"[:;\[\]]",s):
        return ""
    return head+" "


class Continuity:
    def __init__(self):
        self.spans=[]
        self.joins=0
        self.joined=False

    def advance(self,blocks,now,voices=(),cut=False):
        self.joined=False
        active=[p for p in self.spans if not cut and 0<=now-p.time<=.46]
        current=[]
        result=[]
        for i,b in enumerate(blocks):
            voice=voices[i] if i<len(voices) else None
            candidates=[p for p in active if nearby(p.box,b.box) and
                        (voice is None or p.voice is None or voice==p.voice)]
            s=b.text
            prefix=""
            count=1
            if len(candidates)==1:
                p=candidates[0]
                if sum(nearby(p.box,c.box) for c in blocks)==1:
                    prefix=splice(p,s)
                    if prefix or s.startswith(p.raw):
                        count=p.count+1
                    if prefix:
                        self.joined=True
                        self.joins+=int(prefix!=p.prefix)
            current.append(Span(s,prefix+s,b.box,now,voice,count,prefix))
            result.append(type(b)(prefix+s,b.box) if prefix else b)
        # A missed row never renews the evidence; frames in other areas are independent.
        self.spans=current+[p for p in active if not any(nearby(p.box,b.box) for b in blocks)]
        return result
