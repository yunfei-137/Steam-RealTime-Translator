"""Capture one HWND. No fallback to monitor capture or title search."""
import time
from PIL import Image
import desktop as d


def bounds(hwnd):
    rect=d.w.RECT()
    if d.dwm.DwmGetWindowAttribute(hwnd,9,d.c.byref(rect),d.c.sizeof(rect)):
        raise OSError("bounds")
    return rect.left,rect.top,rect.right,rect.bottom


def crop_rect(frame,client,area,size):
    x,y,w,h=client
    l,t,r,b=frame
    a,c,e,f=area
    if not (x<=a<e<=x+w and y<=c<f<=y+h):
        raise ValueError("outside client")
    if size==(w,h):
        l,t=x,y
    elif size!=(r-l,b-t) or not(l<=a and t<=c and r>=e and b>=f):
        raise ValueError("frame changed")
    return a-l,c-t,e-l,f-t


class WindowFeed:
    def __init__(self,hwnd,pid,area,client):
        self.key=hwnd,pid,area,client
        self.latest=None
        self.closed=False
        self.request=True
        self.copy_ms=0
        self.control=None
        if not hwnd or not pid or d.pid(hwnd)!=pid:
            raise RuntimeError("窗口已失效，请重新选择。")
        try:
            from windows_capture import WindowsCapture
            cap=WindowsCapture(window_hwnd=hwnd,cursor_capture=False,
                               minimum_update_interval=55)
            @cap.event
            def on_frame_arrived(frame,control):
                if self.closed:
                    control.stop()
                    return
                if not self.request or d.user.GetForegroundWindow()!=hwnd:
                    return
                try:
                    if d.pid(hwnd)!=pid or not d.visible(hwnd) or d.client(hwnd)!=client:
                        return
                    l,t,r,b=crop_rect(bounds(hwnd),client,area,(frame.width,frame.height))
                    start=time.perf_counter()
                    buf=frame.frame_buffer[t:b,l:r]
                    pic=Image.frombytes("RGB",(r-l,b-t),buf.tobytes(),"raw","BGRX")
                    if not self.closed and d.user.GetForegroundWindow()==hwnd:
                        self.copy_ms=(time.perf_counter()-start)*1000
                        self.latest=(time.monotonic(),pic)
                        self.request=False
                except (OSError,ValueError):
                    return
            @cap.event
            def on_closed():
                self.closed=True
                self.latest=None
            self.control=cap.start_free_threaded()
            self.started=time.monotonic()
        except Exception as exc:
            raise RuntimeError("窗口独立采集启动失败，请检查依赖或选择桌面安全模式。") from exc

    def take(self):
        item=self.latest
        if self.closed or time.monotonic()-(item[0] if item else self.started)>3:
            raise RuntimeError("窗口采集无新帧，已暂停。请检查显示模式后继续。")
        self.request=True
        return item[1] if item else None

    def close(self):
        self.closed=True
        self.latest=None
        control,self.control=self.control,None
        if control:
            try:
                control.stop()
            except RuntimeError:
                pass
