"""Synthetic self-owned HWND. Never read the desktop or start a recorder."""
import os,time,json,tkinter as tk
from pathlib import Path
import desktop as d
from window_feed import WindowFeed,bounds

def probe(root):
    root.geometry("640x360+80+80")
    root.configure(bg="#207040")
    root.update()
    hwnd=d.handle(root)
    root.lift()
    root.focus_force()
    d.user.SetForegroundWindow(hwnd)
    root.update()
    g=d.client(hwnd)
    x,y,w,h=g
    area=(x,y,x+w,y+h)
    print("geometry",g,bounds(hwnd),d.user.GetForegroundWindow()==hwnd,flush=True)
    layer=d.Overlay()
    feed=None
    try:
        from PIL import Image
        layer.recordable(True)
        layer.show(Image.new("RGBA",(150,90),"red"),x+10,y+10)
        root.update()
        assert not d.clear_view(hwnd,area)
        feed=WindowFeed(hwnd,os.getpid(),area,g)
        colors=[]
        start=time.monotonic()
        while time.monotonic()-start<5:
            root.update()
            pic=feed.take()
            if pic:
                pixel=pic.getpixel((60,50))
                if not colors or pixel!=colors[-1]:
                    colors.append(pixel)
                    print(colors,flush=True)
                if len(colors)==2:break
                root.configure(bg="#407020")
            time.sleep(.03)
        assert colors==[(32,112,64),(64,112,32)],colors
        layer.recordable(False)
        Path("reports/v24-window.json").write_text(json.dumps(dict(desktop_blocked=True,window_pixels=colors,overlay="red",ev_recording_test=False)),encoding="utf8")
    finally:
        if feed:feed.close()
        layer.close()

if __name__=="__main__":
    root=tk.Tk()
    try:probe(root)
    finally:root.destroy()
