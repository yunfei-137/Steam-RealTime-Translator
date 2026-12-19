"""One live OCR request and one replaceable translation request. UI owns state."""
from collections import OrderedDict
from queue import Queue, Empty
from threading import Thread
from time import perf_counter

from engines import Recognizer, Translator, Reading, TOKEN, term, negative_clause, dialogue_punctuation
from vocabulary import item, incomplete_sign
from text_rules import sentences,terminal
from continuity import Continuity,enabled,unfinished
from contextual import pair_interactions,contextual_label,SceneNames
from copy import copy
import re
from local_mt import backend, eligible
from quality24 import clean
from quality32 import FLOW, RISK, MODE, clarify, counts
from continuity import open_phrase


class AssistedBatch(tuple):
    """Carry one already-dispatched local candidate with the exact source batch."""
    def __new__(cls, texts, candidate):
        obj=super().__new__(cls,texts)
        obj.candidate=candidate
        return obj


class Worker:
    def __init__(self, factory, name):
        self.inputs = Queue(maxsize=1)
        self.results = Queue()
        self.factory, self.name = factory, name
        self.seconds=0
        self.ready = False
        self.thread = Thread(target=self.work,daemon=True,name=name)
        self.thread.start()

    def work(self):
        try:
            if self.factory is Recognizer:
                import winrt.runtime as rt
                rt.init_apartment(rt.ApartmentType.MULTI_THREADED)
            engine = self.factory()
        except Exception as exc:
            self.results.put((None,None,self.error(exc)))
            return
        self.ready = True
        while True:
            payload = self.inputs.get()
            if payload is None:
                return
            key, value = payload
            before=perf_counter()
            try:
                self.results.put((key,engine(value),None))
            except Exception as exc:
                self.results.put((key,None,self.error(exc)))
            finally:
                self.seconds+=perf_counter()-before
                del value,payload

    def error(self, exc):
        if isinstance(exc, RuntimeError) and str(exc).startswith(
                ("翻译模型","请在 Windows","文字过多","未获得","按键或数值")):
            return str(exc)
        return f"{self.name}失败（{type(exc).__name__}），请检查安装或重新框选。"

    def discard(self):
        try:
            self.inputs.get_nowait()
        except Empty:
            pass

    def send(self, key, value):
        self.discard()
        self.inputs.put_nowait((key,value))

    def receive(self):
        while True:
            try:
                yield self.results.get_nowait()
            except Empty:
                return

    def close(self):
        self.discard()
        self.inputs.put_nowait(None)


class Dialogue:
    """A generation expires on source changes, pause, focus loss and reselection."""
    def __init__(self):
        self.serial = 0
        self.cache = OrderedDict()
        self.reset()

    def reset(self):
        self.serial += 1
        self.reading = self.output = self.requested = None
        self.since = None

    def read(self, value, now):
        if (value and value.text) != (self.reading and self.reading.text):
            self.reset()
            self.since = now
        self.reading = value

    def due(self, now):
        if self.reading and not self.output and self.requested is None and now-self.since >= .16:
            source = self.reading.text
            if source in self.cache:
                self.output = self.cache[source]
                self.cache.move_to_end(source)
            else:
                self.requested = now
                return self.serial,source

    def accept(self, serial, output):
        if serial != self.serial or self.requested is None:
            return False
        key=getattr(self,"cache_key",None) or self.reading.text
        self.output = self.cache[key] = output
        if len(self.cache)>128:
            self.cache.popitem(last=False)
        self.requested = None
        return True


def signature(s):
    # Equivalent OCR punctuation only. Negation, digits and key labels remain significant.
    return " ".join(s.casefold().replace("’","'").split()).rstrip(".,… ")


def same_words(a,b):
    # Only terminal punctuation is optional. Never strip digits or internal marks.
    return signature(a).rstrip("?!")==signature(b).rstrip("?!")


def finished(text):
    return terminal(text)


# English function words at the end of a changing line are evidence that the
# sentence is still being painted. This is not a delay for complete replies.
DANGLING=re.compile(r"(?:[,….]|\b(?:a|an|the|and|or|to|of|your|my|we|they|he|she|I|"
                     r"can|could|shall|should|would|will|must|have to|in|with|until|before|"
                     r"because|if|that|but|our|some))$",re.I)
LEAD=re.compile(r"^(?:i|you|we|she|he|they|it|the|if|that|this|there|do|did|are|"
                r"where|why|what|when|can|could|would|will|how)\s+\S+(?:\s+\S+)?$",re.I)
BOUNDARY=re.compile(r"[,;]\s+|\s+(?=(?:before|after|because|until|while|when|and|but|so|unless|if|"
                    r"or\s+(?:they|we|she|he|you|I|it))\b)",re.I)
