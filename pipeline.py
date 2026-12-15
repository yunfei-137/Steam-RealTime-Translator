"""One live OCR request and one replaceable translation request. UI owns state."""
from collections import OrderedDict
from queue import Queue, Empty
from threading import Thread
from time import perf_counter

from engines import Recognizer, Translator, Reading, TOKEN, term, negative_clause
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
        if old:
            same=signature(value.text)==signature(old.text)
            if same:
                self.candidate=None
                # Avoid repainting every time the OCR rectangle shifts a pixel.
                if max(abs(a-b) for a,b in zip(old.box,value.box))>5:
                    self.reading=Reading(old.text,value.box)
                return
            if self.output and self.candidate!=value.text:
                # Wait for a second observation of a likely single-letter OCR slip.
                from difflib import SequenceMatcher
                first,second=signature(old.text),signature(value.text)
                shortened=(len(second)>=.55*len(first) and first.startswith(second+" ")
                           and not value.text.endswith((".","?","!")) and value.box[2]<old.box[2])
                crucial=r"\b(?:no|not|never|\w+n't|cannot|left|right|on|off|up|down|in|out)\b"
                names=r"\b[A-Z][a-z]+\b"
                if (len(old.text)>=12 and TOKEN.findall(value.text)==TOKEN.findall(old.text)
                        and re.findall(names,old.text)==re.findall(names,value.text)
                        and re.findall(crucial,first)==re.findall(crucial,second)
                        and (shortened or SequenceMatcher(None,first,second).ratio()>.90)):
                    self.candidate=value.text
                    return
        self.candidate=None
        self.failed=False
        self.read(value,now)

    def lost(self,now):
        if self.missing is None:
            self.missing=now

    def reset(self):
        super().reset()
        self.missing=self.candidate=None
        self.failed=False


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

    @staticmethod
    def due(track,now):
        text=track.reading.text
        if text.endswith((".","!","?")) and not text.endswith(".."):
            return True
        fragment=re.search(r"(?:[,….]|\b(?:a|an|the|and|or|to|of|your|my))$",text,re.I)
        return now-track.since >= (.115 if fragment else .045)

    def live(self):
        return self.tracks if self.global_mode else {0:self.dialogue}

    def outputs(self):
        return [(i,t.reading,t.output) for i,t in self.live().items() if t.output]

    def reserved(self):
        return tuple(t.reading.box for t in self.live().values() if t.reading)+self.obstacles

    def observe(self,value,now):
        self.returned+=1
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
            if t.missing is not None and now-t.missing>=.225 and (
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
                    if t and version==t.serial:
                        if output:
                            t.accept(version,output)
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
                  and self.ocr_started is None and
                  self.due(t,now)):
                t.requested=now
                pending.setdefault(text,[]).append((i,t.serial))
        if pending:
            self.batch=now
            self.translation_count+=len(pending)
            self.translate.send((self.epoch,tuple(pending.values())),tuple(pending))

    def close(self):
        for worker in (self.recognize,self.translate):
            worker.close()
        for worker in (self.recognize,self.translate):
            worker.thread.join(timeout=.35)
