"""Offline scene grammar. No stored script, external name list or network calls."""
import os
import re

LABELS={
    "loading":"加载中","exit game":"退出游戏","oh no.":"糟了。","oh no!":"糟了！",
    "click to continue":"点击继续","press to continue":"按键继续",
    "look at alley":"查看小巷","alley":"小巷",
    "delete":"删除","save":"保存","load":"读取","overwrite":"覆盖","rename":"重命名",
    "new slot":"新存档位","empty slot":"空存档位","restart":"重新开始","select":"选择",
    "save slot":"存档位","soda fountain":"汽水饮料台","soft drinks":"软饮料",
    "drinking fountain":"饮水台","coffee machine":"咖啡机","vending machine":"自动售货机",
    "talk to":"交谈","speak to":"交谈","talk with":"交谈","speak with":"交谈",
}
NUMBERED={"episode":("第","集"),"season":("第","季"),"chapter":("第","章"),
          "slot":("存档位 ",""),"game":("存档 ",""),"save":("存档 ","")}
ACTIONS={"talk to":"与{}交谈","talk with":"与{}交谈","speak to":"与{}交谈",
         "speak with":"与{}交谈","ask":"询问{}","help":"帮助{}","find":"寻找{}",
         "follow":"跟着{}","wait for":"等{}","look at":"看向{}"}
NAME=re.compile(r"[A-Z][a-zA-Z'-]{1,20}")
EXCLUDE={"Alley","The","A","My","Your","This","You","Her","Them","He","She","Me","We","Us","Him",
         "Game","New","Inside","Outside","Left","Right","Up","Down","Away","Back","To",
         "Door","Window","House","Car","Gate","Truck","Water","Food","Radio","Exit","Map","Key"}
LIST=re.compile(r",\s*(?:and\s+)?|\s+(?:and|&)\s+")
ACTION=re.compile(r"("+"|".join(ACTIONS)+r") (.+)",re.I)


def people(s,allow_single=False):
    names=LIST.split(s)
    if len(names)<2 and not allow_single:
        return ()
    if len(names)>6 or any(not NAME.fullmatch(n) or n in EXCLUDE or n.isupper() for n in names):
        return ()
    return tuple(names)


def name_label(text):
    if os.getenv("YINGCI_NAMES")=="0":
        return None
    action=ACTION.fullmatch(text)
    names=people(action[2] if action else text,bool(action))
    if not names:
        return None
    subject="、".join(names[:-1])+"和"+names[-1] if len(names)>1 else names[0]
    return ACTIONS[action[1].casefold()].format(subject) if action else subject


def contextual_label(text,menu=False):
    key=text.casefold()
    if key in LABELS:
        return LABELS[key]
    m=re.fullmatch(r"([a-z]+)\s*#?\s*(\d{1,4})",key)
    if m and m[1] in NUMBERED:
        a,b=NUMBERED[m[1]]
        return a+m[2]+b
    if not menu:
        if key=="duck!":
            return "快躲开！"
        if text[:1].isupper():
            return name_label(text)


def pair_interactions(blocks):
    """Only combine a short verb with one unambiguous adjacent name list."""
    if os.getenv("YINGCI_NAMES")=="0":
        return blocks
    result=list(blocks)
    for row in blocks:
        if row.text.casefold() not in ACTIONS or row not in result:
            continue
        l,t,r,b=row.box
        h=b-t
        options=[s for s in result if s!=row and 0<=s.box[1]-b<h and
                 abs(s.box[0]-l)<h and (people(s.text,True) or row.text.casefold()+" "+s.text.casefold() in LABELS)]
        if len(options)==1:
            obj=options[0]
            x,y,z,v=obj.box
            result[result.index(row)]=type(row)(row.text+" "+obj.text,(min(x,l),t,max(r,z),v))
            result.remove(obj)
    return result


class SceneNames:
    """Remember only repeated interaction targets. Apply to explicit mentions."""
    def __init__(self):
        self.active={}
        self.last=set()

    def observe(self,blocks,now,cut=False):
        if cut or os.getenv("YINGCI_NAMES")=="0":
            self.active.clear()
            self.last.clear()
            return
        current=set()
        for block in blocks:
            action=ACTION.fullmatch(block.text)
            if action:
                current.update(people(action[2],True))
            elif "," in block.text:
                current.update(people(block.text))
        for name in current & self.last:
            self.active[name]=now
        self.last=current
        self.active={k:t for k,t in self.active.items() if now-t<12}

    def protect(self,text):
        if not self.active or "{" in text or " " not in text:
            return text
        # A recently seen proper noun as subject, address or direct object.
        for name in self.active:
            if name not in text:
                continue
            rule=(r"^(?P<subject>"+name+r")(?=,| (?:is|was|can|will|has|needs|says|wants)\b)"
                  r"|(?<=\s)"+name+r"(?=[,.!?]?$)")
            text=re.sub(rule,lambda m:"{"+m[0]+"}",text)
        return text