INTRO=re.compile(r"^(?:well|hey|look|listen|okay|yeah|so),\s+",re.I)
SPOKEN=re.compile(r"^(?:I|you|we|he|she|it|they|that|there)['’](?:m|s|d|ll|ve|re)\s+\w",re.I)
REVERSAL=re.compile(r"\b(?:no|not|never|\w+n['’]t|cannot|instead|except|if|unless|rather)\b",re.I)
BARE_AUX=re.compile(r"(?:I|we|you|he|she|they|it)\s+(?:have|had|has|do|did|does|"
                    r"could|would|might|should|will|can|must)(?:n['’]t)?",re.I)
CLAUSE_START=re.compile(r"^(?:I|you|we|he|she|it|they)\s+(?:\w+ed|can|could|must|might|"
                        r"(?:do|does|did)n['’]t\s+have|"
                        r"would|will|should|need|want|think|thought|have|has|know|see|"
                        r"believe|feel|found|am|are|is|was|were)\b",re.I)


def preview_clause(text,confirmed=None):
    """Only an independent clause with an observed boundary, never a guessed next word."""
    intro=INTRO.match(text)
    offset=intro.end() if intro else 0
    body=text[offset:]
    def has_subject(clause):
        return CLAUSE_START.match(clause) or SPOKEN.match(clause)
    # The next sentence may itself be negative. Its polarity does not
    # change a preceding complete sentence in the same growing caption.
    first=re.match(r"([^.!?]+[.!?])\s+[A-Z]",body)
    if (first and 4<=len(first[1].split())<=14 and has_subject(first[1])
            and not re.search(r"\b(?:Mr|Mrs|Ms|Dr|St|Jr|Sr|[A-Z])\.$",first[1])
            and not TOKEN.search(first[1])):
        return text[:offset+len(first[1])]
    head=text[:offset]+BOUNDARY.split(body,maxsplit=1)[0]
    # "to" alone is ambiguous. It may continue an already translated
    # noun phrase, but should never trigger extra speculative model work.
    if confirmed and text.startswith(confirmed) and re.match(r" to\b",text[len(confirmed):]):
        head=confirmed
    if (head==text or not 5<=len(head[offset:].split())<=14 or DANGLING.search(head)
            or REVERSAL.search(text[len(head):]) or TOKEN.search(head)
            or not has_subject(head[offset:])):
        return None
    return head


def reflow(a,b):
    # A vanished block reappears as one sentence in a different row.
    x,y,r,u=a.box
    l,t,z,v=b.box
    h=max(14,min(u-y,v-t))
    if min(abs(x-l),abs(x+r-l-z)/2)>3*h or abs(t-y)>4*h:
        return False
    return any(len(s.split())>=3 and same_words(s,q)
               for s in sentences(a.text) for q in sentences(b.text))


def unique_sources(rows):
    # Two OCR passes on the same ink. Distinct rectangles stay independent.
    result=[]
    for row in sorted(rows,key=lambda b:-len(b.text)):
        x,y,r,u=row.box
        for other in result:
            l,t,z,v=other.box
            if (min(v,u)-max(y,t)>.65*min(v-t,u-y)
                    and min(z,r)-max(x,l)>.7*min(z-l,r-x)
                    and (same_words(row.text,other.text) or reflow(row,other)
                         or (v-t>1.45*(u-y) and x>=l-4 and r<=z+4
                             and len(row.text)>=6 and row.text in other.text))):
                break
        else:
            result.append(row)
    return sorted(result,key=rows.index)


def adjacent_row(a,b):
    """A possible reflow, considered only after matching all visible neighbours."""
    l,t,r,u=a
    x,y,z,v=b
    h=max(u-t,v-y)
    overlap=min(r,z)-max(l,x)
    return (abs(t+u-y-v)<=3.4*h and overlap>.55*min(r-l,z-x)
            and min(abs(l-x),abs(l+r-x-z)/2)<2*h)


