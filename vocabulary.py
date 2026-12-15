"""Bounded, context-aware item and short utterance grammar for local EN → ZH."""
import json
from pathlib import Path
import re

ITEMS=json.loads(Path(__file__).with_name("items.json").read_text("utf-8"))
ACTIONS={
    "use":"使用","take":"拿起","pick up":"捡起","grab":"拿起","get":"拿到",
    "collect":"收集","drop":"放下","put down":"放下","put away":"收起",
    "open":"打开","close":"关上","unlock":"解锁","check":"检查",
    "look at":"查看","examine":"查看","inspect":"检查","search":"搜查",
    "turn on":"打开","turn off":"关闭","replace":"更换","repair":"修理",
    "fix":"修理","find":"找到","bring":"带上","carry":"带上","push":"推",
    "pull":"拉","climb":"爬上","remove":"取下","install":"装上","start":"启动"
}
CALLS={"wait":"等等","run":"快跑","stop":"停下","help":"救命","go":"快走",
       "no":"不","yes":"好","ok":"好","okay":"好","hurry":"快点","sorry":"抱歉",
       "thanks":"谢谢","careful":"小心","hey":"嘿","quiet":"安静","please":"求你了"}
MARKS={"":"","!":"！","?":"？",".":"。"}
KEY=r"(?:\[[A-Za-z0-9+ ]{1,16}\]|\([A-Z0-9+]{1,8}\))"
LABEL=re.compile(rf"(?:(?P<before>{KEY})\s*)?(?P<body>.+?)(?:\s*(?P<after>{KEY}))?(?P<mark>[.?!]?)")
COMMAND=re.compile(r"(?:(don't|do not|never) )?("+"|".join(sorted(ACTIONS,key=len,reverse=True))+r") (.+)")
SUBJECTS={"we":"我们","i":"我","you":"你","he":"他","she":"她","they":"他们"}
NEED=re.compile(r"(we|i|you|he|she|they) (need|needs|don't need|doesn't need|do not need|does not need) (.+)")


def forms():
    for word,zh in ITEMS.items():
        yield word,zh
        if word.endswith("s") or word in {"medicine","gasoline","canned food","bottle of water"}:
            continue
        if word.endswith("battery"):
            yield word[:-1]+"ies",zh
        elif word.endswith(("x","ch","sh")):
            yield word+"es",zh
        else:
            yield word+"s",zh


WORDS=dict(forms())
# Unambiguous multi-word nouns take precedence. A bare battery can also mean a group.
PHRASE=re.compile(r"(?<![\w-])(?:"+"|".join(word.replace(" ",r"[\s-]+")
    for word in sorted(WORDS,key=len,reverse=True) if word not in {"battery","batteries","radio"})
    +r")(?![\w-])",re.I)


def normalize(text):
    return re.sub(r"[-\s]+"," ",text.casefold().replace("’","'")).strip()


def fix_key(text):
    # Only repair a broken closing bracket in a known item prompt, never guess a key.
    m=re.fullmatch(r"\[([A-Z])[lI|]\s+(.+)",text)
    if m and normalize(m[2]) in WORDS:
        return "["+m[1]+"] "+m[2]
    return text


def noun(body):
    m=re.fullmatch(r"(?:(?:the|a|an|some)|(\d+)) (.+)",body)
    word=WORDS.get(m[2] if m else body)
    if word and m and m[1]:
        return m[1]+" "+word
    return word


def item(text,*,immediate=False):
    """Only complete constructions. Unmatched modifiers go to the sentence model."""
    match=LABEL.fullmatch(text)
    if not match:
        return None
    before,raw,after,mark=match.groups()
    body=normalize(raw)
    value=noun(body)
    if not value and body in CALLS and (mark in (".","!") or (not mark and not immediate)):
        value=CALLS[body]
    if not value and (verb:=COMMAND.fullmatch(body)):
        obj=noun(verb[3])
        if obj:
            value=("别" if verb[1] else "")+ACTIONS[verb[2]]+obj
        elif verb[2]=="use" and verb[3].count(" on ")==1:
            tool,destination=verb[3].split(" on ")
            target=noun(destination) or TARGETS.get(re.sub(r"^(the|an?) ","",destination))
            if noun(tool) and target:
                value=("别" if verb[1] else "")+"对"+target+"使用"+noun(tool)
    if not value and mark!="?" and (need:=NEED.fullmatch(body)):
        obj=noun(need[3])
        if obj:
            value=SUBJECTS[need[1]]+("不" if " " in need[2] else "")+"需要"+obj
    if not value:
        return None
    return (before+" " if before else "")+value+(" "+after if after else "")+MARKS[mark]


def spans(text):
    """Return longest whole-word matches outside controls. No fuzzy matching."""
    protected=[m.span() for m in re.finditer(r"\[[^\]]+\]|\{[^}]+\}|<[^>]+>",text)]
    for match in PHRASE.finditer(text):
        if not any(l<=match.start()<r for l,r in protected):
            yield match.start(),match.end(),WORDS[normalize(match[0])]


# Narrow corrections, only when the source actually contains that item.
# An unknown rendering keeps the model sentence, never a numeric stand-in.
ALIASES={
    "火花塞":("火花插头","火星塞","火花插座","闪光插座"),
    "备胎":("备用轮胎",),
    "汽车电瓶":("汽车电池","汽车蓄电池"),
    "消防栓":("消火栓",),
    "对讲机":("步话机",),
    "搭电线":("跨接电缆",),
    "手电筒":("闪光灯",),
}
TARGETS={"window":"窗户","door":"门","lock":"锁","fence":"围栏","car":"汽车"}


DEVICES={
    "radio":("台","收音机|无线电"),"generator":("台","发电机"),"engine":("台","发动机"),
    "phone":("部","手机|电话"),"flashlight":("支","手电筒"),"car":("辆","汽车|车"),
}
WORKING_DEVICE=re.compile(r"\bworking ("+"|".join(DEVICES)+r")s?\b",re.I)


def with_terms(source,result):
    # A functioning device, not a job. Only correct a literal mistranslation
    # when both the noun and its English modifier can be verified.
    for match in WORKING_DEVICE.finditer(source):
        unit,device=DEVICES[match[1].lower()]
        result=re.sub(r"(一个)?工作("+device+r")",lambda m:
                      ("一"+unit if m[1] else "")+"能用的"+m[2],result,count=1)
    for start,end,zh in spans(source):
        if zh in result:
            continue
        for old in ALIASES.get(zh,()):
            result=result.replace(old,zh)
        result=re.sub(r"(?<![a-z])"+re.escape(source[start:end])+r"(?![a-z])",zh,result,flags=re.I)
    return result
