"""Overlay layout, selection and global pause shortcut."""
import ctypes as c
from queue import SimpleQueue
from threading import Thread
import tkinter as tk
import desktop as d


def intersects(a,b):
    return a[0]<b[2] and a[2]>b[0] and a[1]<b[3] and a[3]>b[1]


def layout(text, box, size, reserve, px, alpha):
    width,height = size
    left,top,right,bottom = box
    image = d.panel(text,px,alpha,min(width-16,max(380,width-left-6)))
    x = max(0,min(left-12,width-image.width-6))
    if bottom+10+image.height <= height:
        return image,x,bottom+10
    if top-10-image.height >= 0:
        return image,x,top-10-image.height
    if reserve and not intersects(box,reserve):
        l,t,r,b = reserve
        for font_size in range(px,13,-1):
            image = d.panel(text,font_size,alpha,r-l)
            if image.height <= b-t:
                return image,l,t
    raise RuntimeError("没有足够空间，请在原文外设置更大的备用区或缩小字号。")


class Selection(tk.Toplevel):
    def __init__(self, parent, hwnd, label, done):
        super().__init__(parent)
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost",True)
        self.attributes("-alpha",.51)
        x,y,self.width,self.height = d.client(hwnd)
        self.start = None
        self.done = done
        self.canvas = tk.Canvas(self,bg="#071426",highlightthickness=0,cursor="crosshair")
        self.canvas.pack(fill="both",expand=True)
        self.canvas.create_text(self.width//2,36,text=f"拖出{label}    /    Esc 取消",
                         fill="white",font=("Microsoft YaHei UI",-20,"bold"))
        self.box = self.canvas.create_rectangle(0,0,0,0,fill="#0a756e",outline="#acfff1",width=3)
        self.canvas.bind("<Button-1>",self.down)
        self.canvas.bind("<B1-Motion>",self.move)
        self.canvas.bind("<ButtonRelease-1>",self.release)
        self.bind("<Escape>",lambda e:self.finish(None))
        self.bind("<Button-3>",lambda e:self.finish(None))
        self.geometry(f"{self.width}x{self.height}+0+0")
        self.deiconify()
        self.update_idletasks()
        d.check(d.user.SetWindowPos(d.handle(self),-1,x,y,self.width,self.height,0x40))
        self.focus_force()

    def point(self,event):
        return max(0,min(event.x,self.width)),max(0,min(event.y,self.height))

    def down(self,event):
        self.start = self.point(event)
        self.move(event)

    def move(self,event):
        if self.start:
            self.canvas.coords(self.box,*self.start,*self.point(event))

    def release(self,event):
        if not self.start:
            return
        x,y = self.start
        u,v = self.point(event)
        self.finish((min(x,u),min(y,v),max(x,u),max(y,v)))

    def finish(self,rect):
        self.destroy()
        self.done(rect)


class Hotkey:
    """Register a single shortcut on its own message queue, without a keyboard hook."""
    def __init__(self):
        self.events = SimpleQueue()
        self.thread_id = None
        self.thread = Thread(target=self.listen,daemon=True)
        self.thread.start()

    def listen(self):
        user = d.user
        msg = d.w.MSG()
        # MOD_NOREPEAT | MOD_SHIFT | MOD_CONTROL, VK_F8
        if not user.RegisterHotKey(None,1,0x4006,0x77):
            self.events.put("busy")
            return
        self.thread_id = c.windll.kernel32.GetCurrentThreadId()
        try:
            while user.GetMessageW(c.byref(msg),None,0,0)>0:
                if msg.message == 0x312:
                    self.events.put("toggle")
        finally:
            user.UnregisterHotKey(None,1)

    def close(self):
        if self.thread_id:
            d.user.PostThreadMessageW(self.thread_id,0x12,0,0)
            self.thread.join(.25)
