"""Win32 desktop primitives. Rectangles use exclusive right/bottom edges."""
import ctypes as c
from ctypes import wintypes as w
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
import os

from PIL import Image, ImageDraw, ImageFont

user = c.WinDLL("user32", use_last_error=True)
gdi = c.WinDLL("gdi32", use_last_error=True)
dwm = c.windll.dwmapi
user.SetProcessDpiAwarenessContext(c.c_void_p(-4))
P, I, D = c.c_void_p, c.c_int, w.DWORD


def api(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = args, result
    return fn


enumproc = c.WINFUNCTYPE(w.BOOL, P, w.LPARAM)
api(user, "EnumWindows", I, enumproc, w.LPARAM)
api(user, "GetWindowThreadProcessId", D, P, P)
api(user, "GetAncestor", P, P, I)
api(user, "GetForegroundWindow", P)
api(user, "SetForegroundWindow", I, P)
api(user, "GetWindow", P, P, I)
api(user, "GetClientRect", I, P, P)
api(user, "GetWindowRect", I, P, P)
api(user, "ClientToScreen", I, P, P)
api(user, "GetWindowTextW", I, P, w.LPWSTR, I)
api(user, "GetDC", P, P)
api(user, "ReleaseDC", I, P, P)
api(user, "CreateWindowExW", P, D, w.LPCWSTR, w.LPCWSTR, D, I,I,I,I, P,P,P,P)
api(user, "SetWindowDisplayAffinity", I, P, D)
api(user, "UpdateLayeredWindow", I, P,P,P,P,P,P,D,P,D)
api(user, "SetWindowPos", I, P,P,I,I,I,I,I)
api(user, "ShowWindow", I, P,I)
for name in ("DestroyWindow", "IsWindow", "IsWindowVisible", "IsIconic"):
    api(user, name, I, P)
api(gdi, "CreateCompatibleDC", P, P)
api(gdi, "CreateDIBSection", P, P,P,D,P,P,D)
api(gdi, "SelectObject", P, P,P)
api(gdi, "DeleteObject", I, P)
api(gdi, "DeleteDC", I, P)
api(gdi, "BitBlt", I, P,I,I,I,I,P,I,I,D)
api(dwm, "DwmGetWindowAttribute", I, P,D,P,D)


def check(value):
    if not value:
        raise c.WinError(c.get_last_error())
    return value


def handle(tk_window):
    return user.GetAncestor(tk_window.winfo_id(), 2)


def pid(hwnd):
    n = D()
    user.GetWindowThreadProcessId(hwnd, c.byref(n))
    return n.value


def visible(hwnd):
    if not user.IsWindowVisible(hwnd) or user.IsIconic(hwnd):
        return False
    cloaked = D()
    dwm.DwmGetWindowAttribute(hwnd, 14, c.byref(cloaked), 4)
    return not cloaked.value


def windows():
    result = {}

    @enumproc
    def visit(hwnd, _):
        if (visible(hwnd) or user.IsIconic(hwnd)) and pid(hwnd) != os.getpid():
            buf = c.create_unicode_buffer(512)
            if user.GetWindowTextW(hwnd, buf, len(buf)) and buf.value != "Program Manager":
                result[f"{buf.value}  ·  {hwnd:X}"] = hwnd
        return True

    user.EnumWindows(visit, 0)
    return result


def client(hwnd):
    r, pt = w.RECT(), w.POINT()
    check(user.GetClientRect(hwnd, c.byref(r)))
    check(user.ClientToScreen(hwnd, c.byref(pt)))
    return pt.x, pt.y, r.right, r.bottom


def offset(rect, x, y):
    l,t,r,b = rect
    return l+x, t+y, r+x, b+y


def clear_view(hwnd, area, overlay=None, *, practice=False):
    """Reject off-screen areas and any overlapping top-level windows above the target."""
    # An automated practice window can be started from a background terminal.
    if not visible(hwnd) or (user.GetForegroundWindow() != hwnd and
                             not (practice and pid(hwnd) == os.getpid())):
        return False
    l,t,r,b = area
    x,y,sx,sy = [user.GetSystemMetrics(i) for i in (76,77,78,79)]
    if not (x <= l < r <= x+sx and y <= t < b <= y+sy):
        return False
    current = hwnd
    for _ in range(500):
        current = user.GetWindow(current, 3)  # GW_HWNDPREV
        if not current:
            return True
        if (current in overlay if isinstance(overlay,set) else current==overlay) or not visible(current):
            continue
        z = w.RECT()
        if user.GetWindowRect(current, c.byref(z)):
            if z.right > l and z.bottom > t and z.left < r and z.top < b:
                return False
    return False


@contextmanager
def surface(width, height):
    # A top-down 32-bit DIB contains only the requested pixels.
    dc = check(user.GetDC(None))
    mem = bmp = old = None
    try:
        mem = check(gdi.CreateCompatibleDC(dc))
        header = (I*10)(40, width, -height, (32 << 16) | 1)
        bits = P()
        bmp = check(gdi.CreateDIBSection(dc, header, 0, c.byref(bits), None, 0))
        old = check(gdi.SelectObject(mem, bmp))
        yield dc, mem, bits
    finally:
        if old:
            gdi.SelectObject(mem, old)
        if bmp:
            gdi.DeleteObject(bmp)
        if mem:
            gdi.DeleteDC(mem)
        user.ReleaseDC(None, dc)


def capture(area):
    l,t,r,b = area
    width,height = r-l,b-t
    with surface(width,height) as (dc, mem, bits):
        check(gdi.BitBlt(mem,0,0,width,height,dc,l,t,0x00CC0020))
        gdi.GdiFlush()
        return Image.frombytes("RGB",(width,height),c.string_at(bits,width*height*4),"raw","BGRX")


@lru_cache(maxsize=12)
def font(px):
    return ImageFont.truetype(str(Path(os.environ["WINDIR"]) / "Fonts/msyhbd.ttc"), px)


def panel(text, px, opacity, width):
    face = font(px)
    lines, line, length = [], "", 0
    for ch in text:
        n = face.getlength(ch)
        if line and length+n > width-28:
            lines.append(line)
            line, length = "", 0
        line += ch
        length += n
    lines.append(line)
    step = round(px*1.45)
    size = min(width,round(max(map(face.getlength,lines)))+28), 16+len(lines)*step
    image = Image.new("RGBA",size)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0,0,size[0]-1,size[1]-1),radius=9,fill=(9,17,29,round(opacity*2.55)))
    for i,line in enumerate(lines):
        draw.text((14,8+i*step+step//2),line,font=face,fill="#fff6db",anchor="lm")
    return image


class Overlay:
    """Independent layered window with per-pixel alpha and no activation."""
    def __init__(self):
        styles = 0x80000 | 0x20 | 0x08000000 | 0x80 | 0x8
        self.hwnd = check(user.CreateWindowExW(styles,"STATIC","",0x80000000,
                                                0,0,1,1,None,None,None,None))
        self.shown = False
        try:
            check(user.SetWindowDisplayAffinity(self.hwnd,0x11))
        except OSError:
            self.close()
            raise

    def show(self, image, x, y):
        width,height = image.size
        with surface(width,height) as (dc, mem, bits):
            data = image.convert("RGBa").tobytes("raw","BGRa")
            c.memmove(bits,data,len(data))
            blend = (c.c_ubyte*4)(0,0,255,1)
            check(user.UpdateLayeredWindow(self.hwnd,dc,c.byref(w.POINT(x,y)),
                    c.byref(w.SIZE(width,height)),mem,c.byref(w.POINT()),0,blend,2))
        if not self.shown:
            check(user.SetWindowPos(self.hwnd,-1,x,y,width,height,0x10|0x40))
        self.shown = True

    def hide(self):
        if self.shown:
            user.ShowWindow(self.hwnd,0)
            self.shown = False

    def close(self):
        user.DestroyWindow(self.hwnd)
        self.shown = False
