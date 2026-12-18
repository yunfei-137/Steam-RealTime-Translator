"""Read-only diagnostics. Never change display affinity or record pixels."""
import ctypes as c
import desktop as d

_get=d.api(d.user,"GetWindowDisplayAffinity",d.I,d.P,c.POINTER(d.D))

def read(layer):
    flag=d.D()
    if not _get(layer.hwnd,c.byref(flag)):
        return None
    return flag.value

class CaptureStatus:
    def __init__(self):
        self.last=None
        self.errors=0

    def inspect(self,mode,layers,manual):
        visible=[win for win in [manual,*layers.windows.values()] if win.shown]
        if not visible:
            return
        flags=[read(win) for win in visible]
        expected=0 if mode=="录入双语" else 17
        matched=flags.count(expected)
        self.last=(mode,matched,len(flags))
        self.errors+=int(matched!=len(flags))

    def describe(self,mode):
        if not self.last or self.last[0]!=mode:
            return f"EV · {mode} · 等待译层"
        _,ok,n=self.last
        if ok!=n:
            return f"EV · {mode} · 权限异常 {n-ok}/{n}，请停录检查"
        action="允许捕获" if mode=="录入双语" else "排除捕获"
        return f"EV · 最近 {n} 层{action} · 成片需回看"
