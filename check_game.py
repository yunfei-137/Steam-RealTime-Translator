"""Read-only Telltale smoke test. No keyboard, focus changes, saved text or frames."""
import tkinter as tk
from time import perf_counter as clock,sleep
import json
import desktop as d
from main import App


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
    app.hud_enabled.set(True)
    app.running=True  # passive mode: do not request focus or restore the game
    start=clock()
    last=-5
    since=first=None
    maximum=peak=losses=previous=0
    lower=0
    bounds_ok=True
    while clock()-start<60:
        app.root.update()
        now=clock()
        if not app.running:
            break
        n=app.layer_count()
        if app.tracking:
            if since is None:
                since=now
            maximum=max(maximum,now-since)
            peak=max(peak,n)
            if n and first is None:
                first=round(now-since,3)
            losses+=int(previous>0 and not n)
            previous=n
            count=0
            for layer in app.layers.windows.values():
                l,t,r,b=app.viewport
                box=d.w.RECT()
                bounds_ok &= bool(d.user.IsWindowVisible(layer.hwnd) and
                                  d.user.GetWindowRect(layer.hwnd,d.c.byref(box)) and
                                  l<=box.left<box.right<=r and t<=box.top<box.bottom<=b)
                count+=int(box.top>=(t+b)//2)
            lower=max(lower,count)
        else:
            since=None
            previous=0
        if now-start-last>=5:
            last=now-start
            print(round(last,1),app.timeline.state,app.pipe.frames,app.pipe.returned,
                  app.pipe.success,n,app.paint_count,flush=True)
        sleep(.012)
    print(json.dumps(dict(longest_active_s=round(maximum,2),first_layer_s=first,
                          frames=app.pipe.frames,peak=peak,peak_lower=lower,
                          visible_in_bounds=bounds_ok if peak else None,
                          nonempty_to_empty=losses,paints=app.paint_count,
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
