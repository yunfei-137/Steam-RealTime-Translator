"""Test only our own practice window in a background session.

Real Windows OCR, translation, UI and layered windows. Use PrintWindow for the
synthetic fixture alone, with no screen copy. Does not verify foreground gating.
"""
import ctypes as c
from unittest.mock import patch
import tkinter as tk
from PIL import Image
import desktop as d
from main import App
import check_global


def check():
    root=tk.Tk()
    app=App(root)
    try:
        root.update()
        app.open_practice()
        win=app.practice.window
        target=d.handle(win)

        def visible(hwnd,rect,exclude=None):
            return (hwnd==target==app.target==d.handle(win) and
                    d.pid(hwnd)==d.os.getpid() and d.visible(hwnd))

        def render(rect):
            if not visible(target,rect):
                raise RuntimeError("仅能使用本进程练习场")
            x,y,w,h=d.client(target)
            with d.surface(w,h) as (_,mem,bits):
                fn=d.api(d.user,"PrintWindow",d.I,d.P,d.P,d.I)
                d.check(fn(target,mem,3))
                d.gdi.GdiFlush()
                im=Image.frombytes("RGB",(w,h),c.string_at(bits,w*h*4),"raw","BGRX")
                return im.crop(d.offset(rect,-x,-y))

        with patch.object(d,"clear_view",visible),patch.object(d,"capture",render):
            check_global.run(app,fixture=True)
    finally:
        app.close()


if __name__=="__main__":
    check()
