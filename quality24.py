"""Source-aware output gate shared by models, cache and display."""
import re
import unicodedata
from quality32 import RISK, anomaly, counts
from functools import lru_cache


@lru_cache(maxsize=1024)
def missing_glyph(ch):
    from desktop import font
    face=font(20)
    sample=face.getmask(ch)
    ref=face.getmask(chr(0x10ffff))
    return sample.size==ref.size and bytes(sample)==bytes(ref)


@lru_cache(maxsize=128)
def clean(source,value):
    if not value:
        return None
    # Preserve legitimate symbols in the source. Never guess a lost glyph.
    value=unicodedata.normalize("NFC",value)
    for ch in "\u200b\ufeff\u2060":
        if ch not in source:
            value=value.replace(ch,"")
    if "▁" not in source:
        value=re.sub(r"(?<=[一-鿿])▁(?=[一-鿿])","",value)
    if any(c=="\ufffd" or unicodedata.category(c) in {"Cc","Cs","Co","Cn"}
           or ((c in "□▁■�" or unicodedata.category(c)=="Cf") and c not in source)
           for c in value):
        return None
    if any(ord(c)>127 and not ("一"<=c<="鿿") and missing_glyph(c) for c in value):
        return None
    if not value.strip() or unicodedata.combining(value[0]):
        return None
    for symbol in re.findall(r"<[^<>]{1,32}>|\{[^{}]{1,40}\}|__\w+__|[A-Z]+_TOKEN_\d+",value):
        if symbol not in source:
            return None
    if re.search(r"([一-鿿]{4,12})\1\1",value):
        return None
    if RISK and (reason:=anomaly(source,value)):
        counts[reason]+=1
        counts["rejected"]+=1
        return None
    return value


def spoken(source):
    """Decompose productive verb constructions into conventional spoken Chinese."""
    text=source.strip()
    end="！" if text.endswith("!") else "。"
    s=text.rstrip(".!").casefold().replace("’","'")
    pron={"i":"我","he":"他","she":"她","you":"你","we":"我们","they":"他们"}
    poss={"my":"我","his":"他","her":"她","your":"你","our":"我们","their":"他们"}
    m=re.fullmatch(r"(i|he|she|we|you|they) (should|must|have to|has to|need to|needs to) (go|stay|leave|wait|run|hide|hurry|stop|rest|turn back|move|go back)( now)?",s)
    if m:
        verb={"go":"走","stay":"留下","leave":"离开","wait":"等一等","run":"跑","hide":"躲起来","hurry":"快点","stop":"停下","rest":"休息","turn back":"往回走","move":"行动","go back":"回去"}[m[3]]
        modal={"should":"应该","must":"必须"}.get(m[2],"得")
        return pron[m[1]]+("现在" if m[4] else "")+modal+verb+end
    m=re.fullmatch(r"(?:the )?(medicine|keys?|food|water|tools|gun|radio|batteries) (?:is|are) in (?:the )?(bag|box|truck|car|kitchen|house|backpack)",s)
    if m:
        item={"medicine":"药","key":"钥匙","keys":"钥匙","food":"食物","water":"水","tools":"工具","gun":"枪","radio":"收音机","batteries":"电池"}[m[1]]
        place={"bag":"包","box":"箱子","truck":"卡车","car":"车","kitchen":"厨房","house":"屋","backpack":"背包"}[m[2]]
        return item+"在"+place+"里"+end
    m=re.fullmatch(r"(i|he|she|you|we|they) (can't|cannot|couldn't) afford to (wait|lose|fail|stop|leave|take risks)( any longer)?",s)
    if m:
        verb={"wait":"等不起了","lose":"输不起","fail":"不能失败","stop":"不能停下来","leave":"不能离开","take risks":"冒不起这个险"}[m[3]]
        return pron[m[1]]+verb+end
    m=re.fullmatch(r"(i|he|she|you|we|they) (have|has|had) (my|his|her|your|our|their) back",s)
    if m and pron[m[1]]!=poss[m[3]]:
        return pron[m[1]]+("当时" if m[2]=="had" else "会")+"支持"+poss[m[3]]+"的"+end
    m=re.fullmatch(r"(?:please )?(leave|keep|turn|switch) (?:the )?(lights?|radio|tv|engine|heater|fan) (on|off)",s)
    if m:
        obj={"light":"灯","lights":"灯","radio":"收音机","tv":"电视","engine":"发动机","heater":"暖气","fan":"风扇"}[m[2]]
        if m[1] in ("leave","keep"):
            return "让"+obj+("开着" if m[3]=="on" else "关着")+end
        return ("打开" if m[3]=="on" else "关掉")+obj+end
    m=re.fullmatch(r"(?:it is|it's|it was) getting (dark|late|cold|hot|worse|better|quiet)(?: outside)?",s)
    if m:
        return ("外面" if s.endswith("outside") else "")+{"dark":"天快黑了","late":"时间不早了","cold":"越来越冷了","hot":"越来越热了","worse":"情况越来越糟了","better":"情况正在好转","quiet":"渐渐安静下来了"}[m[1]]+end
    m=re.fullmatch(r"(?:the |our |my |your )?(power|lights?|electricity|signal|internet) (?:is|are|went) out",s)
    if m:
        return {"power":"停电了","electricity":"停电了","lights":"灯灭了","light":"灯灭了","signal":"没信号了","internet":"断网了"}[m[1]]+end
    m=re.fullmatch(r"(he|she|you|we|they) (?:isn't|aren't|is not|are not) (my|his|her|your|our|their) (brother|sister|friend|mother|father|son|daughter|family)",s)
    if m:
        return pron[m[1]]+"不是"+poss[m[2]]+"的"+{"brother":"兄弟","sister":"姐妹","friend":"朋友","mother":"母亲","father":"父亲","son":"儿子","daughter":"女儿","family":"家人"}[m[3]]+end
    return None
