"""Local experiments. YINGCI_V32=B, C, BC or A. Read once at process start."""
import os
import re
import unicodedata
from collections import Counter

MODE=os.getenv("YINGCI_V32","BC").upper()
RISK="B" in MODE
FLOW="C" in MODE
counts=Counter()
VALUES={name:i for i,name in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
VALUES.update(first=1,second=2,third=3,dozen=12,twenty=20,thirty=30,forty=40,fifty=50,
              sixty=60,seventy=70,eighty=80,ninety=90)


def unsupported_number(source,value):
    extra=Counter(re.findall(r"\d+",value))-Counter(re.findall(r"\d+",source))
    if not extra:
        return False
    # Convert adjacent number words only. Count, do not just whitelist digits.
    total=group=0
    for w in re.findall(r"[a-z]+|[,;.!?]",source.lower())+["."]:
        if w in VALUES:
            group+=VALUES[w]
        elif w=="hundred":
            group=max(1,group)*100
        elif w in ("thousand","million"):
            total+=max(1,group)*(1000 if w=="thousand" else 1000000)
            group=0
        elif w!="and" or group<100:
            if group or total:
                extra[str(total+group)]-=1
            group=total=0
    if re.search(r"\bzero\b",source,re.I):
        extra["0"]-=1
    return bool(+extra)


def anomaly(source,value):
    if any(c not in source and (unicodedata.category(c) in {"Sm","So"} or
           "\u3040"<=c<="\u30ff" or "\uac00"<=c<="\ud7af" or "\u0400"<=c<="\u052f")
           for c in value):
        return "script"
    if re.search(r"\d+号",value) and not re.search(r"\d|number|no\.|room|slot|#|date|day",source,re.I):
        return "identifier"
    if re.search(r"\d",value) and unsupported_number(source,value):
        return "number"
    if re.search(r"【(?:译文|注释|翻译)】|^(?:翻译结果|原文|译文)[:：]",value):
        return "annotation"
    if len(source.split())<=6 and len(re.findall("[一-鿿]",value))>=10:
        parts=re.findall("[一-鿿]+",value)
        if len(parts)==1 and len(set(parts[0]))<=len(parts[0])*.5 and len(set(source.lower().split()))==len(source.split()):
            return "loop"
    if re.search(r"[一二三四五六七八九十\d]+(?:公斤|千克|公里|毫升)",value) and not re.search(
            r"kg|kil[o]|km|pound|mile|ounce|liter|litre|gram|ml",source,re.I):
        return "unit"
    words=re.findall(r"[a-z]+",source.lower())
    if len(words)<=4 and not re.search(r"[.!?]\s+\w",source):
        if re.search(r"[。！？]\s*[一-鿿]{2}",value) or len(re.findall("[一-鿿]",value))>max(10,5*len(words)):
            return "addition"
        if any(name.lower() not in words for name in re.findall(r"[A-Z][a-z]{2,}",value)):
            return "name"
    if len(set(words))==len(words) and re.search(r"([一-鿿]{3,14})[\s，,]*\1",value):
        return "echo"
    if len(set(words))==len(words) and len(words)<=7 and re.search(r"([一-鿿]{4,8})[一-鿿]{1,3}\1",value):
        return "near_echo"
    if len(words)<=6 and not re.search("[,;:]",source):
        clauses=re.split("[，,；;]",value)
        if len(clauses)>1 and len(clauses[0])>=4 and any(
                part.startswith(clauses[0][:2]) and part.rstrip("。！？").endswith(clauses[0][-2:])
                for part in clauses[1:]):
            return "parallel_echo"
    if (re.search(r"\b(?:stay|keep) close to\b",source,re.I)
            and not re.search(r"\b(?:not|never|don't)\b",source,re.I)
            and re.search("保持距离|远离|离远",value)):
        return "direction"
    simple=re.fullmatch(r"(he|she) (did not |didn't )?(help|push|save|call|follow|hurt|leave|see|find)(?:ed|d|s)? (him|her)[.!]?",source,re.I)
    if simple:
        if simple[2] and not re.search("没|不|未|别|无",value):
            return "polarity"
        if re.match("她.*他" if simple[1].lower()=="he" else "他.*她",value):
            return "roles"


def clarify(s):
    # Require a question about well-being. Never rewrite model IDs or quantities.
    return re.sub(r"\b(everything|everyone|you|he|she|they|it|that|we|all) 0[kK](?=\?$)",
                  r"\1 OK",s,flags=re.I)


def phrase(text):
    end={"!":"！",".":"。","?":"？"}.get(text[-1:],"")
    s=text.lower().rstrip(".!?").replace("’","'")
    if end and end!="？":
        m=re.fullmatch(r"(?:(i|we|he|she|you|they) (must|should|need to|have to|needs to|has to) )?(?:stay|keep) close to (me|us|him|her|them|you)",s)
        if m:
            subject=dict(i="我",we="我们",he="他",she="她",you="你",they="他们").get(m[1],"")
            modal={"must":"必须","should":"应该",None:""}.get(m[2],"得")
            target=dict(me="我",us="我们",him="他",her="她",them="他们",you="你")[m[3]]
            return subject+modal+"跟紧"+target+end
        m=re.fullmatch(r"(the|my|our|your|his|her|their) (truck|car|engine|generator|motor|van|bus) (won't|will not|wouldn't|doesn't|didn't) start",s)
        if m:
            owner=dict(the="",my="我的",our="我们的",your="你的",his="他的",her="她的",their="他们的")[m[1]]
            noun=dict(truck="卡车",car="车",engine="发动机",generator="发电机",motor="马达",van="面包车",bus="巴士")[m[2]]
            return owner+noun+("没能启动" if m[3]=="didn't" else "启动不了")+end
        particle={"oh":"哦","ah":"啊","ugh":"呃","hey":"嘿","huh":"嗯","oops":"哎呀","fine":"好吧","wow":"哇"}
        if s in particle:
            return particle[s]+end
        m=re.fullmatch(r"(i|she|he|you|we|they) (saved|save) (my|your|his|her|their|our) (life|lives)",s)
        if m:
            return dict(i="我",she="她",he="他",you="你",we="我们",they="他们")[m[1]]+("救了" if m[2]=="saved" else "救")+dict(my="我",your="你",his="他",her="她",their="他们",our="我们")[m[3]]+"的命"+end
        m=re.fullmatch(r"(i am|she is|he is|you are|we are|they are) (?:on watch|on guard duty|on duty)",s)
        if m:
            return dict(i="我",she="她",he="他",you="你",we="我们",they="他们")[m[1].split()[0]]+"在值班"+end
        m=re.fullmatch(r"(?:oh[, ]+)?(?:my )?(god|lord|gosh|goodness|heavens)",s)
        if m:
            return "天哪"+end
        m=re.fullmatch(r"(poor|lucky|brave|silly|smart) (little )?(kid|boy|girl|baby|child|guy|dog|man|woman|thing|fellow)",s)
        if m:
            adj=dict(poor="可怜",lucky="幸运",brave="勇敢",silly="傻",smart="聪明")[m[1]]
            noun=dict(kid="孩子",boy="男孩",girl="女孩",baby="宝宝",child="孩子",dog="狗",guy="家伙",man="男人",woman="女人",thing="小家伙",fellow="家伙")[m[3]]
            return adj+"的"+("小" if m[2] and not noun.startswith("小") else "")+noun+end
        m=re.fullmatch(r"(?:(yeah|no|well|but),? )?(it|that|this|the plan|the trick) (didn't|did not|doesn't|does not|won't|will not) work",s)
        if m:
            return {None:"","yeah":"是啊，","well":"唉，","but":"可是，","no":"不，"}[m[1]]+{"the plan":"这个计划","the trick":"这招"}.get(m[2],"")+("没奏效" if m[3].startswith("did") else "行不通")+end
    m=re.fullmatch(r"(?:the |a )?(crane|truck|radio|generator|pump|lift|elevator|motor|engine|car) (?:is|was) (broken|damaged|out of order|missing)",s)
    if m:
        return dict(crane="起重机",truck="卡车",radio="收音机",generator="发电机",pump="泵",lift="升降机",elevator="电梯",motor="马达",engine="引擎",car="车")[m[1]]+{"missing":"不见了","damaged":"受损了"}.get(m[2],"坏了")+end
    m=re.fullmatch(r"(?:a |the )?(wire|rope|chain|cable) (?:is |was )?(?:dangling|hanging) from (?:the |a )?(ceiling|roof|tree|wall|bridge)",s)
    if m:
        return dict(ceiling="天花板",roof="屋顶",tree="树",wall="墙",bridge="桥")[m[2]]+"上垂着一"+dict(wire="根电线",rope="根绳子",chain="条链子",cable="根电缆")[m[1]]+end
    m=re.fullmatch(r"(boarded[- ]up|locked|broken|open|closed) (windows?|doors?|gates?)",s)
    if m and m[1]!="open":
        return {"boarded-up":"用木板封住的","boarded up":"用木板封住的","locked":"锁住的","broken":"破损的","closed":"关着的"}[m[1]]+{"window":"窗户","door":"门","gate":"大门"}[m[2].rstrip("s")]+end


def idioms(s):
    s=re.sub(r"\bwind (?=(?:has |had |is )?chang(?:ed|ing|es)\b)","wind direction ",s,flags=re.I)
    # Disambiguate common idioms by their grammatical frame, before tokenisation.
    s=re.sub(r"\b(lost|lose|loses|losing) sight of\b",
             lambda m:{"lost":"could no longer see","lose":"can no longer see",
                       "loses":"can no longer see","losing":"losing visual contact with"}[m[1].lower()],s,flags=re.I)
    s=re.sub(r"\b(fell|fall|falls) overboard\b",r"\1 off the boat",s,flags=re.I)
    s=re.sub(r"\b(fitting|changing) rooms?\b","dressing room",s,flags=re.I)
    s=re.sub(r"\b(spilled|spill|spills|spilling) the beans\b(?! (?:on|into|from|over|onto|in)\b)",
             lambda m:{"spilled":"revealed","spill":"reveal","spills":"reveals","spilling":"revealing"}[m[1].lower()]+" the secret",s,flags=re.I)
    s=re.sub(r"\b(against|within) the law\b",
             lambda m:"illegal" if m[1].lower()=="against" else "legal",s,flags=re.I)
    s=re.sub(r"\bkeep (this|that|it) between (us|yourselves)\b","please keep it secret",s,flags=re.I)
    s=re.sub(r"\b(ferry|ferries)(?= (?:leaves?|departs?|sails?|arrives?|is late)\b)","ferry boat",s,flags=re.I)
    s=re.sub(r"\b(witness|suspect) (changed|changes) (his|her|their) story\b",
             r"\1 \2 \3 testimony",s,flags=re.I)

    if not re.search(r"\b(?:radio|tv|television|episode|stage|theater|audience|host|live)\b",s,re.I):
        s=re.sub(r"\b(running|runs|ran|run) the show\b",
                 lambda m:{"running":"managing everything","runs":"manages everything",
                           "ran":"managed everything","run":"manage everything"}[m[1].lower()],s,flags=re.I)
    s=re.sub(r"\bkeeping (people|them|us|everyone) on watch\b",r"assigning \1 to guard duty",s,flags=re.I)
    return s