# Normalise idioms before inference, never append hidden next words.
CHANGE=re.compile(r"\b(take|takes|took|taken|taking) a turn for the (better|worse)\b",re.I)
def naturalize(source):
    def change(m):
        positive=m[2].lower()=="better"
        return {"takes":"improves" if positive else "gets worse",
                "took":"improved" if positive else "got worse",
                "take":"improve" if positive else "get worse",
                "taken":"improved" if positive else "got worse",
                "taking":"improving" if positive else "getting worse"}[m[1].lower()]
    s=CHANGE.sub(change,source)
    # Paraphrase productive structures before inference; preserve unknown nouns.
    s=re.sub(r"\bget out of (here|there) if\b","escape if",s,flags=re.I)
    s=re.sub(r"\brunning low on\b","almost out of",s,flags=re.I)
    s=re.sub(r"\bdo not want to leave without (?=(?:my|his|her|our|your|their) (?:brother|sister|family|friends?|parents?|children)\b)",
             "do not want to abandon ",s,flags=re.I)
    s=re.sub(r"^The (road|path|entrance|exit|street|bridge|door) is blocked by ((?:a|an|the) [a-z ]+)([.!]?)$",
             lambda m:m[2].capitalize()+" is blocking the "+m[1]+m[3],s,flags=re.I)
    s=re.sub(r"\b(?:can only carry|can only bring) enough (food|water|fuel|medicine) for (two|three|four|five|six|seven|eight|nine|ten) (more )?(days|weeks|hours)\b",
             lambda m:"can only carry "+m[2]+" "+m[4]+"' worth of "+m[1],s,flags=re.I)
    s=re.sub(r"^It(?:'s| is) (late|early|dark|cold|hot)([.!]?)$",r"It is already \1\2",s,flags=re.I)
    s=re.sub(r"\buntil the sun (comes up|goes down)\b",lambda m:"until "+("sunrise" if m[1].lower()=="comes up" else "sunset"),s,flags=re.I)
    s=re.sub(r"\bcannot (leave|go) without (me|him|her|them|us|you)\b",
             r"must not \1 without \2",s,flags=re.I)
    # In polite requests, 'I think ... gonna' softens intent.
    s=re.sub(r"^If you do not mind, I think (.{1,40}?) (?:am|are) gonna "
             r"(rest|wait|stay|sit|sleep) for a bit([.!]?)$",
             r"If you do not mind, \1 would like to \2 a little\3",s,flags=re.I)
    s=re.sub(r"\b(am|is|are) gonna\b",r"\1 going to",s,flags=re.I)
    s=re.sub(r"\b(rest|wait|stay|sleep|sit|stop) for a bit\b",r"\1 for a while",s,flags=re.I)
    s=re.sub(r"\b(ran|run|runs) out of (the|a) (?=building|room|house|barn|store|shop|hospital|school)",
             lambda m:{"ran":"rushed","run":"rush","runs":"rushes"}[m[1].lower()]+" out of "+m[2]+" ",s,flags=re.I)
    s=re.sub(r"\bbroken (?=radio|computer|phone|car|watch|engine|machine|television|camera|motor)",
             "malfunctioning ",s,flags=re.I)
    return s


def condition(text):
    """Reorder an imperative conditional using the translated predicate as input."""
    m=re.fullmatch(r"(?:please )?(let (?:me|us) know|tell (?:me|us)|call (?:me|us)|warn (?:me|us)) (if|when) (.+?)[.!]?",text,re.I)
    if not m or len(m[3].split())<2 or re.search(r"[?;,:]|\band (?:I|we|you)\b",m[3]):
        return None
    target="我们" if m[1].lower().endswith("us") else "我"
    verb={"call":"打电话给","warn":"提醒"}.get(m[1].split()[0].lower(),"告诉")
    return m[3],("如果" if m[2].lower()=="if" else "等"),verb+target
