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


kernel = c.WinDLL("kernel32", use_last_error=True)
api(kernel,"OpenProcess",P,D,I,D)
api(kernel,"QueryFullProcessImageNameW",I,P,D,w.LPWSTR,P)
api(kernel,"CloseHandle",I,P)
api(user,"GetClassNameW",I,P,w.LPWSTR,I)
monitor_proc = c.WINFUNCTYPE(I,P,P,c.POINTER(w.RECT),w.LPARAM)
api(user,"EnumDisplayMonitors",I,P,P,monitor_proc,w.LPARAM)


def process_name(process):
    handle = kernel.OpenProcess(0x1000,False,process)
    if handle:
        try:
            path, size = c.create_unicode_buffer(1024), D(1024)
            if kernel.QueryFullProcessImageNameW(handle,0,path,c.byref(size)):
                return Path(path.value).name
        finally:
            kernel.CloseHandle(handle)
    return "进程未知"


def selectable(title,minimized,geometry):
    return bool(title.strip() and title.casefold() not in
                {"program manager","dwm notification window","default ime","msctfime ui"}
                and (minimized or min(geometry[2:])>0))


def windows():
    result = {}

    @enumproc
    def visit(hwnd, _):
        if (visible(hwnd) or user.IsIconic(hwnd)) and pid(hwnd) != os.getpid():
            buf = c.create_unicode_buffer(512)
            if user.GetWindowTextW(hwnd, buf, len(buf)):
                try:
                    rect = client(hwnd)
                except OSError:
                    return True
                minimized = user.IsIconic(hwnd)
                if selectable(buf.value,minimized,rect):
                    size = "已最小化" if minimized else f"{rect[2]}×{rect[3]}"
                    exe = process_name(pid(hwnd))
                    result[f"{buf.value[:40]}  ·  {exe}  ·  {size}  ·  {hwnd:X}"] = hwnd
        return True

    user.EnumWindows(visit, 0)
    return dict(sorted(result.items(),key=lambda it:(
        "walkingdead" not in it[0].lower() and "telltale games" not in it[0].lower(),
        "已最小化" in it[0])))


def screens():
    rects=[]
    @monitor_proc
    def collect(mon, dc, ptr, data):
        r=ptr.contents
        rects.append((r.left,r.top,r.right,r.bottom))
        return True
    check(user.EnumDisplayMonitors(None,None,collect,0))
    return rects


def visible_area(area, monitors):
    """Clip in physical screen coordinates, avoid holes between monitors."""
    l,t,r,b=area
    parts=[(max(l,x),max(t,y),min(r,a),min(b,z)) for x,y,a,z in monitors
           if x<r and y<b and a>l and z>t]
    if not parts or r<=l or b<=t:
        return None
    def pixels(rect):
        x,y,a,z=rect
        return (a-x)*(z-y)
    left,top,right,bottom=zip(*parts)
    union=min(left),min(top),max(right),max(bottom)
    return union if pixels(union)==sum(map(pixels,parts)) else max(parts,key=pixels)


def game_area(hwnd,geometry):
    x,y,wid,ht=geometry
    area=visible_area((x,y,x+wid,y+ht),screens())
    if not area:
        return None
    # A visible taskbar may cover the bottom of a full-size windowed game.
    # Trim that edge only. Other overlapping windows still block capture.
    l,t,r,b=area
    for win in higher(hwnd):
        name=c.create_unicode_buffer(64)
        user.GetClassNameW(win,name,len(name))
        if name.value not in ("Shell_TrayWnd","Shell_SecondaryTrayWnd"):
            continue
        z=w.RECT()
        if visible(win) and user.GetWindowRect(win,c.byref(z)):
            if z.left<=l and z.right>=r:
                if z.top<=t<z.bottom: t=z.bottom
                if z.top<b<=z.bottom: b=z.top
            elif z.top<=t and z.bottom>=b:
                if z.left<=l<z.right: l=z.right
                if z.left<r<=z.right: r=z.left
    return (l,t,r,b) if r>l and b>t else None


def higher(hwnd):
    current=hwnd
    for _ in range(500):
        current=user.GetWindow(current,3)
        if not current:
            return
        yield current
    raise RuntimeError("窗口层级变化，请切回游戏重试。")


def client(hwnd):
    r, pt = w.RECT(), w.POINT()
    check(user.GetClientRect(hwnd, c.byref(r)))
    check(user.ClientToScreen(hwnd, c.byref(pt)))
    return pt.x, pt.y, r.right, r.bottom


def offset(rect, x, y):
    l,t,r,b = rect
    return l+x, t+y, r+x, b+y


def covered_by(hwnd,area,other):
    if not visible(other):
        return False
    l,t,r,b=area
    rect=w.RECT()
    return (user.GetWindowRect(other,c.byref(rect)) and rect.right>l and rect.bottom>t
            and rect.left<r and rect.top<b and other in higher(hwnd))


def covering_layer(hwnd,area,ignore):
    """Describe a full-area occlusion without exposing another app's title."""
    l,t,r,b=area
    for win in higher(hwnd):
        if win in ignore or not visible(win):
            continue
        z=w.RECT()
        if (user.GetWindowRect(win,c.byref(z)) and z.left<=l and z.top<=t
                and z.right>=r and z.bottom>=b):
            return True
    return False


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
    for current in higher(hwnd):
        if (current in overlay if isinstance(overlay,set) else current==overlay) or not visible(current):
            continue
        z = w.RECT()
        if user.GetWindowRect(current, c.byref(z)):
            if z.right > l and z.bottom > t and z.left < r and z.top < b:
                return False
    return True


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
            split=len(line)
            if ch in "，。！？；：、…）”’》" and split>1:
                split-=1
            elif ch.isascii() and ch.isalpha() and line[-1].isascii():
                while split>0 and line[split-1].isascii() and line[split-1].isalpha():
                    split-=1
                if split<1 or face.getlength(line[split:]+ch)>width-28:
                    split=len(line)
            # Keep a short clause intact when the last pause is near the edge.
            if ch not in "，。！？；：、…）”’》" and not ch.isascii():
                pause=max((line.rfind(mark) for mark in "，。！？；：、"),default=-1)+1
                if 0<pause<split and pause>=.68*len(line) and face.getlength(line[pause:]+ch)<=width-28:
                    split=pause
            lines.append(line[:split])
            line=line[split:]
            length=face.getlength(line)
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

    def recordable(self,enabled):
        check(user.SetWindowDisplayAffinity(self.hwnd,0 if enabled else 0x11))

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
