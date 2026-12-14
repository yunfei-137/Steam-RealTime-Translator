"""Exercise the real controls against our own synthetic foreground window."""
from time import perf_counter as clock,sleep
import tkinter as tk
from unittest.mock import patch
from main import App
from practice import FIRST
import desktop as d


def run(app):
    root=app.root
    def wait(condition,seconds=10):
        end=clock()+seconds
        while clock()<end:
            root.update()
            if condition():
                return
            sleep(.008)
        raise AssertionError((app.status_text["text"],app.timeline.state))

    root.update()
    app.open_practice()
    play=app.practice
    win=play.window
    play.moving=False
    app.stats.set(True)
    app.hud_enabled.set(True)
    app.diagnostics()
    wait(lambda:app.pipe.ready)
    original=app.target
    app.combo.event_generate("<MouseWheel>",delta=-120)
    root.update()
    assert original==app.target
    app.refresh()
    assert original==app.target
    win.attributes("-topmost",True)

    def focus():
        win.lift()
        win.focus_force()
        d.user.SetForegroundWindow(app.target)
        wait(lambda:d.user.GetForegroundWindow()==app.target,4)

    focus()
    app.probe("probe")
    focus()
    wait(lambda:app.viewer is not None)
    assert app.pipe.frames==1 and app.pipe.returned==1 and app.pipe.success==6
    assert app.shot is None and not app.running
    assert any(FIRST in w.get("1.0","end") for w in app.viewer.winfo_children() if isinstance(w,tk.Text))
    app.close_viewer()
    print("PASS single frame, six translations, preview closed",flush=True)
    app.probe("test")
    focus()
    wait(lambda:app.overlay.shown)
    assert app.layer_count()==0
    wait(lambda:not app.running)
    assert app.paint_count==0 and app.pipe.frames==1 and not app.overlay.shown
    print("PASS independent test label, automatic hide",flush=True)

    focus()
    def capture():
        x,y,w,h=d.client(app.target)
        area=x,y,x+w,y+h
        ignored=app.layers.handles()|({app.hud.hwnd} if app.hud else set())
        assert d.pid(app.target)==d.os.getpid() and d.clear_view(app.target,area,ignored)
        d.dwm.DwmFlush()
        pixels=d.capture(area)
        assert d.clear_view(app.target,area,ignored)
        return pixels.tobytes()
    clean=capture()
    app.toggle()
    focus()
    wait(lambda:app.layer_count()==6 and app.hud and app.hud.shown)
    assert capture()==clean,"The HUD or overlay was captured"
    wait(lambda:app.pipe.frames>8)
    assert app.pipe.ocr_count==2 and app.timeline.last_good
    assert app.pipe.hits==6
    print("PASS no recapture with HUD + six layers, static reuse",flush=True)
    win.attributes("-topmost",False)
    root.lift()
    root.focus_force()
    wait(lambda:not app.tracking)
    assert not app.hud.shown and not app.layer_count() and app.timeline.last_good
    with patch.object(root,"clipboard_append") as put,patch.object(root,"clipboard_clear"):
        app.copy_report()
        report=put.call_args.args[0]
        assert "图层 6" in report and FIRST not in report and "练习场" not in report
    app.diagnostics()
    root.update()
    print("PASS foreground snapshot and redacted report",flush=True)
    app.select()
    assert app.timeline.last_good=="" and app.pipe.frames==0 and app.pipe.hits==0
    print("PASS target reset",flush=True)


if __name__=="__main__":
    app=App(tk.Tk())
    try:
        run(app)
    finally:
        app.close()