class Track(Dialogue):
    def __init__(self,cache):
        super().__init__()
        self.cache=cache
        self.missing=None
        self.candidate=None
        self.failed=False

    def update(self,value,now):
        # Ignore a missing glyph splitting one already confirmed word.
        # Do this before splitting sentences, which would discard the child ticket.
        if self.reading and self.output and self.missing is None and adjacent_row(self.reading.box,value.box):
            old=self.reading.text
            if len(old)==len(value.text) and old!=value.text:
                diff=[i for i,(x,y) in enumerate(zip(old,value.text)) if x!=y]
                if len(diff)==1:
                    i=diff[0]
                    if (value.text[i]==" " and i>=2 and old[i-2:i+3].isalpha()
                            and len(old[i-2:i+3])==5 and old[i].islower()):
                        self.observations+=1
                        self.reading=Reading(old,value.box)
                        return
        # Keep one layout anchor, but give each sentence its own lifetime.
        # A shallow copy transfers the first outstanding ticket on A -> A+B.
        if FLOW and not self.parts and self.reading and self.observations>=2:
            head=self.reading.text
            stem=head.rstrip(".!?")
            if (stem!=head and len(stem.split())>=2 and value.text.startswith(stem+" ")
                    and adjacent_row(self.reading.box,value.box)
                    and re.match(r"(?:We|I|You|They|He|She|It|That|This|Please|Why|What|How|Where)\b",
                                 value.text[len(stem)+1:])):
                value=Reading(head+value.text[len(stem):],value.box)
        strings=sentences(self.restore_stops(value.text) if self.parts else value.text)
        if len(strings)<2 and not self.parts:
            return self.update_one(value,now)
        prior=list(self.parts) if self.parts else ([copy(self)] if self.reading else [])
        parts=[]
        for text in strings:
            match=next((j for j,tr in enumerate(prior) if same_words(tr.reading.text,text)),None)
            if match is None and prior and not finished(prior[-1].reading.text) and (
                    text.startswith(prior[-1].reading.text) or signature(text)==signature(prior[-1].reading.text)):
                match=len(prior)-1
            child=prior.pop(match) if match is not None else Track(self.cache)
            child.update_one(Reading(text,value.box),now)
            parts.append(child)
        if len(parts)==1:
            # Return to normal single-line processing when earlier text scrolls off.
            serial=self.serial+1
            self.__dict__.update(vars(parts[0]))
            self.serial=serial
            return
        self.missing=None
        self.read(value,now)
        self.parts=parts
        self.compose()

    def restore_stops(self,text):
        """Only restore punctuation between two still-visible matching spans."""
        pos=0
        pending=[]
        for index,(left,right) in enumerate(zip(self.parts,self.parts[1:])):
            head=left.reading.text
            if text.startswith(head+" ",pos):
                pos+=len(head)+1
                continue
            stem=head.rstrip(".?!")
            if stem==head or not text.startswith(stem+" ",pos):
                break
            end=pos+len(stem)
            tail=right.reading.text
            following=tail.rstrip(".?!") if index+2<len(self.parts) else tail
            if not following or not text.startswith(following,end+1):
                break
            after=end+1+len(following)
            if finished(tail) and after<len(text) and text[after] not in " .?!":
                break
            pending.append((end,head[len(stem):]))
            pos=end+1
        for end,marks in reversed(pending):
            text=text[:end]+marks+text[end:]
        return text

    def compose(self):
        if self.parts:
            self.failed=any(tr.failed for tr in self.parts)
            self.output=("".join(tr.output for tr in self.parts)
                         if all(tr.output for tr in self.parts) else None)

    def settled(self):
        return all(t.output or t.failed or t.fragment for t in self.parts or [self])

    def update_one(self,value,now):
        self.missing=None
        old=self.reading
        extending=False
        if old:
            first,second=signature(old.text),signature(value.text)
            if first==second or (first.rstrip("?!")==second.rstrip("?!") and
                                 (finished(value.text) or finished(old.text))):
                self.observations+=1
                self.candidate=None
                if finished(value.text) and (not finished(old.text) or first!=second):
                    self.reading=value
                    if self.output:
                        self.output=dialogue_punctuation(value.text,self.output)
                # Avoid repainting every time the OCR rectangle shifts a pixel.
                if max(abs(a-b) for a,b in zip(old.box,value.box))>5:
                    self.reading=Reading(self.reading.text,value.box)
                return
            # An extending caption is not a spelling correction. Let the final
            # punctuation and the whole line bypass fragment suppression.
            extending=bool(first and not finished(old.text) and
                (second.startswith(first) or (len(first.split())>=3 and
                 second.startswith(first.rsplit(" ",1)[0]+" ") and len(second)>len(first))))
            if (self.output or self.requested is not None) and self.candidate!=value.text and not extending:
                # Wait for a second observation of a likely single-letter OCR slip.
                from difflib import SequenceMatcher
                shortened=(len(second)>=.55*len(first) and first.startswith(second+" ")
                           and not value.text.endswith((".","?","!")) and value.box[2]<old.box[2])
                # A disappearing top row is different from the next speaker:
                # the remaining words and their row must both belong to the old box.
                l,t,r,b=value.box
                x,y,z,v=old.box
                partial=(len(first)>=40 and len(second.split())>=3 and v-y>1.35*(b-t)
                         and l>=x-5 and r<=z+5 and (
                         (first.endswith(" "+second) and abs(b-v)<=5
                          and not re.search(r"[.?!]\s*$",first[:-len(second)])) or
                         (first.startswith(second+" ") and abs(t-y)<=5 and not finished(value.text))))
                crucial=r"\b(?:no|not|never|\w+n't|cannot|left|right|on|off|up|down|in|out)\b"
                names=r"\b[A-Z][a-z]+\b"
                if (len(old.text)>=12 and TOKEN.findall(value.text)==TOKEN.findall(old.text)
                        and not (finished(value.text) and not finished(old.text))
                        and (partial or re.findall(names,old.text)==re.findall(names,value.text))
                        and (partial or re.findall(crucial,first)==re.findall(crucial,second))
                        and (shortened or partial or SequenceMatcher(None,first,second).ratio()>.90)):
                    self.candidate=value.text
                    return
        # Keep only an unchanged leading clause of this very utterance.
        # Its ticket is independent from the full translation's generation.
        preview=self.preview
        preliminary=self.preliminary
        if self.output and self.growing and extending and preview_clause(value.text,old.text)==old.text:
            preview=(self.serial,old.text)
            preliminary=self.output.rstrip("。.!！…")+"…"
        keep=bool(preview and extending and preview_clause(value.text,preview[1])==preview[1])
        self.candidate=None
        self.failed=False
        self.read(value,now)
        if keep:
            self.preview=preview
            self.preliminary=preliminary
        self.growing=extending
        self.observations=1

    def recover(self):
        # The future lives only on this generation. A valid visible result wins.
        future=self.assist
        if self.output:
            self.assist=None
        elif self.failed and future is not None and future.done():
            self.assist=None
            try:
                value=future.result()
            except Exception:
                return
            if clean(self.reading.text,value):
                self.failed=False
                self.output=dialogue_punctuation(self.reading.text,value)
                if self.cache_key:
                    self.cache[self.cache_key]=self.output
                    if len(self.cache)>128:
                        self.cache.popitem(last=False)
                backend.used+=1
                counts["rescued"]+=1

    def lost(self,now):
        if self.missing is None:
            self.last_visible=self.shown()
            self.missing=now

    def retention(self):
        # Reading comfort only while the original area is empty. Replacements,
        # preview text, short prompts and session resets never gain this grace.
        if (self.output and self.reading and len(self.reading.text)>=40
                and (finished(self.reading.text) or self.observations>=2)):
            return .285
        return .225

    def reset(self):
        super().reset()
        self.ticket=object()
        self.assist=None
        self.cache_key=None
        self.fragment=False
        self.last_visible=None
        self.parts=[]
        self.missing=self.candidate=None
        self.failed=False
        self.observations=0
        self.growing=False
        self.preview=self.preliminary=None

    def shown(self):
        if self.missing is not None:
            return self.last_visible
        if self.output:
            return self.reading,self.output
        if self.parts:
            done=[tr for tr in self.parts if tr.output]
            if done:
                return (Reading(" ".join(t.reading.text for t in done),self.reading.box),
                        "".join(t.output for t in done))
        if self.preliminary and not self.failed and self.missing is None:
            return Reading(self.preview[1],self.reading.box),self.preliminary


