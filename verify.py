"""Desktop acceptance run. Only the built-in synthetic practice scene is measured."""
from pathlib import Path
from time import perf_counter, sleep
import json
import math
import platform
import re
import statistics
import sys
import winreg

import desktop as d
from demo import AREA, SAMPLES

SENTENCES = [
    "The bridge is closed.", "We must find the captain.", "Meet me at the station.",
    "The train leaves at noon.", "Can you hear me?", "This door is locked.",
    "Wait here until I return.", "Look behind the waterfall.", "The roads are safe now.",
    "I lost my map.", "Bring me 5 apples.", "The river is too deep.",
    "Dinner is ready.", "Press [F] to talk.", "There are 2 boats left.",
    "The shop opens tomorrow.", "I can see the lighthouse.", "Keep the lantern lit.",
    "Follow the blue lights.", "We need to cross the valley."
]


def run(app,started):
    root=app.root
    pipe=app.pipe
    def wait(test,seconds=6, *, allow_pause=False):
        until=perf_counter()+seconds
        while True:
            root.update()
            if test():
                return
            if perf_counter()>until or pipe.failed or (not app.running and not allow_pause):
                raise AssertionError((app.status_text["text"],app.tracking,pipe.ready,
                                       pipe.ocr_count,pipe.translation_count,pipe.dialogue.reading))
            sleep(.008)

    def drive(duration):
        until=perf_counter()+duration
        wait(lambda: perf_counter()>=until,duration+1,allow_pause=True)

    def shown():
        return (app.rendered and app.overlay.shown and
                d.user.IsWindowVisible(app.overlay.hwnd))

    def show(text):
        demo.set(text)
        d.dwm.DwmFlush()
        start=perf_counter()
        old=app.paint_count
        wait(lambda: app.paint_count>old and shown())
        assert d.dwm.DwmFlush()==0
        elapsed=round((perf_counter()-start)*1000,1)
        return dict(source=text,recognized=pipe.dialogue.reading.text,
                    translation=pipe.dialogue.output,ms=elapsed)

    root.update()
    app.mode.set("manual")
    app.select()
    app.open_practice()
    demo=app.practice
    win=demo.window
    win.attributes("-topmost",True)
    win.lift()
    win.focus_force()
    drive(.3)
    assert app.target==d.handle(win) and app.region==AREA
    wait(lambda:pipe.ready,25,allow_pause=True)
    ready=round(1000*(perf_counter()-started))
    print("ENGINES READY", ready,flush=True)
    # Exercise the same selector and callbacks as an actual mouse drag.
    app.pick_btn.invoke()
    root.update()
    canv=app.selector.canvas
    canv.event_generate("<ButtonPress-1>",x=AREA[0],y=AREA[1])
    canv.event_generate("<B1-Motion>",x=AREA[2],y=AREA[3])
    canv.event_generate("<ButtonRelease-1>",x=AREA[2],y=AREA[3])
    root.update()
    assert app.selector is None and app.region==AREA
    def switch_to_demo():
        for _ in range(3):
            win.lift()
            win.focus_force()
            d.user.SetForegroundWindow(app.target)
            drive(.35)
            if d.user.GetForegroundWindow()==app.target:
                return
        print("Waiting for foreground. desktop active:",bool(d.user.GetForegroundWindow()),
              "visible:",d.visible(app.target),flush=True)
        wait(lambda:d.user.GetForegroundWindow()==app.target,10)

    app.start_btn.invoke()
    switch_to_demo()
    real_focus=d.user.GetForegroundWindow()==app.target
    wait(shown,12)
    assert d.dwm.DwmFlush()==0
    cold=round(1000*(perf_counter()-started))
    print("FIRST",pipe.dialogue.reading,pipe.dialogue.output,cold,real_focus,flush=True)
    assert pipe.dialogue.reading.text==SAMPLES[0] and "[E]" in pipe.dialogue.output
    first=pipe.dialogue.output
    def counters():
        return pipe.translation_count,pipe.ocr_count,app.paint_count
    counts=counters()
    if "--quick" not in sys.argv:
        # A desktop notification can interrupt a run. Only measure ten *continuous*
        # foreground seconds. Never ignore a repaint or request in a live session.
        for attempt in range(3):
            counts=counters()
            epoch=pipe.epoch
            end=perf_counter()+10
            while perf_counter()<end:
                drive(.08)
                if pipe.epoch!=epoch:
                    print("Foreground interval interrupted:",app.status_text["text"], flush=True)
                    switch_to_demo()
                    wait(shown)
                    break
                assert shown() and counters()==counts,(app.status_text["text"],counts,counters())
            else:
                break
        else:
            raise AssertionError("未能取得连续 10 秒的前台时间")
        print("PASS: 10 seconds unchanged, no OCR, translation or repaint",counts,flush=True)
    second=show(SAMPLES[1])
    print("SECOND",second,flush=True)
    assert second["recognized"]==SAMPLES[1] and "3" in second["translation"]
    demo.set("")
    wait(lambda:not app.overlay.shown)
    held=show("My sister lives near the old mill.")
    print("HELD OUT",held,flush=True)
    assert held["recognized"]==held["source"] and re.search("[一-鿿]",held["translation"])
    before=app.paint_count
    old_position=app.rendered[2:4]
    win.geometry("+165+155")
    wait(lambda:app.paint_count>before)
    assert app.rendered[2:4]!=old_position
    app.start_btn.invoke()
    n=pipe.frames
    drive(.3)
    assert not shown() and pipe.frames==n
    app.start_btn.invoke()
    wait(shown)
    # Verify focus gate with a different, controlled top level.
    root.lift()
    root.focus_force()
    d.user.SetForegroundWindow(d.handle(root))
    drive(.45)
    focus_change=d.user.GetForegroundWindow()!=app.target
    assert focus_change
    n=pipe.frames
    drive(.35)
    assert not shown() and pipe.frames==n
    switch_to_demo()
    wait(shown)
    print("PASS: clear, move, pause, resume. Foreground switch tested:",focus_change,flush=True)
    win.iconify()
    wait(lambda:not shown())
    n=pipe.frames
    drive(.25)
    assert pipe.frames==n
    win.deiconify()
    switch_to_demo()
    wait(shown)
    # Deliver WM_HOTKEY to our own registered queue. Never generate global keystrokes.
    assert app.hotkey.thread_id
    for expected in (False,True):
        assert d.user.PostThreadMessageW(app.hotkey.thread_id,0x312,1,0)
        wait(lambda:app.running==expected and bool(shown())==expected,allow_pause=True)
    print("PASS: minimize, restore, registered hotkey queue",flush=True)
    if "--quick" in sys.argv:
        return
    results=[]
    failures=0
    for sentence in SENTENCES:
        assert sentence not in pipe.dialogue.cache
        requests=pipe.translation_count
        try:
            row=show(sentence)
            row["pass"]=(row["recognized"]==sentence and
                         bool(re.search("[一-鿿]",row["translation"])) and
                         pipe.translation_count==requests+1)
        except AssertionError:
            if not app.running or not app.tracking:
                raise
            row=dict(source=sentence,ms=None)
            row["pass"]=False
            demo.set("")
            wait(lambda:not shown())
        failures+=int(not row["pass"])
        results.append(row)
        print(row,flush=True)
    timings=sorted(row["ms"] for row in results if row["pass"])
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                         r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
        cpu=winreg.QueryValueEx(key,"ProcessorNameString")[0].strip()
    summary=dict(os=platform.platform(),cpu=cpu,screen=[d.user.GetSystemMetrics(n) for n in (0,1)],
                 region=AREA,client=app.size,capture="BitBlt",
                 engine="en-US Windows OCR, Argos en_zh 1.9 int8 CPU 3 threads",
                 first=first,second=second,held_out=held,retained_10s=True,
                 first_foreground=real_focus,focus_change=focus_change,
                 ready_ms=ready,cold_ms=cold,failed=failures,count=len(results),
                 median_ms=round(statistics.median(timings),2) if timings else None,
                 p95_ms=timings[math.ceil(len(timings)*.95)-1] if timings else None,
                 under_1s=sum(t<1000 for t in timings),samples=results)
    dest=Path(__file__).parent/"reports"
    dest.mkdir(exist_ok=True)
    out=dest/"v1-desktop.json"
    out.write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(out,summary["median_ms"],summary["p95_ms"],"failures",failures)
    win.geometry("900x400")
    wait(lambda:app.region is None,allow_pause=True)
    assert not app.running and not shown()
    print("PASS: resize protection")
    assert not failures, "One or more samples failed; see report."
