"""Opt-in framed window -> fitted client. Never change display mode or z-order."""
import ctypes as c
from ctypes import wintypes as w
import json
from pathlib import Path

import desktop as d

FRAME = 0x00C40000  # WS_CAPTION | WS_THICKFRAME
NO_ACTIVATE_FRAME = 0x04 | 0x10 | 0x20 | 0x200  # no z/owner change, apply cached style
get_style=d.api(d.user,"GetWindowLongW",d.I,d.P,d.I)
set_style=d.api(d.user,"SetWindowLongW",d.I,d.P,d.I,d.I)
get_position=d.api(d.user,"GetWindowPlacement",d.I,d.P,d.P)
set_position=d.api(d.user,"SetWindowPlacement",d.I,d.P,d.P)
monitor_from=d.api(d.user,"MonitorFromWindow",d.P,d.P,d.D)
monitor_info=d.api(d.user,"GetMonitorInfoW",d.I,d.P,d.P)
process_times=d.api(d.kernel,"GetProcessTimes",d.I,d.P,d.P,d.P,d.P,d.P)


class Placement(c.Structure):
    _fields_=[("length",d.D),("flags",d.D),("show",d.D),
              ("minimum",w.POINT),("maximum",w.POINT),("normal",w.RECT)]


class Monitor(c.Structure):
    _fields_=[("length",d.D),("screen",w.RECT),("work",w.RECT),("flags",d.D)]


def fit(size,screen):
    width,height=size
    l,t,r,b=screen
    if min(width,height,r-l,b-t)<=0:
        raise ValueError("empty area")
    scale=min((r-l)/width,(b-t)/height)
    x,y=round(width*scale),round(height*scale)
    return (l+r-x)//2,(t+b-y)//2,x,y


def birth(pid):
    handle=d.check(d.kernel.OpenProcess(0x1000,False,pid))
    try:
        times=[c.c_uint64() for _ in range(4)]
        d.check(process_times(handle,*(c.byref(v) for v in times)))
        return times[0].value
    finally:
        d.kernel.CloseHandle(handle)


def style(hwnd,frame):
    original=get_style(hwnd,-16)
    d.check(original)
    c.set_last_error(0)
    old=set_style(hwnd,-16,(original & ~FRAME)|(frame & FRAME))
    if not old and c.get_last_error():
        raise c.WinError(c.get_last_error())


class Windows:
    def matches(self,state):
        hwnd=state["hwnd"]
        return (bool(d.user.IsWindow(hwnd)) and d.pid(hwnd)==state["pid"]
                and birth(state["pid"])==state["born"])

    def screen(self,hwnd):
        m=Monitor()
        m.length=c.sizeof(m)
        d.check(monitor_info(d.check(monitor_from(hwnd,2)),c.byref(m)))
        r=m.screen
        return r.left,r.top,r.right,r.bottom

    def snapshot(self,hwnd,pid):
        if not d.visible(hwnd) or pid!=d.pid(hwnd):
            raise RuntimeError("请先恢复游戏，切到窗口化，再选择无边框。")
        if pid==d.os.getpid():
            raise RuntimeError("请先选择外部游戏窗口。")
        frame=get_style(hwnd,-16)&FRAME
        geom=d.client(hwnd)
        left,top,right,bottom=self.screen(hwnd)
        popup=bool(get_style(hwnd,-16)&0x80000000)
        if not frame or (popup and geom==(left,top,right-left,bottom-top)):
            raise RuntimeError("目标已无边框。若全屏看不到译文，请先在游戏设置中关闭全屏。")
        pos=Placement()
        pos.length=c.sizeof(pos)
        d.check(get_position(hwnd,c.byref(pos)))
        r=pos.normal
        if pos.show not in (1,3):
            raise RuntimeError("请先把游戏恢复到普通窗口。")
        fields=[pos.flags,pos.show,pos.minimum.x,pos.minimum.y,pos.maximum.x,pos.maximum.y,
                r.left,r.top,r.right,r.bottom]
        return dict(hwnd=hwnd,pid=pid,born=birth(pid),frame=frame,placement=fields,
                    size=list(d.client(hwnd)[2:]))

    def apply(self,state,rect):
        hwnd=state["hwnd"]
        if state["placement"][1]==3:
            d.user.ShowWindow(hwnd,9)
        style(hwnd,0)
        d.check(d.user.SetWindowPos(hwnd,None,*rect,NO_ACTIVATE_FRAME))
        if any(abs(x-y)>2 for x,y in zip(d.client(hwnd),rect)):
            raise RuntimeError("游戏拒绝调整客户区。请优先使用游戏自带的无边框设置。")

    def restore(self,state):
        hwnd=state["hwnd"]
        flags,show,x,y,a,b,l,t,r,z=state["placement"]
        if show not in (1,3) or r<=l or z<=t:
            raise ValueError("invalid placement")
        pos=Placement(c.sizeof(Placement),flags & 2,show,w.POINT(x,y),w.POINT(a,b),w.RECT(l,t,r,z))
        style(hwnd,state["frame"])
        d.check(d.user.SetWindowPos(hwnd,None,0,0,0,0,NO_ACTIVATE_FRAME|3))
        d.check(set_position(hwnd,c.byref(pos)))
        if (get_style(hwnd,-16)&FRAME)!=state["frame"]:
            raise RuntimeError("未能恢复原边框，请重试还原。")


class Borderless:
    def __init__(self,path=None,api=None):
        self.api=api or Windows()
        self.path=path or Path(__file__).resolve().parent/".local"/"window-restore.json"
        self.saved=None
        self.owned=False
        if self.path.exists():
            try:
                data=json.loads(self.path.read_text("ascii"))
                values=[data[k] for k in ("hwnd","pid","born","frame")]
                if (len(data["placement"])==10 and all(type(x) is int for x in values+data["placement"])
                        and data["frame"] and data["frame"] & ~FRAME == 0
                        and self.api.matches(data)):
                    self.saved=data
            except (ValueError,TypeError,KeyError,OSError,OverflowError):
                # Malformed or stale state is never applied to a new window.
                pass

    def matches(self,hwnd,pid):
        return bool(self.saved and (hwnd,pid)==(self.saved["hwnd"],self.saved["pid"]))

    def enable(self,hwnd,pid):
        if self.saved and self.api.matches(self.saved):
            raise RuntimeError("另一个窗口尚未还原。请选回原窗口并点击还原。")
        state=self.api.snapshot(hwnd,pid)
        rect=fit(state["size"],self.api.screen(hwnd))
        if not self.api.matches(state):
            raise RuntimeError("窗口身份变化，请重新选择游戏。")
        self.path.parent.mkdir(exist_ok=True)
        tmp=self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state),encoding="ascii")
        tmp.replace(self.path)
        self.saved=state
        self.owned=True
        try:
            self.api.apply(state,rect)
        except Exception:
            self.restore(hwnd,pid)
            raise
        return rect

    def restore(self,hwnd,pid):
        if not self.matches(hwnd,pid):
            return False
        valid=self.api.matches(self.saved)
        if valid:
            self.api.restore(self.saved)
        self.saved=None
        self.owned=False
        self.path.unlink(missing_ok=True)
        return valid

    def close(self):
        if self.saved and self.owned:
            self.restore(self.saved["hwnd"],self.saved["pid"])
