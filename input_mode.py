"""Per-window input language requests. No simulated keys or system settings."""
import ctypes as c
from time import monotonic

import desktop as d

layout=d.api(d.user,"GetKeyboardLayout",d.P,d.D)
list_layouts=d.api(d.user,"GetKeyboardLayoutList",d.I,d.I,d.P)
post=d.api(d.user,"PostMessageW",d.I,d.P,d.D,d.P,d.P)


class Language:
    def valid(self,hwnd,pid):
        return bool(hwnd and d.pid(hwnd)==pid and d.user.IsWindow(hwnd))

    def current(self,hwnd):
        thread=d.user.GetWindowThreadProcessId(hwnd,None)
        return layout(thread) if thread else None

    def english(self):
        keys=(d.P*64)()
        n=list_layouts(len(keys),keys)
        return next((k for k in keys[:n] if k and k&0xffff==0x0409),None)

    def request(self,hwnd,key):
        # The window may decline. Always read back the thread's actual layout.
        return bool(post(hwnd,0x0050,None,key))


class LayoutGuard:
    def __init__(self,api=None):
        self.api=api or Language()
        self.target=None
        self.saved=self.applied=None
        self.confirmed=False
        self.message="输入辅助关闭"

    def release(self):
        if self.target and self.saved and self.applied:
            h,p=self.target
            if self.api.valid(h,p):
                current=self.api.current(h)
                # Account for an outstanding queued request; never undo a user override.
                if current==self.applied or (not self.confirmed and current==self.saved):
                    self.message="已请求还原游戏布局" if self.api.request(h,self.saved) else "请手动还原游戏输入布局"
        self.target=None
        self.applied=self.saved=None
        self.confirmed=False

    def tick(self,h,p,active,enabled):
        if not enabled or not active or self.target!=(h,p):
            self.release()
        if not enabled:
            self.message="输入辅助关闭"
            return
        if not active:
            return
        if not self.api.valid(h,p):
            self.release()
            return
        current=self.api.current(h)
        if self.target:
            if not self.applied:
                return
            if current==self.applied:
                self.confirmed=True
                self.message="英文布局已确认"
            elif self.confirmed or current!=self.saved:
                self.applied=None
                self.message="已保留手动切换"
            elif monotonic()-self.requested>.8:
                self.message="游戏未确认，请手动切到 ENG"
            return
        self.target=h,p
        key=self.api.english()
        if not current or not key:
            self.message="无可用英文布局，请手动切换"
        elif current==key:
            self.message="已是英文布局"
        elif self.api.request(h,key):
            self.saved,self.applied=current,key
            self.requested=monotonic()
            self.message="正在请求游戏英文布局"
        else:
            self.message="游戏拒绝切换，请手动切到 ENG"
