"""Read-only Telltale smoke test. No keyboard, focus changes, saved text or frames."""
import tkinter as tk
from time import perf_counter as clock,sleep
import json
from collections import Counter
from difflib import SequenceMatcher
from math import ceil
from statistics import median
import desktop as d
from main import App
from interface import intersects
from pipeline import signature,finished


def stats(values):
    if not values:
        return None
    return [len(values),round(median(values),1),round(sorted(values)[ceil(.95*len(values))-1],1)]


class Stream:
    """Summarize recognition changes in the lower half. No text leaves memory."""
    def __init__(self):
        self.prev=""
        self.counts=Counter()
        self.batches=[]
        self.submitted=None
        self.tick=None
        self.widths=[]
        self.long_versions=set()
        self.completed={}
        self.previewed=set()
        self.sentences=set()
        self.shown_sentences=set()
        self.prefix=set()
        self.missing_prefix=set()
        self.sign_frames=0
        self.multi_frames=0
        self.deferred=0
        self.no_output=0

    def sample(self,app):
        p=app.pipe
        # Check between OCR returns as well. A fast translation can appear
        # and vanish before the next recognition callback.
        l,t,r,b=app.viewport
        for i,tr in p.live().items():
            if not tr.reading or tr.missing is not None or tr.reading.box[1]<=(b-t)/2:
                continue
            version=(p.epoch,i,tr.serial)
            visible=i in app.layers.windows
            units=tr.parts or [tr]
            for u in units:
                if finished(u.reading.text):
                    self.sentences.add(u.ticket)
                    if visible and u.output:
                        self.shown_sentences.add(u.ticket)
            if tr.parts and not tr.output and tr.parts[0].output:
                ticket=tr.parts[0].ticket
                if visible:
                    self.prefix.add(ticket)
                elif ticket in self.prefix:
                    self.missing_prefix.add(ticket)
            if visible and tr.preliminary and not tr.output:
                self.previewed.add(version)
            if len(tr.reading.text)>=40 and finished(tr.reading.text):
                self.long_versions.add(version)
                if visible and tr.output and version not in self.completed:
                    self.completed[version]=(clock()-tr.since)*1000
        if p.batch!=self.submitted:
            if self.submitted is not None:
                self.batches.append(p.translation_ms)
            self.submitted=p.batch
        if self.tick==p.returned:
            return
        self.tick=p.returned
        self.sign_frames+=int(bool(vars(p).get("waiting_signs",0)))
        self.deferred+=vars(p).get("waiting_signs",0)
        self.multi_frames+=int(any(tr.parts and tr.missing is None for tr in p.live().values()))
        self.no_output+=sum(1 for tr in p.live().values() if tr.reading and tr.missing is None
                            and tr.failed and not tr.shown())
        lines=sorted((tr.reading for tr in p.live().values() if tr.reading
                      and tr.missing is None and tr.reading.box[1]>(b-t)/2),
                     key=lambda row:(row.box[1],row.box[0]))
        current=signature(" ".join(row.text for row in lines))
        before=self.prev
        if not current:
            kind="no_lower_text"
        elif not before:
            kind="appeared"
        elif current==before:
            kind="same"
        elif current.startswith(before):
            kind="prefix_grew"
        elif before.startswith(current):
            kind="prefix_shrank"
        elif SequenceMatcher(None,before[:250],current[:250]).ratio()>=.74:
            kind="similar"
        else:
            kind="different"
        self.counts[kind]+=1
        if current:
            self.widths.append(len(current))
            self.counts["multiple_rows"]+=int(len(lines)>1)
            self.counts["complete_mark"]+=int(lines[-1].text.endswith((".","!","?")))
            self.counts["long"]+=int(len(current)>=40)
            self.counts["translated_lower"]+=int(any(
                i in app.layers.windows and tr.reading in lines and tr.output for i,tr in p.live().items()))
            self.counts["queued"]+=int(p.batch is not None)
        self.prev=current

    def report(self,pipe):
        return dict(transitions=dict(self.counts),length_count_median_p95=stats(self.widths),
                    batch_count_median_p95_ms=stats(self.batches),
                    lower_preview_versions=len(self.previewed),
                    sentence_versions=len(self.sentences),submitted_sentences=len(self.shown_sentences),
                    prefixes=len(self.prefix),prefix_without_layer=len(self.missing_prefix),
                    deferred_sign_frames=self.sign_frames,quote_checks=vars(pipe).get("quote_checks",0),
                    multi_sentence_frames=self.multi_frames,deferred_sign_blocks=self.deferred,
                    failed_without_layer=self.no_output,
                    long_punctuated_versions=len(self.long_versions),
                    long_rendered_count_median_p95_ms=stats(list(self.completed.values())),
                    discarded=pipe.discarded,requests=pipe.translation_count)


