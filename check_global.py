"""Deterministic desktop checks. No production screenshots or inputs are written."""
from time import perf_counter as clock,sleep,process_time
from pathlib import Path
import json
import sys
from statistics import median
import tkinter as tk
from PIL import Image
import desktop as d
from main import App
from verify import SENTENCES
from practice import scene
from interface import intersects


def run(app,fixture=False):
    root=app.root
    p=app.pipe
    demo=app.practice
    win=demo.window
    def wait(predicate,timeout=7):
        start=clock()
        while clock()-start<timeout:
            root.update()
            if predicate():
                return
            sleep(.006)
        raise AssertionError((app.status_text["text"],app.tracking,p.ocr_count,
                             len(p.outputs()),len(app.layers.windows)))
    def drive(seconds):
        start=clock()
        wait(lambda:clock()-start>=seconds,seconds+2)

    def restart():
        for _ in range(4):
            win.lift()
            win.focus_force()
            d.user.SetForegroundWindow(app.target)
            drive(.28)
            if app.tracking:
                break
        wait(lambda:app.tracking,12)

    def ready():
        return len(app.layers.windows)==6 and all(
            layer.shown and d.user.IsWindowVisible(layer.hwnd)
            for layer in app.layers.windows.values())

    def verify_layout():
        boxes=list(p.reserved())
        for (img,x,y),_,_ in app.layers.previous.values():
            rect=x,y,x+img.width,y+img.height
            assert not any(intersects(rect,o) for o in boxes)
            boxes.append(rect)

    assert app.pipe.global_mode and not app.region
    demo.moving=False
    win.attributes("-topmost",True)
    wait(lambda:p.ready,20)
    app.start_btn.invoke()
    restart()
    wait(ready)
    if app.hud_enabled.get():
        wait(lambda:app.hud is not None and app.hud.shown)
    verify_layout()
    # Reconstruct the practice view from the clean client crop and the exact rendered
    # RGBA layers. Display affinity deliberately excludes overlays from screen capture.
    x,y,w,h=d.client(app.target)
    rect=x,y,x+w,y+h
    def clean():
        assert d.pid(app.target)==d.os.getpid() and app.target==d.handle(win)
        assert d.clear_view(app.target,rect,app.layers.handles() | ({app.hud.hwnd} if app.hud else set()))
    clean()
    original=d.capture(rect).convert("RGBA")
    clean()
    for (img,l,t),_,_ in app.layers.previous.values():
        original.alpha_composite(img,(l,t))
    target=Path(__file__).parent/"reports"
    target.mkdir(exist_ok=True)
    original.save(target/"playground.png")
    print("PASS: global selection, 6 distinct labels",flush=True)
    # Real moving background, while retaining the same text and adjusting the timer.
    demo.moving=True
    for attempt in range(3):
        epoch=p.epoch
        initial=p.translation_count
        paints=app.paint_count
        start=clock()
        while clock()-start<10:
            drive(.035)
            if epoch!=p.epoch:
                print("Foreground interval interrupted:",app.status_text["text"],flush=True)
                restart()
                wait(ready)
                break
            assert ready() and p.translation_count==initial and app.tracking, (
                app.status_text["text"],p.translation_count,initial,app.tracking)
        else:
            break
    else:
        raise AssertionError("缺少连续十秒的前台测试时间")
    demo.moving=False
    print("PASS: dynamic 10 seconds, extra paints",app.paint_count-paints,flush=True)
    for change in range(4):
        before=p.translation_count
        stable={v.text:app.layers.windows[k].hwnd for k,v,_ in p.outputs()}
        demo.changed=change
        demo.paint()
        deadline=clock()+5
        while clock()<deadline:
            root.update()
            outputs={v.text:app.layers.windows[k].hwnd for k,v,_ in p.outputs()
                     if k in app.layers.windows}
            # Unchanged choices keep their own layer even during the update.
            expected={s for _,_,s in scene(0,changed=change,timer=demo.seconds) if not s.isdigit()}
            assert all(outputs.get(s)==stable[s] for s in stable.keys() & expected)
            if outputs.keys()==expected and ready():
                break
            sleep(.008)
        else:
            raise AssertionError("option update")
        assert p.translation_count==before+1
    print("PASS: 4 individual updates",flush=True)
    for style in range(1,5):
        demo.index=style
        demo.changed=-1
        demo.paint()
        expected=sorted(s for _,_,s in scene(style) if not s.isdigit())
        wait(lambda:ready() and sorted(v.text for _,v,_ in p.outputs())==expected)
        verify_layout()
    print("PASS: 5 layouts",flush=True)
    demo.panel.delete("all")
    d.dwm.DwmFlush()
    start=clock()
    wait(lambda:not app.layers.windows)
    cleared=round((clock()-start)*1000,1)
    print("clear ms",cleared,flush=True)
    demo.index=0
    demo.paint()
    wait(ready)
    demo.moving=False
    # Each of the 20 pages changes the first line. Clear all six cache entries
    # deliberately, so the total covers 120 cold translations, including siblings.
    rows=[]
    cpu=process_time()
    wall=clock()
    def stages():
        return dict(capture=app.capture_seconds,ocr=p.recognize.seconds,
                    translate=p.translate.seconds,paint=app.paint_seconds)
    initial_stages=stages()
    for s in SENTENCES:
        app.suspend()
        p.cache.clear()
        n=p.translation_count
        demo.paint(s)
        root.update_idletasks()
        d.dwm.DwmFlush()
        start=clock()
        wait(lambda:bool(app.layers.windows))
        d.dwm.DwmFlush()
        first=round((clock()-start)*1000,1)
        wait(ready)
        d.dwm.DwmFlush()
        ms=round((clock()-start)*1000,1)
        verify_layout()
        expected=sorted(txt for _,_,txt in scene(0,first=s) if not txt.isdigit())
        ok=p.translation_count-n==6 and sorted(v.text for _,v,_ in p.outputs())==expected
        rows.append(dict(source=s,first_ms=first,all_ms=ms,ok=ok))
    summary=dict(client=[w,h],duration_s=round(clock()-wall,2),
                 stage_s={k:round(v-initial_stages[k],3) for k,v in stages().items()},
                 cpu_s=round(process_time()-cpu,2),clear_ms=cleared,
                 fails=sum(not r["ok"] for r in rows))
    for k in ("first_ms","all_ms"):
        times=sorted(r[k] for r in rows)
        summary[k]=dict(median=round(median(times),1),p95=times[18],under_1s=sum(x<1000 for x in times))
    print(summary,flush=True)
    report="v21-fixture.json" if fixture else ("v21-diagnostics.json" if app.stats.get() else "v21-global.json")
    (target/report).write_text(json.dumps(dict(**summary,samples=rows),
                               ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    assert not summary["fails"]
    win.geometry("1240x700")
    wait(lambda:app.size==(1240,700) and ready())
    app.pause()
    assert not app.layers.windows and not app.tracking
    print("PASS: resize, pause",flush=True)


if __name__=="__main__":
    root=tk.Tk()
    app=App(root)
    try:
        root.update()
        app.open_practice()
        if "--diagnostics" in sys.argv:
            app.stats.set(True)
            app.hud_enabled.set(True)
            app.diagnostics()
        run(app)
    finally:
        app.close()
