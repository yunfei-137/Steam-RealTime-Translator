"""One live OCR request and one replaceable translation request. UI owns state."""
from collections import OrderedDict
from queue import Queue, Empty
from threading import Thread
from time import perf_counter

from engines import Recognizer, Translator, Reading, TOKEN, term, negative_clause, dialogue_punctuation
from vocabulary import item
import re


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
        self.output = self.cache[self.reading.text] = output
        if len(self.cache)>128:
            self.cache.popitem(last=False)
        self.requested = None
        return True


def signature(s):
    # Equivalent OCR punctuation only. Negation, digits and key labels remain significant.
    return " ".join(s.casefold().replace("’","'").split()).rstrip(".,… ")


def finished(text):
    return bool(re.search(r"""(?<!\.)[.!?]["'’”)]*$""",text))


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
        self.missing=None
        old=self.reading
        extending=False
        if old:
            first,second=signature(old.text),signature(value.text)
            if first==second:
                self.observations+=1
                self.candidate=None
                if finished(value.text) and not finished(old.text):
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

    def lost(self,now):
        if self.missing is None:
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
        self.missing=self.candidate=None
        self.failed=False
        self.observations=0
        self.growing=False
        self.preview=self.preliminary=None

    def shown(self):
        if self.output:
            return self.reading,self.output
        if self.preliminary and not self.failed and self.missing is None:
            return Reading(self.preview[1],self.reading.box),self.preliminary


class Pipeline:
    def __init__(self):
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
        self.reused=self.menu=False
        self.blocks=self.filtered=0
        self.last=self.ocr_started=self.black_since=self.batch=None
        self.dialogue.reset()
        self.tracks={}
        self.obstacles=()
        self.recheck=False
        self.recognize.discard()
        self.translate.discard()

    def frame(self,image,now):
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
            self.recognize.send(self.epoch,(image,True) if self.global_mode else image)

    def sample_interval(self):
        # Accelerate cheap frames without saturating a large display.
        if self.menu or (self.reused and self.last_frame and self.last_frame-self.last_ocr>1.2):
            return .12
        return max(.065,min(.12,self.ocr_ms*.0012))

    def due(self,track,now):
        text=track.reading.text
        if finished(text):
            return True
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
        return [(i,*display) for i,t in self.live().items() if (display:=t.shown())]

    def reserved(self):
        return tuple(t.reading.box for t in self.live().values() if t.reading)+self.obstacles

    def observe(self,value,now):
        self.returned+=1
        self.reused=False
        self.blocks=len(value.blocks) if self.global_mode else int(value is not None)
        self.filtered=len(value.obstacles) if self.global_mode else 0
        if not self.global_mode:
            if value is None:
                self.dialogue.lost(now)
            else:
                self.dialogue.update(value,now)
        else:
            self.obstacles=value.obstacles
            blocks=value.blocks
            self.menu=any(" " in block.text and term(block.text,menu_only=True) for block in blocks)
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
                        pairs.append((int(not same),dy*3+dx,i,n))
                    elif same and dy<5*h and dx<12*h:
                        pairs.append((2,dy*3+dx,i,n))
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
                self.tracks[i].lost(now)
            for n,block in enumerate(blocks):
                if n not in used:
                    self.next_id+=1
                    track=self.tracks[self.next_id]=Track(self.cache)
                    track.update(block,now)
        self.recheck=any(t.candidate or t.missing==now and t.reading
                         for t in self.live().values())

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
                self.success+=int(bool(output))
                for i,version in tickets:
                    t=live.get(i)
                    if isinstance(version,tuple) and t and t.preview==version and not t.output:
                        if output:
                            t.preliminary=output.rstrip("。.!！…")+"…"
                            self.previews+=1
                    elif t and version==t.serial:
                        if output:
                            t.accept(version,dialogue_punctuation(t.reading.text,output))
                        else:
                            t.failed=True
                            t.requested=None
                    else:
                        self.discarded+=1
        if self.batch is not None and now-self.batch>8:
            raise RuntimeError("翻译超时，请暂停后继续，仍无响应请重开工具。")
        pending={}
        # Oldest first so continuous changes cannot starve another region.
        for i,t in sorted(live.items(),key=lambda p:(p[1].since or 0,
                          len(p[1].reading.text) if p[1].reading else 0)):
            if t.requested is not None and now-t.requested>8:
                raise RuntimeError("翻译超时，请暂停后继续，仍无响应请重开工具。")
            if not t.reading or t.output or t.failed or t.missing is not None:
                continue
            text=t.reading.text
            if text in self.cache:
                self.hits+=1
                t.output=self.cache[text]
                self.cache.move_to_end(text)
            elif (match:=term(text) if self.menu else item(text,immediate=True) or negative_clause(text)):
                t.output=match
                self.direct+=1
            elif (self.batch is None and (len(pending)<8 or text in pending)
                  and self.ocr_started is None and self.due(t,now)):
                t.requested=now
                pending.setdefault(text,[]).append((i,t.serial))
        if not pending and self.batch is None and self.ocr_started is None:
            # One speculative clause at most. Completed rows always go first.
            for i,t in live.items():
                if (not t.growing or t.preview or t.output or t.failed or t.missing is not None
                        or not t.reading or finished(t.reading.text) or t.requested is not None):
                    continue
                head=preview_clause(t.reading.text)
                if head:
                    t.preview=(t.serial,head)
                    pending[head]=[(i,t.preview)]
                    break
        if pending:
            self.batch=now
            self.translation_count+=len(pending)
            self.translate.send((self.epoch,tuple(pending.values())),tuple(pending))

    def close(self):
        for worker in (self.recognize,self.translate):
            worker.close()
        for worker in (self.recognize,self.translate):
            worker.thread.join(timeout=.35)