class Gaps:
    """Count interruptions without writing or returning text. No inference across focus loss."""
    def __init__(self):
        self.active=set()
        self.start=None
        self.initial=Counter()
        self.same=self.changed=self.broken=0
        self.durations=[]

    def observe(self,now,shown,state):
        if shown:
            if self.start is not None:
                if self.active & shown:
                    self.same+=1
                else:
                    self.changed+=1
                self.durations.append(round(1000*(now-self.start),1))
                self.start=None
            self.active=shown
        elif self.active and self.start is None:
            self.start=now
            self.initial[state]+=1

    def suspend(self):
        self.broken+=int(self.start is not None)
        self.start=None
        self.active.clear()

    def report(self):
        return dict(started=sum(self.initial.values()),initial_state=dict(self.initial),
                    same_text_return=self.same,other_text_return=self.changed,
                    interrupted=self.broken,unfinished=int(self.start is not None),
                    completed_gap_ms=self.durations)


def run(app):
    app.passive=True
    games=[key for key,hwnd in app.windows.items()
           if key.startswith("Telltale Games  ·  ")
           and d.process_name(d.pid(hwnd)).casefold()=="walkingdead101.exe"]
    if len(games)!=1:
        print("请打开唯一的 The Walking Dead 游戏窗口后再试。")
        return
    app.combo.set(games[0])
    app.select()
    import sys
    if "--bilingual" in sys.argv:
        app.record_mode.set("录入双语")
        app.switch_capture()
    app.hud_enabled.set(False)
    app.running=True  # passive mode: do not request focus or restore the game
    print("请切回游戏并停在有英文的画面。收到首帧后观察 60 秒，等待上限 300 秒。",flush=True)
    deadline=clock()+300
    last_wait=None
    while app.running and not app.pipe.frames and clock()<deadline:
        app.root.update()
        if app.timeline.state!=last_wait:
            last_wait=app.timeline.state
            print("waiting",last_wait,flush=True)
        sleep(.016)
    if not app.running or not app.pipe.frames:
        print("没有有效帧，观察未开始。",app.timeline.state,flush=True)
        return
    start=clock()
    last=-5
    since=first=None
    maximum=peak=losses=previous=0
    lower=0
    overlap_samples=blocked_samples=0
    observed_ocr=observed_capture=0
    ocr_ms=[]
    capture_ms=[]
    bounds_ok=True
    gaps=Gaps()
    stream=Stream()
    while clock()-start<60:
        app.root.update()
        now=clock()
        if not app.running:
            break
        n=app.layer_count()
        if app.tracking:
            stream.sample(app)
            shown={signature(r.text) for i,r,_ in app.pipe.outputs() if i in app.layers.windows}
            gaps.observe(now,shown,app.timeline.state)
            if since is None:
                since=now
            maximum=max(maximum,now-since)
            peak=max(peak,n)
            if n and first is None:
                first=round(now-since,3)
            losses+=int(previous>0 and not n)
            previous=n
            count=0
            if app.pipe.returned!=observed_ocr:
                observed_ocr=app.pipe.returned
                ocr_ms.append(app.pipe.ocr_ms)
            if app.pipe.frames!=observed_capture:
                observed_capture=app.pipe.frames
                capture_ms.append(app.timeline.capture_ms)
            rects=[]
            overlap=blocked=False
            for layer in app.layers.windows.values():
                l,t,r,b=app.viewport
                box=d.w.RECT()
                bounds_ok &= bool(d.user.IsWindowVisible(layer.hwnd) and
                                  d.user.GetWindowRect(layer.hwnd,d.c.byref(box)) and
                                  l<=box.left<box.right<=r and t<=box.top<box.bottom<=b)
                count+=int(box.top>=(t+b)//2)
                local=box.left-l,box.top-t,box.right-l,box.bottom-t
                overlap |= any(intersects(local,o) for o in rects)
                blocked |= any(intersects(local,o) for o in app.pipe.reserved())
                rects.append(local)
            overlap_samples+=int(overlap)
            blocked_samples+=int(blocked)
            lower=max(lower,count)
        else:
            stream.prev=""
            gaps.suspend()
            since=None
            previous=0
        if now-start-last>=5:
            last=now-start
            print(round(last,1),app.timeline.state,app.pipe.frames,app.pipe.returned,
                  app.pipe.success,n,app.paint_count,flush=True)
        sleep(.005)
    print(json.dumps(dict(mode=app.record_mode.get(),state=app.timeline.state,longest_active_s=round(maximum,2),first_layer_s=first,stream=stream.report(app.pipe),
                          frames=app.pipe.frames,peak=peak,peak_lower=lower,
                          layer_overlap_samples=overlap_samples,reserved_overlap_samples=blocked_samples,
                          capture_count_median_p95_ms=stats(capture_ms),ocr_count_median_p95_ms=stats(ocr_ms),
                          direct=app.pipe.direct,cache=app.pipe.hits,model=app.pipe.success,
                          clause_previews=app.pipe.previews,
                          continuations=app.pipe.flow.joins,local_reads=app.pipe.local_reads,
                          corrected_blocks=app.pipe.repairs,
                          visible_in_bounds=bounds_ok if peak else None,
                          nonempty_to_empty=losses,gaps=gaps.report(),paints=app.paint_count,
                          hud=bool(app.hud and app.hud.shown))),flush=True)
    print("仅为图层计数。可见性、语义和闪烁需要看屏确认。")


if __name__=="__main__":
    root=tk.Tk()
    root.withdraw()
    app=App(root)
    try:
        run(app)
    finally:
        app.close()
