"""Local engines. No network, file logging, or persisted user inputs."""
from __future__ import annotations

import asyncio
import json
import os
import re
from functools import lru_cache
from zipfile import ZipFile
from dataclasses import dataclass

from model_file import ARCHIVE, verified
from vocabulary import fix_key, item, with_terms, RETAIL
from text_rules import PAIR, reconcile_quotes
from contextual import contextual_label, naturalize, condition
from local_mt import backend, eligible
from quality32 import RISK, clarify, counts, phrase as expression, idioms
from quality24 import clean as checked,spoken


@dataclass(frozen=True)
class Reading:
    text: str
    box: tuple[int,int,int,int]


class ChoiceReading(Reading):
    """Layout-only row with the protected width of its entire choice group."""


def combine(lines, scale):
    from regions import normalize_punctuation
    # The user selects one dialogue block, not a whole menu.
    lines = [line for line in lines if line.text.strip() and len(line.words)]
    if not lines:
        return None
    words = [word.bounding_rect for line in lines for word in line.words]
    box = (min(w.x for w in words), min(w.y for w in words),
           max(w.x+w.width for w in words), max(w.y+w.height for w in words))
    text = " ".join(" ".join(line.text.split()) for line in lines)
    text = re.sub(r"\[\s*([a-zA-Z0-9+ ]{1,16}?)\s*\]", r"[\1]", text)
    text = normalize_punctuation(text)
    return Reading(fix_key(text), tuple(round(n/scale) for n in box)) if re.search("[a-zA-Z]", text) else None