class Pipeline:
    def __init__(self):
        self.continuous=enabled("B")
        self.local_ocr=enabled("C")
        self.walking=False
        self.rgb=self.local_ocr
        self.recognize=Worker(Recognizer,"文字识别")
        self.translate=Worker(Translator,"本地翻译")
        self.cache=OrderedDict()
        self.dialogue=Track(self.cache)
        self.epoch=0
        self.next_id=0
        self.global_mode=False
        self.last_ocr=0
        self.failed=None
        self.new_session()

    def new_session(self):
        clean.cache_clear()
        self.invalid_outputs=0
        self.frames=self.ocr_count=self.translation_count=0
        self.returned=self.success=self.hits=self.discarded=self.direct=0
        self.previews=0
        self.ocr_ms=self.translation_ms=0
        self.last_frame=None
        self.cache.clear()
        self.reset()

    @property
    def ready(self):
        return self.recognize.ready and self.translate.ready

    def reset(self):
        self.epoch+=1
        self.flow=Continuity()
        self.names=SceneNames()
        self.local_reads=self.repairs=0
        self.previous_scene=self.thumbnail=None
        self.full_at=None
        self.waiting_signs=self.quote_checks=0
        self.small_labels=[]
        self.new_labels=[]
        self.check_label=False
        self.reused=self.menu=False
        self.blocks=self.filtered=0
        self.last=self.ocr_started=self.black_since=self.batch=None
        self.dialogue.reset()
        self.choice_ids=set()
        self.choice_span=None
        self.tracks={}
        self.obstacles=()
        self.recheck=False
        self.recognize.discard()
        self.translate.discard()

    def frame(self,image,now):
        rgb=image if image.mode=="RGB" and self.rgb and self.global_mode else None
        if image.mode!="L":
            image=image.convert("L")
        self.frames+=1
        if image.getextrema()[1]<12:
            if self.black_since is None:
                self.reset()
                self.black_since=now
            if now-self.black_since>3:
                raise RuntimeError("持续黑屏，请切换窗口模式或重新框选后继续。")
            return
        self.black_since=None
        self.last_frame=now
        self.reused=False
        if self.ocr_started is None:
            # Exact frame comparison before OCR. Check a second time on uncertain input.
            if not self.recheck and self.last is not None and self.last.size==image.size:
                from PIL import ImageChops
                change=ImageChops.difference(image,self.last).getbbox()
                if not change:
                    self.reused=True
                    return
                # Only defer small changes entirely within a non-dialogue region.
                l,t,r,b=change
                if self.global_mode and now-self.last_ocr<.45 and any(
                    x-3<=l and y-3<=t and a+3>=r and z+3>=b
                    for x,y,a,z in self.obstacles):
                    self.reused=True
                    return
            self.last=image
            self.ocr_started=self.last_ocr=now
            self.ocr_count+=1
            sample=image
            if self.global_mode:
                hints=tuple(tr.reading.box for tr in self.tracks.values()
                            if tr.missing is None and finished(tr.reading.text))
                sample=(image,True,hints[:2]) if hints and len(hints)<=3 else (image,True)
                if rgb is not None:
                    from vision import WindowFrame
                    from PIL import ImageChops
                    thumb=image.resize((160,90),0)
                    cut=False
                    if self.thumbnail is not None:
                        hist=ImageChops.difference(thumb,self.thumbnail).histogram()
                        cut=sum(hist[55:])>6000
                    partial=(not cut and self.previous_scene is not None and not self.menu
                             and self.full_at is not None and now-self.full_at<.24)
                    if partial:
                        from vision import band
                        roi=band(self.previous_scene,image.size)
                        if roi and self.thumbnail:
                            y,z=roi[1]*90//image.height,roi[3]*90//image.height
                            diff=ImageChops.difference(thumb,self.thumbnail)
                            diff.paste(0,(0,y,160,z))
                            partial=sum(diff.histogram()[40:])<10
                        else:
                            partial=False
                    self.thumbnail=thumb
                    sample=WindowFrame(image,rgb,hints[:2],self.previous_scene,partial,cut,self.walking)
                    if not partial:
                        self.full_at=now
            self.recognize.send(self.epoch,sample)

    def sample_interval(self):
        # Accelerate cheap frames without saturating a large display.
        if self.menu or (self.reused and self.last_frame and self.last_frame-self.last_ocr>1.2):
            return .12
        if FLOW and not self.reused and any(t.reading and t.missing is None
                and not finished(t.reading.text) and not t.output for t in self.live().values()):
            return max(.043,min(.12,self.ocr_ms*.0012))
        return max(.060,min(.12,self.ocr_ms*.0012))

    def due(self,track,now):
        text=track.reading.text
        if finished(text):
            return True
        if self.continuous and unfinished(text) and (track.growing or track.observations<3) and now-track.since<.36:
            return False
        age=now-track.since
        if BARE_AUX.fullmatch(text):
            # "We have" often repeats while the next word is being painted.
            # A complete short reply with punctuation bypasses this check above.
            return track.observations>=3 or age>=.36
        if track.growing or DANGLING.search(text) or LEAD.fullmatch(text):
            # An unchanged follow-up frame is enough to confirm a caption even
            # when the game uses no end punctuation. A single-frame probe has
            # no follow-up, so keep a bounded fallback for it.
            if track.growing:
                return (track.observations>=3 or
                        (age>=.19 and (track.observations>=2 or self.reused)) or age>=.32)
            return track.observations>=2 or self.reused or age>=.24
        return age>=.045

    def live(self):
        return self.tracks if self.global_mode else {0:self.dialogue}

    def outputs(self):
        result=[]
        for i,t in self.live().items():
            display=t.shown()
            if not display:
                continue
            row,z=display
            if self.global_mode and i in self.choice_ids and self.choice_span:
                left,right=self.choice_span
                from engines import ChoiceReading
                row=ChoiceReading(row.text,(left,row.box[1],right,row.box[3]))
            if safe:=clean(row.text,z):
                result.append((i,row,safe))
        return result

    def reserved(self):
        return tuple(t.reading.box for t in self.live().values() if t.reading)+self.obstacles

    def observe(self,value,now):
        if self.global_mode:
            self.previous_scene=value
            self.local_reads+=int(value.local)
            self.repairs+=value.recovered
            if value.local:
                self.recheck=True
        if self.continuous:
            if self.global_mode:
                from dataclasses import replace
                if value.cut and (FLOW or RISK):
                    self.cache.clear()
                    if FLOW:
                        self.tracks.clear()
                raw=value.blocks
                if RISK:
                    raw=[Reading(clarify(b.text),b.box) for b in raw]
                blocks=self.flow.advance(raw,now,value.voices,value.cut)
                value=replace(value,blocks=tuple(pair_interactions(blocks)))
                self.names.observe(value.blocks,now,value.cut)
            else:
                rows=self.flow.advance([value] if value else [],now)
                value=rows[0] if rows else None
        self.returned+=1
        self.reused=False
        self.blocks=len(value.blocks) if self.global_mode else int(value is not None)
        self.filtered=len(value.obstacles) if self.global_mode else 0
        self.quote_checks+=value.quote_checks if self.global_mode else 0
        if not self.global_mode:
            if value is None:
                self.dialogue.lost(now)
            else:
                self.dialogue.update(value,now)
        else:
            self.obstacles=value.obstacles
            blocks=[]
            self.waiting_signs=0
            self.new_labels=[]
            self.check_label=False
            for block in value.blocks:
                if self.unclear_sign(block):
                    self.waiting_signs+=1
                    self.obstacles+=(block.box,)
                else:
                    blocks.append(block)
            if FLOW and len(blocks)>1:
                blocks=unique_sources(blocks)
            choices=[]
            if getattr(self,"walking",False) and self.last:
                from game_ink import row_group,broken
                w,h=self.last.size
                group=row_group(blocks,(w,h))
                if group:
                    radius=max([.14*w]+[abs(r.box[k]-w/2) for r in group for k in (0,2)])
                    self.choice_span=(int(w/2-radius),int(w/2+radius))
                    bottom=max(row.box[3] for row in group)
                    self.obstacles+=((self.choice_span[0],bottom,self.choice_span[1],h),)
                # Reserve the entire row even when only one end was recognised.
                for row in group:
                    x,y,z,b=row.box
                    self.obstacles+=((int(w/2-radius),y,int(w/2+radius),b),)
                    if abs(x+z-w)>.055*w or broken(row.text):
                        blocks.remove(row)
                    else:
                        choices.append(row)
                if not choices and (group or not value.local):
                    for i in self.choice_ids:
                        self.tracks.pop(i,None)
                    self.choice_ids.clear()
                    self.choice_span=None
                if group and not choices:
                    self.check_label=True
            self.blocks=len(blocks)
            self.small_labels=self.new_labels
            self.menu=any(" " in block.text and term(block.text,menu_only=True) for block in blocks)
            # Snapshot only pending sentences in a changing composite. The
            # original layout may split before its model response comes back.
            transfers=[]
            if self.batch is not None and (any(t.parts for t in self.tracks.values()) or
                    any(len(sentences(block.text))>1 for block in blocks)):
                transfers=[(i,u.reading,u.ticket,u.requested) for i,tr in self.tracks.items()
                           if tr.missing is None for u in tr.parts or [tr] if u.requested is not None]
            # Assign each ID at most once. Prefer matching text near its old position.
            pairs=[]
            for i,track in self.tracks.items():
                a,b,c,e=track.reading.box
                for n,item in enumerate(blocks):
                    l,t,r,f=item.box
                    h=max(16,min(f-t,e-b))
                    dx=min(abs(l-a),abs((l+r-a-c)/2))
                    dy=abs(t-b)
                    same=signature(track.reading.text)==signature(item.text)
                    if dy<.8*h and dx<max(5*h,(c-a)*.8):
                        pairs.append((0 if same else 2,dy*3+dx,i,n))
                    elif same and dy<5*h and dx<12*h:
                        pairs.append((1,dy*3+dx,i,n))
            matched,used=set(),set()
            for _,_,i,n in sorted(pairs):
                if i not in matched and n not in used:
                    self.tracks[i].update(blocks[n],now)
                    matched.add(i)
                    used.add(n)
            # A line can move by a whole row while changing text. Reuse the
            # old slot only for a unique replacement, never a matched neighbour.
            moved={}
            for i in self.tracks.keys()-matched:
                old=self.tracks[i].reading
                candidates=[n for n,item in enumerate(blocks) if n not in used
                            and adjacent_row(old.box,item.box)]
                if len(candidates)==1:
                    moved.setdefault(candidates[0],[]).append(i)
            for n,ids in moved.items():
                if len(ids)==1:
                    i=ids[0]
                    self.tracks[i].update(blocks[n],now)
                    matched.add(i)
                    used.add(n)
            for i in self.tracks.keys()-matched:
                old=self.tracks[i]
                if (FLOW and any(reflow(old.reading,b) for b in blocks)) or any(adjacent_row(old.reading.box,blocks[n].box) and
                       any(same_words(old.reading.text,s) for s in sentences(blocks[n].text))
                       for n in used):
                    del self.tracks[i]
                else:
                    old.lost(now)
            for n,block in enumerate(blocks):
                if n not in used:
                    self.next_id+=1
                    track=self.tracks[self.next_id]=Track(self.cache)
                    track.update(block,now)
            if choices:
                fresh={i for i,t in self.tracks.items() if t.missing is None and
                       any(adjacent_row(t.reading.box,row.box) and
                           abs(t.reading.box[1]-row.box[1])<12 for row in choices)}
                for i in self.choice_ids-fresh:
                    self.tracks.pop(i,None)
                self.choice_ids=fresh
            for old_id,read,ticket,submitted in transfers:
                units=[(i,u) for i,tr in self.tracks.items() if tr.missing is None
                       for u in tr.parts or [tr]]
                if any(u.ticket is ticket for _,u in units):
                    continue
                targets=[u for i,u in units if i!=old_id and u.requested is None and not u.output
                         and u.reading.text==read.text and adjacent_row(read.box,u.reading.box)]
                if len(targets)==1:
                    targets[0].ticket=ticket
                    targets[0].requested=submitted
                    if old_id in self.tracks and self.tracks[old_id].missing is not None:
                        del self.tracks[old_id]
        self.recheck=(self.global_mode and (self.check_label or value.local)) or any(t.candidate or t.missing==now and t.reading
                         for t in self.live().values())

    def unclear_sign(self,block):
        text=block.text
        if incomplete_sign(text):
            return True
        if not self.last or not re.fullmatch("[A-Za-z][A-Za-z '.-]{2,}",text) or finished(text):
            return False
        x,y,r,b=block.box
        w,h=self.last.size
        height=b-y
        if height>max(28,h*.035) or term(text):
            return False
        margin=min(x,w-r,y,h-b)
        small=height<h*.018
        mixed=bool(re.search("[a-z][A-Z]{2,}",text))
        if margin<height*2 and re.search(r" (?:ST|STO|STOR|SH|SHO)$",text):
            return True
        if (text.isupper() or mixed) and (small or margin<=height*.35 or mixed):
            # Confirmation is local to one moving label. An unchanged frame
            # is re-read once. Unknown but stable acronyms remain eligible.
            self.new_labels.append(block)
            if not any(old.text==text and abs(old.box[1]-y)<height*.5 and
                       abs(old.box[0]-x)<height*2 for old in self.small_labels):
                self.check_label=True
                return True
        # A moving, truncated copy of a nearby confirmed label. Keep the old
        # layer only under the normal dropout policy, never refresh its expiry.
        for tr in self.tracks.values():
            old=tr.reading
            if (tr.output and len(old.text)>len(text) and old.text.isupper()
                    and text in old.text and abs(old.box[1]-y)<height*.45
                    and abs(old.box[0]-x)<height*2):
                return True
        return False

    def pump(self,now=None):
        now=perf_counter() if now is None else now
        for key,value,error in self.recognize.receive():
            if key is None:
                self.failed=error
                raise RuntimeError(error)
            if key==self.epoch:
                sampled=self.ocr_started if self.ocr_started is not None else now
                self.ocr_ms=(now-sampled)*1000
                self.ocr_started=None
                if error:
                    raise RuntimeError(error)
                self.observe(value,now)
                # Include recognition time in the age of newly observed text.
                # Keep dropout/expiry timestamps on the result clock.
                for track in self.live().values():
                    if track.since==now:
                        track.since=sampled
            else:
                self.discarded+=1
        if self.ocr_started is not None and now-self.ocr_started>4:
            raise RuntimeError("识别超时，请缩小选区后继续。")
        live=self.live()
        for i,t in list(live.items()):
            if t.missing is not None and now-t.missing>=t.retention() and (
                    self.ocr_started is None or now-t.missing>=.34):
                t.reset()
                if self.global_mode:
                    del live[i]
        for key,values,error in self.translate.receive():
            if key is None:
                self.failed=error
                raise RuntimeError(error)
            epoch,submitted=key
            if epoch!=self.epoch:
                self.discarded+=1
                continue
            self.translation_ms=(now-self.batch)*1000 if self.batch is not None else 0
            self.batch=None
            if error:
                raise RuntimeError(error)
            for tickets,output in zip(submitted,values):
                original=output
                self.success+=int(bool(output))
                for i,version in tickets:
                    output=original
                    parent=live.get(i)
                    t=next((u for u in parent.parts or [parent] if u.ticket is version),None) if parent else None
                    if not t and not isinstance(version,tuple):
                        t=next((u for tr in live.values() for u in tr.parts or [tr]
                                if u.ticket is version),None)
                    if isinstance(version,tuple) and parent and parent.preview==version and not parent.output:
                        output=clean(version[1],output)
                        if output:
                            parent.preliminary=output.rstrip("。.!！…")+"…"
                            self.previews+=1
                    elif t:
                        if output and isinstance(t.cache_key,tuple) and t.cache_key[1]=='entity':
                            output=re.sub(r"\{([A-Za-z'-]+)\}",r"\1",output)
                        output=clean(t.reading.text,output)
                        if output:
                            t.accept(t.serial,dialogue_punctuation(t.reading.text,output))
                        else:
                            self.invalid_outputs+=1
                            t.failed=True
                            t.requested=None
                    else:
                        self.discarded+=1
        if self.batch is not None and now-self.batch>8:
            raise RuntimeError("翻译超时，请暂停后继续，仍无响应请重开工具。")
        pending={}
        # Oldest first so continuous changes cannot starve another region.
        units=[(i,u) for i,tr in live.items() if tr.missing is None for u in tr.parts or [tr]]
        enhanced=RISK and backend.status=="混元对白"
        candidate=None
        for i,t in sorted(units,key=lambda p:(p[1].since or 0,
                          not finished(p[1].reading.text) if p[1].reading else True)):
            if t.assist is not None:
                t.recover()
            if t.requested is not None and now-t.requested>8:
                raise RuntimeError("翻译超时，请暂停后继续，仍无响应请重开工具。")
            if not t.reading or t.output or t.failed or t.missing is not None:
                continue
            text=t.reading.text
            t.fragment=(text.casefold() in {"i","a","the","an"} or
                        bool(live[i].parts and not finished(text) and len(text)<3 and not item(text)))
            if t.fragment or (self.continuous and open_phrase(text)):
                continue
            # In a multi-clause track, do not publish a bare subject as a
            # complete second sentence. A finished reply always bypasses this.
            if (live[i].parts and not finished(text)
                    and re.fullmatch(r"(?:there|it|he|she|we|they|you)(?:['’](?:s|re|ll|ve))?",text,re.I)
                    and t.observations<3 and now-t.since<.36):
                continue
            feed=self.names.protect(text)
            if feed!=text:
                key=("en-zh/argos1.9/v23","entity",feed)
            elif backend.status=="混元对白":
                key=("en-zh/hy1.5/v23","menu" if self.menu else "dialogue",text)
            else:
                key=text
            if RISK:
                # Accept preloaded legacy entries only in the default standard scope.
                scope="entity" if feed!=text else "menu" if self.menu else "dialogue"
                version=("v32/"+MODE+"/"+backend.status,scope,feed,finished(text))
                if isinstance(key,str) and key in self.cache and scope=="dialogue":
                    self.cache[version]=self.cache.pop(key)
                key=version
            if key in self.cache and not clean(text,self.cache[key]):
                del self.cache[key]
                self.invalid_outputs+=1
            if key in self.cache:
                self.hits+=1
                t.output=clean(text,self.cache[key])
                self.cache.move_to_end(key)
            elif (match:=term(text) if self.menu else (contextual_label(text) if text.isupper() or " " in text else None) or item(text,immediate=True) or negative_clause(text)):
                t.output=clean(text,match)
                self.direct+=1
            else:
                # A finished sentence can start on the GPU even while a prior
                # CPU batch is draining. Do not speculate on incomplete words.
                if (enhanced and candidate is None and t.requested is None
                        and feed==text and eligible(feed) and not term(text)):
                    if t.assist is None and (backend.pending is None or backend.pending.done()):
                        t.assist=backend.begin(feed)
                        if t.assist and self.batch is not None:
                            counts["early"]+=1
                    if t.assist is not None:
                        candidate=(feed,t.assist)
                if (self.batch is not None or (len(pending)>=8 and feed not in pending)
                        or self.ocr_started is not None or not self.due(t,now)):
                    continue
                t.requested=now
                t.cache_key=key
                pending.setdefault(feed,[]).append((i,t.ticket))
        for t in live.values():
            t.compose()
        if not pending and self.batch is None and self.ocr_started is None:
            # One speculative clause at most. Completed rows always go first.
            for i,t in live.items():
                if (t.parts or not t.growing or t.preview or t.output or t.failed or t.missing is not None
                        or not t.reading or finished(t.reading.text) or t.requested is not None):
                    continue
                head=preview_clause(t.reading.text)
                if head and not open_phrase(head):
                    t.preview=(t.serial,head)
                    pending[head]=[(i,t.preview)]
                    break
        if pending:
            self.batch=now
            self.translation_count+=len(pending)
            payload=AssistedBatch(pending,candidate) if enhanced else tuple(pending)
            self.translate.send((self.epoch,tuple(pending.values())),payload)

    def close(self):
        for worker in (self.recognize,self.translate):
            worker.close()
        for worker in (self.recognize,self.translate):
            worker.thread.join(timeout=.35)