class Recognizer:
    def __init__(self):
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.globalization import Language
        self.engine = OcrEngine.try_create_from_language(Language("en-US"))
        if self.engine is None:
            raise RuntimeError("请在 Windows 语言设置中安装英语（美国）的基本键入和 OCR，再重开工具。")
        self.limit = OcrEngine.max_image_dimension
        self.repairs=[]

    def regions(self, lines, scale):
        from regions import split_lines
        self.repairs=[]
        return split_lines(lines,scale,self.repairs)

    async def menu_check(self,source,scene):
        """Re-read at most two ambiguous labels. Demand an independent pixel match."""
        from PIL import ImageOps
        from dataclasses import replace
        from difflib import SequenceMatcher
        labels=glossary()
        blocks=list(scene.blocks)
        budget=2
        for i,row in enumerate(blocks):
            if not budget:
                break
            raw=row.text.rstrip("._ ").casefold()
            if (raw in labels or len(raw)>24 or " " not in raw or
                    not re.fullmatch(r"[a-z]+ [a-z]+",raw)):
                continue
            candidates=[label for label in labels if label.startswith(raw.split()[0]+" ")
                        and abs(len(label)-len(raw))<=1 and
                        SequenceMatcher(None,raw,label).ratio()>=.73]
            if len(candidates)!=1:
                continue
            l,t,r,b=row.box
            if b<=t or r-l>800 or b-t>96:
                continue
            roi=ImageOps.expand(source.crop(row.box),8,fill=28)
            for height in (68,32):
                if not budget:
                    break
                budget-=1
                crop=roi.resize((max(1,round(height*roi.width/roi.height)),height))
                check=await self.read(crop,verify=False)
                if check and check.text.rstrip("._ ").casefold()==candidates[0]:
                    blocks[i]=Reading(check.text.rstrip("._ "),row.box)
                    break
        return replace(scene,blocks=tuple(blocks),recovered=scene.recovered+
                       sum(x!=y for x,y in zip(blocks,scene.blocks)))

    async def verify_quotes(self,image,row):
        if not row or not PAIR.search(row.text):
            return row
        x,y,r,b=row.box
        pad=max(4,(b-y)//3)
        crop=image.crop((max(0,x-pad),max(0,y-pad),min(image.width,r+pad),min(image.height,b+pad)))
        if crop.height>180 or crop.width>2100:
            return row
        try:
            again=await self.read(crop,verify=False)
        except OSError:
            return row
        corrected=reconcile_quotes(row.text,again.text if again else None)
        return Reading(corrected,row.box)

    async def stacked_label(self,image,block,others):
        # Windows OCR may skip a short isolated top row altogether.
        # Re-read the original pixels side by side and require both words.
        from PIL import Image
        x,y,r,b=block.box
        h=b-y
        mid=(x+r)//2
        if h<12 or h>64 or y<3*h or x<h or r+h>image.width:
            return block
        top=y-round(h*2.5)
        if any(t.box[0]<r and t.box[2]>x and top<t.box[3]<y for t in others):
            return block
        pad=h//2
        upper=image.crop((max(0,mid-5*h),top,min(image.width,mid+5*h),y-pad))
        low,high=upper.getextrema()
        if high-low<36:
            return block
        ink=upper.point(lambda v:255 if v>(low+high)/2 else 0).getbbox()
        if not ink or abs(ink[0]+ink[2]-upper.width)>h or ink[3]-ink[1]<.55*h:
            return block
        upper=upper.crop((0,0,min(upper.width,ink[2]+pad),upper.height))
        lower=image.crop((x-pad,y-pad,r+pad,b+pad))
        tile=Image.new("L",(upper.width+lower.width,lower.height),low)
        tile.paste(upper)
        tile.paste(lower,(upper.width,0))
        try:
            check=await self.read(tile,verify=False)
        except OSError:
            return block
        if check:
            name,_,suffix=check.text.casefold().rpartition(" ")
            if suffix==block.text.casefold() and name in RETAIL:
                start=max(0,mid-5*h)
                return Reading(check.text,(min(x,start+ink[0]),top+ink[1],max(r,start+ink[2]),b))
        return block

    async def read(self, image,verify=True):
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import Buffer
        # Small subtitles benefit from enlarging the input, not the reported coordinates.
        multi = isinstance(image,tuple)
        hints=()
        if multi:
            if len(image)==3:
                image,_,hints=image
            else:
                image,_=image
        source=image
        scale = min(2 if image.height < 130 else 1, self.limit/max(image.size))
        if scale != 1:
            image = image.resize(tuple(max(1, round(n*scale)) for n in image.size))
        data = Buffer(image.width*image.height)
        data.length = data.capacity
        memoryview(data).cast("B")[:] = image.tobytes()
        with SoftwareBitmap(BitmapPixelFormat.GRAY8,*image.size) as bitmap:
            bitmap.copy_from_buffer(data)
            result = await self.engine.recognize_async(bitmap)
            if not multi:
                row=combine(result.lines,scale)
                return await self.verify_quotes(source,row) if verify else row
            scene=self.regions(result.lines,scale)
        from regions import Scene,value_gaps
        # Only geometry crosses frames. Never replay the previous source.
        # Small high-contrast replies can vanish in the full-frame OCR pass.
        if hints and not scene.blocks and not scene.obstacles:
            from text_rules import terminal
            for x,y,r,b in hints:
                h=b-y
                if h<10 or h>90:
                    continue
                mid=(x+r)//2
                radius=max(5*h,(r-x)//2+h//2)
                left,top=max(0,mid-radius),max(0,y-h)
                area=(left,top,min(mid+radius,source.width),min(b+h,source.height))
                roi=source.crop(area)
                dark,light=roi.getextrema()
                if light-dark<50:
                    continue
                try:
                    read=await self.read(roi,verify=False)
                except OSError:
                    break
                if read and terminal(read.text):
                    a,u,c,v=read.box
                    if abs(top+(u+v-y-b)/2)<h and a>2 and c<roi.width-2:
                        box=(left+a,top+u,left+c,top+v)
                        scene=Scene((Reading(read.text,box),))
                break
        if verify and any(" " in x.text and len(x.text)<=26 for x in scene.blocks):
            scene=await self.menu_check(source,scene)
        slots=value_gaps(scene,source.size)
        uncertain=[i for i,row in enumerate(scene.blocks) if PAIR.search(row.text)][:2]
        stacked=[i for i,row in enumerate(scene.blocks) if row.text.casefold() in {"store","shop"}][:1]
        if not self.repairs and not slots and not uncertain and not stacked:
            return scene
        blocks=list(scene.blocks)
        obstacles=list(scene.obstacles)
        # Restrict the second pass to fragmented single rows. Bound extra work.
        for i,block in sorted(enumerate(blocks),key=lambda p:-len(p[1].text)):
            if block.box not in self.repairs[:3]:
                continue
            l,t,r,b=block.box
            pad=max(4,(b-t)//3)
            area=(max(0,l-pad),max(0,t-pad),min(source.width,r+pad),min(source.height,b+pad))
            reading=await self.read(source.crop(area))
            if not reading or len(reading.text)>len(block.text)*1.5+3:
                continue
            # A second pass may supply missing words, never remove known ones.
            tokens=lambda s:re.findall(r"[a-z0-9]+",s.lower())
            new=iter(tokens(reading.text))
            if all(s in new for s in tokens(block.text)):
                blocks[i]=Reading(reading.text,block.box)
        # WinRT sometimes drops an entire column of small numbers/keys. Use
        # the image to protect occupied cells, even when OCR cannot name them.
        for n,(l,t,r,b) in enumerate(slots):
            roi=source.crop((l,t,r,b))
            low,high=roi.getextrema()
            if high-low<14:
                continue
            if n<4:
                try:
                    reading=await self.read(roi)
                except OSError:
                    reading=None
                if reading and term(reading.text) and re.search(r"[a-zA-Z]{2}",reading.text):
                    x,y,a,z=reading.box
                    blocks.append(Reading(reading.text,(x+l,y+t,a+l,z+t)))
                    continue
            obstacles.append((l,t,r,b))
        for i in uncertain:
            blocks[i]=await self.verify_quotes(source,blocks[i])
        for i in stacked:
            blocks[i]=await self.stacked_label(source,blocks[i],blocks)
        return Scene(tuple(blocks),tuple(obstacles),len(uncertain),recovered=scene.recovered)

    def __call__(self, image):
        from vision import WindowFrame,recognize
        if isinstance(image,WindowFrame):
            return asyncio.run(recognize(self,image))
        return asyncio.run(self.read(image))


def dialogue_punctuation(body,zh):
    if not re.search("[一-鿿]",zh):
        return zh
    # Keep paired speech marks even when the model drops one.
    if len(body)>2 and body[0] in '"“' and body[-1] in '"”':
        return '“'+dialogue_punctuation(body[1:-1],zh.strip(' "“”'))+'”'
    if body.count('"')==2 and zh.count('"')==2:
        zh=zh.replace('"','“',1).replace('"','”',1)
    # Recover one missing comma only where the model left a single clause gap.
    gap=r"(?<=[一-鿿])\s+(?=[一-鿿])"
    if (len(re.findall(r",\s+[A-Za-z]",body))==1 and not re.search("[，,。；？！]",zh[:-1])
            and len(re.findall(gap,zh))==1):
        zh=re.sub(gap,"，",zh)
    match=re.search(r"(\.{3,}|…+|[!?]+|(?<!\.)\.)$",body)
    if not match or not re.search(r"[一-鿿0-9。.!?！？…]$",zh):
        return zh
    mark=match[1]
    ending="……" if "…" in mark or "..." in mark else mark.translate(str.maketrans(".!?","。！？"))
    return zh.rstrip(" 。.!?！？…")+ending


TOKEN = re.compile(r"\[[^\]\n]{1,32}\]|\{[^{}\n]{1,50}\}|%(?:\d+\$)?[-+.\d]*[sdif]|"
                   r"<[^<>\n]{1,40}>|\d+(?:[.,:]\d+)*%?")

# The small OPUS model sometimes treats subjectless commands as fragments.
# Only supply an implicit subject for a narrow range of clear imperatives.
ORDER = re.compile(r"^(Look|Follow|Turn|Take|Save|Find|Leave|Check|Cross|Open|Close|"
                   r"Light|Enter|Stop|Move|Search|Return|Collect|Read|Go|Walk|Stay) "
                   r"(?:the|a|an|your|my|at|in|behind|to|through|towards?|by|left|right) ")
KEEP = re.compile(r"Keep (the [a-z]+(?<!s)) (lit|dry|open|closed|warm|safe|hidden|clean|alive)[.!]?")

# Short negated clauses can trigger repeated or contradictory model output.
# Only match a complete grammatical form; never truncate a compound sentence.
SUBJECT = {"i":"我","you":"你","he":"他","she":"她","we":"我们","they":"他们"}
OBJECT = {"me":"我","you":"你","him":"他","her":"她","us":"我们","them":"他们"}
ACTION = {"trust":"信任","believe":"相信","blame":"怪","know":"认识","hate":"恨",
          "like":"喜欢","love":"爱","need":"需要","understand":"理解","remember":"记得",
          "fear":"怕","support":"支持","respect":"尊重","recognize":"认得"}


def negative_clause(text):
    match=re.fullmatch(r"(\w+) (?:do not|does not|don't|doesn't) (\w+) (\w+)([.!]?)",text.casefold().replace("’","'"))
    if match:
        who,verb,obj,mark=match.groups()
        if who in SUBJECT and verb in ACTION and obj in OBJECT:
            return SUBJECT[who]+"不"+ACTION[verb]+OBJECT[obj]+("！" if mark=="!" else "。")


def protected(text):
    """Use in-context surrogates. Never silently drop or rewrite a control token."""
    mapping = {}
    def replace(match):
        original = match.group()
        if (re.fullmatch(r"\[[A-Z]\]", original) and
                original[1] not in mapping and text.count(original[1]) == 1):
            key = original[1]
        else:
            key = str(73519 + len(mapping))
            while key in text or key in mapping:
                key = str(int(key)+1)
        mapping[key] = original
        return key
    return TOKEN.sub(replace, text), mapping


@lru_cache(maxsize=1)
def glossary():
    return json.loads(ARCHIVE.parent.parent.joinpath("glossary.json").read_text("utf-8"))


def term(text,words=None,*,menu_only=False):
    """Whole labels and complete, unambiguous commands. Leave complex clauses intact."""
    words=glossary() if words is None else words
    clean=" ".join(text.split())
    key=clean.casefold()
    if RISK and not menu_only and (chosen:=expression(clean)):
        return chosen
    if key in words:
        return words[key]
    if not menu_only and clean.endswith(('.','!')) and (phrase:=spoken(clean)):
        return phrase
    contextual=contextual_label(clean,menu_only)
    if contextual:
        return contextual
    if not menu_only:
        if fixed:=item(clean) or negative_clause(clean):
            return fixed
        ability=re.fullmatch(r"(\w+) can (trust|believe|hear|see|help) (\w+)([.!]?)",key)
        if ability and ability[1] in SUBJECT and ability[3] in OBJECT:
            verb={"trust":"相信","believe":"相信","hear":"听见","see":"看见","help":"帮"}[ability[2]]
            return SUBJECT[ability[1]]+"可以"+verb+OBJECT[ability[3]]+("！" if ability[4]=="!" else "。")
    if re.fullmatch(r"(?:\d+(?:[.,]\d+)?(?:\s*%|\s*[x×]\s*\d+|\s*Hz)?|\[[A-Za-z0-9 +]+\])",clean,re.I):
        return clean
    if key.endswith(" volume") and key[:-7] in words:
        return words[key[:-7]]+"音量"
    # OCR may read a label and an adjacent value as a single run.
    pair=re.fullmatch(r"(.+?)\s+(\d+(?:[.,]\d+)?%?|\d+\s*[x×]\s*\d+|on|off|enabled|disabled|windowed|fullscreen)",clean,re.I)
    if pair and ":" not in clean and pair[1].casefold().endswith(
            ("volume","resolution","mode","subtitles","brightness","vibration","sync","sensitivity")):
        label=term(pair[1],words)
        value=term(pair[2],words)
        if label and value:
            return label+"："+value
    if clean.count(":")==1:
        label,option=clean.split(":")
        left=term(label,words)
        right=term(option,words)
        if left and label.strip()[:1].isalpha() and (right or not option.strip()):
            return left+"："+(right or "")
    return None


class Translator:
    def __init__(self):
        if not verified():
            raise RuntimeError("翻译模型缺失或损坏，请重新运行「安装依赖.cmd」。")
        # Allow the model's threads to sleep between bursts. Process-local only.
        os.environ.setdefault("OMP_WAIT_POLICY","PASSIVE")
        import ctranslate2
        import sentencepiece
        with ZipFile(ARCHIVE) as z:
            self.tokenizer = sentencepiece.SentencePieceProcessor(
                model_proto=z.read(ARCHIVE.stem+"/sentencepiece.model"))
            files = {p.split("/")[-1]:z.read(p) for p in z.namelist()
                     if "/model/" in p and not p.endswith("/")}
            self.model = ctranslate2.Translator("model",files=files,device="cpu",
                                   compute_type="int8",intra_threads=3)

        self.words=glossary()
        # Initialise CPU kernels before signalling readiness.
        self.infer(['The light is still on.'],isolate=True)

    def infer(self, texts, *, isolate=False):
        pieces=[self.tokenizer.encode(t,out_type=str) for t in texts]
        if any(len(p)>240 for p in pieces):
            raise RuntimeError("文字过多，请缩小框选范围。")
        # Guard against pathological repetition. Retry legitimate long outputs
        # with the original budget rather than silently truncating a sentence.
        limit=min(300,max(40,max(map(len,pieces))*3+12))
        result=self.model.translate_batch(pieces,beam_size=4,max_decoding_length=limit,
                                          no_repeat_ngram_size=4,num_hypotheses=4 if RISK else 1)
        outputs=[]
        for source,tokens,r in zip(texts,pieces,result):
            decoded=r.hypotheses[0]
            if RISK and len(r.hypotheses)>1:
                # Already scored by the same beam. Reject whole candidates, never
                # trim a hallucinated suffix to manufacture an acceptable string.
                for rank,hyp in enumerate(r.hypotheses):
                    candidate="".join(hyp).replace("▁"," ").strip()
                    if ("<unk>" not in candidate and checked(source,candidate)
                            and (rank==0 or re.search("[一-鿿]",candidate))):
                        decoded=hyp
                        counts["alternate"]+=int(rank>0)
                        break
            if len(decoded)>=limit and len(set(decoded))>len(decoded)*.35 and limit<300:
                decoded=self.model.translate_batch([tokens],beam_size=4,max_decoding_length=300,
                                                   no_repeat_ngram_size=4)[0].hypotheses[0]
            text="".join(decoded).replace("▁"," ").strip()
            invalid=(not text or "<unk>" in text or len(decoded)>=300 or
                     (len(decoded)>=limit and len(set(decoded))<=len(decoded)*.35))
            if invalid and not isolate:
                raise RuntimeError("未获得有效翻译，请重新框选。")
            outputs.append(None if invalid else re.sub(r"\.$","。",text))
        return outputs

    def translate(self,text):
        return self.infer([text])[0]

    def prepare(self,text):
        if len(text)>600:
            raise RuntimeError("文字过多，请缩小框选范围。")
        # Preserve the original key prompts and any speaker label verbatim.
        speaker=re.match(r"^([A-Z][a-zA-Z '-]{1,22}):\s+(.+)",text)
        prefix=(speaker[1]+"：") if speaker else ""
        body=speaker[2] if speaker else text
        body=body.replace("’","'")
        for old,new in (("won't","will not"),("can't","cannot"),("don't","do not"),
                        ("doesn't","does not"),("didn't","did not"),("isn't","is not"),
                        ("aren't","are not"),("wouldn't","would not")):
            body=re.sub(r"\b"+old+r"\b",lambda m:new.capitalize() if m[0][0].isupper() else new,body,flags=re.I)
        if RISK:
            body=clarify(body)
        source,mapping=protected(body)
        order=False
        feed=re.sub(r"\b(battery is|batteries are) dead\b",r"\1 out of power",source,flags=re.I)
        # Distinguish embedded questions from hypothetical conditions, and
        # physical return with a group from other meanings of "get back".
        feed=re.sub(r"\b(need(?:s)? to know) if\b",r"\1 whether",feed,flags=re.I)
        feed=re.sub(r"\bgets back with (?=the (?:others|group|team|kids)\b)",
                    "returns with ",feed,flags=re.I)
        # Water motion in a river/flood context refers to level, not physical falling.
        if re.search(r"\b(?:flood|river|creek|lake|tide)\b",source,re.I):
            feed=re.sub(r"\bwater goes (down|up)\b",
                        lambda m:"water level "+("falls" if m[1].lower()=="down" else "rises"),
                        feed,flags=re.I)
        # Resolve common ambiguities before inference. Leave preference
        # questions ("What does X like?") and negated directions untouched.
        if re.fullmatch(r"What(?:'s| is) (?:everyone|everybody|he|she|it|the .+?) like(?: [^?]+)?\?",source,re.I):
            feed=re.sub(r"^What's ","What is ",source,flags=re.I)
        elif move:=re.fullmatch(r"Go back (inside|outside|upstairs|downstairs)([.!]?)",source,re.I):
            direction={"inside":"indoors","outside":"outdoors"}.get(move[1].lower(),move[1].lower())
            feed="Go back "+direction+(move[2] or ".")
        elif re.search(r"\bso (we|they|you|I) can get out there\b",source,re.I):
            feed=re.sub(r"\bcan get out there\b","can go out there",source,flags=re.I)
        elif state:=KEEP.fullmatch(source):
            feed=f"Make sure {state[1]} remains {state[2]}."
        elif peek:=PEEK.fullmatch(source):
            feed=peek[1]
        elif ORDER.match(source) and not re.search(r"[.?!].",source):
            feed="You must "+source[0].lower()+source[1:]
            order=True
        clause=condition(source)
        if clause:
            feed=clause[0]+"."
        return naturalize(idioms(feed) if RISK else feed),(body,source,mapping,prefix,order)

    def finish(self,result,meta):
        body,source,mapping,prefix,order=meta
        result=checked(source if mapping else body,result)
        if not result:
            raise RuntimeError('译文包含异常字符，正在复核。')
        if peek:=PEEK.fullmatch(body):
            return prefix+"探头看看"+result.rstrip("。")+"另一边"+(peek[2] or "")
        negative=negative_clause(body)
        if negative:
            return prefix+negative
        if re.match(r"^What(?:'s| is) .+ like\b",body,re.I):
            result=result.replace("像什么样","怎么样")
        if order:
            result,n=re.subn(r"^你(?:必须|一定要|得|需要)\s*","",result)
            if not n or not result:
                result=self.translate(source)
        result=with_terms(source,result)
        if mapping:
            if all(result.count(k)==1 for k in mapping):
                result=re.sub("|".join(map(re.escape,mapping)),lambda m:mapping[m[0]],result)
            if sorted(TOKEN.findall(body))!=sorted(TOKEN.findall(result)):
                parts=re.split("("+TOKEN.pattern+")",body)
                result=" ".join(self.translate(s) if i%2==0 and re.search("[a-zA-Z]",s)
                                else s.strip() for i,s in enumerate(parts)).strip()
                if sorted(TOKEN.findall(body))!=sorted(TOKEN.findall(result)):
                    raise RuntimeError("按键或数值无法可靠保留，请缩小选区重试。")
        result=re.sub(r"(?<=[一-鿿])\?", "？",result)
        result=re.sub(r"(?<=[一-鿿]),\s*", "，",result)
        if re.search(r"\bleft[.!]?$",body,re.I):
            result=re.sub(r"^尚有(.+?)残存([。.！]?)$",r"还剩\1\2",result)
        result=re.sub(r"^(按(?:住|下)?)\s*(\[[^\]]+\])\s*来?",r"\1\2",result)
        # Some models append a repeat of the input after a good translation.
        if re.search("[一-鿿]",result) and not mapping and len(body.split())>=2:
            echo=re.escape(body.rstrip("?.!"))
            result=re.sub(r"\s*"+echo+r"[。.!?！？]?$","",result,flags=re.I)
        if body.count("?")==1 and body.endswith("?") and not mapping and not re.search(r"[.!]",body):
            # Ignore an invented answer following a single question.
            questions=re.split(r"(?<=[?？])",result)
            if len(questions)==3 and not questions[2] and questions[1].strip().startswith(questions[0][:2]):
                result=questions[0]
        if not result or re.search(r"[\ue000-\uf8ff]",result) or (
                result.casefold().strip(" !?.。！？")==body.casefold().strip(" !?.。！？")
                and not re.fullmatch(r"(?:[A-Z]{2,5}|Steam|\[[^\]]+\])",body)):
            raise RuntimeError("未获得有效翻译，请重新框选。")
        if re.search(r"美元|美金|欧元|英镑|日元",result) and not re.search(
                r"\$|[€£¥]|\b(?:dollars?|bucks?|pounds?|euros?|yen|usd|cash|money|cents?)\b",body,re.I):
            raise RuntimeError("未获得有效翻译，请重新框选。")
        if re.search(r"[(（]中文\s*[(（]简体",result) and "chinese" not in body.lower():
            raise RuntimeError("未获得有效翻译，请重新框选。")
        if clause:=condition(source):
            result=clause[1]+result.rstrip("。.！! ")+"，就"+clause[2]+"。"
        result=dialogue_punctuation(body,result)
        return prefix+re.sub(r"(?<=[一-鿿]) +(?=[一-鿿])","",result)

    def resolved(self,feed,meta,value,*,tried=False):
        try:
            if tried and not value:
                raise RuntimeError("未获得有效翻译，请重新框选。")
            return self.finish(value or self.translate(feed),meta)
        except RuntimeError:
            # One bounded second attempt. Do not cache an English echo as a success.
            counts["retry"]+=1
            retry=feed.rstrip(" .!?")
            if not retry:
                raise
            if feed==retry:
                retry+="."
            return self.finish(self.translate(retry),meta)

    def __call__(self,text):
        if isinstance(text,str):
            fixed=term(text,getattr(self,"words",{}))
            if fixed:
                return fixed
            if backend.status=="混元对白":
                value=self([text])[0]
                if value:
                    return value
            feed,meta=self.prepare(text)
            return self.resolved(feed,meta,None)
        # Batch distinct uncached blocks. Isolate bad blocks from healthy neighbours.
        out=[None]*len(text)
        work=[]
        for i,s in enumerate(text):
            fixed=term(s,self.words)
            if fixed:
                out[i]=fixed
            else:
                try:
                    work.append((i,*self.prepare(s)))
                except RuntimeError:
                    pass
        future=None
        if hasattr(text,"candidate"):
            if text.candidate and text.candidate[0] in text:
                n=text.index(text.candidate[0])
                future=text.candidate[1]
        elif len(work)==1 or (RISK and work and backend.status=="混元对白"):
            n=min((i for i,_,_ in work if eligible(text[i])),key=lambda i:len(text[i]),default=work[0][0])
            future=backend.begin(text[n])
        if work:
            try:
                values=self.infer([w[1] for w in work],isolate=True)
            except RuntimeError:
                values=[None]*len(work)
            for (i,feed,meta),value in zip(work,values):
                try:
                    out[i]=self.resolved(feed,meta,value,tried=True)
                except RuntimeError:
                    pass
        if future is not None:
            chosen=backend.choose(future,out[n],text[n])
            if chosen:
                out[n]=dialogue_punctuation(text[n],chosen)
        safe=[checked(s,z) for s,z in zip(text,out)]
        counts["returned"]+=sum(map(bool,safe))
        counts["empty"]+=safe.count(None)
        return safe


# HUD icons sometimes look like a capital A. Only strip one in a
# clearly imperative prompt with a trailing control. Translate the noun.
PEEK = re.compile(r"(?:A )?Peek over ((?:the |a )?[a-zA-Z-]+(?: [a-zA-Z-]+){0,2})( \([A-Z0-9]+\))",re.I)
