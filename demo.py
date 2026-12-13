"""Local test target. No interaction with game windows."""
import ctypes as c
import sys
import time
import tkinter as tk
import desktop as d

SAMPLES = ("Hold [E] to open the gate.", "You need 3 keys.", "")
AREA = (36, 102, 924, 302)


class Demo:
    def __init__(self, window):
        self.window = window
        window.title("字幕练习场 · 本地测试")
        window.geometry("960x400+100+120")
        window.configure(bg="#19263a")
        self.canvas = tk.Canvas(window, bg="#19263a", highlightthickness=0)
        self.canvas.pack(fill="both",expand=True)
        self.canvas.create_text(48,48,text="SIGNAL   /   练习场      ·      框选虚线内的对白区",
                                font=("Microsoft YaHei UI",-18,"bold"),anchor="w", fill="#99f1d0")
        self.canvas.create_rectangle(30,96,930,308,dash=(5,5),outline="#66849a")
        self.caption = self.canvas.create_text(56,134,text=SAMPLES[0],anchor="nw",
                          font=("Segoe UI",-30),fill="#ffffff",width=834)
        self.index = 0
        window.bind("<space>",self.advance)
        self.canvas.create_text(48,355,text="按空格切换　·　第一句 / 第二句 / 空白",
                               font=("Microsoft YaHei UI",-17),anchor="w",fill="#abc2d6")

    def advance(self, event=None):
        self.index = (self.index+1) % len(SAMPLES)
        self.set(SAMPLES[self.index])

    def set(self, text):
        self.canvas.itemconfigure(self.caption,text=text)
        self.window.update_idletasks()


def settle(window):
    for _ in range(5):
        window.update()
        d.dwm.DwmFlush()
        time.sleep(.035)


def probe():
    win = tk.Tk()
    demo = Demo(win)
    overlay = d.Overlay()
    try:
        win.attributes("-topmost", True)
        win.update()
        button = d.check(d.user.CreateWindowExW(0,"BUTTON","Click",0x50000003,
                     62,192,90,32,demo.canvas.winfo_id(),None,None,None))
        win.focus_force()
        target = d.handle(win)
        d.user.SetForegroundWindow(target)
        for _ in range(8):
            settle(win)
            if d.user.GetForegroundWindow() == target:
                break
        x,y,*_ = d.client(target)
        area = d.offset(AREA,x,y)
        front = d.user.GetForegroundWindow()
        assert d.clear_view(target,area,practice=True), (d.visible(target), front==target, area)
        before = d.capture(area)
        print("focus/foreground/area/target/parent/pixels",front==target, bool(front), area,
              d.client(target), (win.winfo_rootx(),win.winfo_rooty()), before.getextrema())
        assert before.convert("L").getextrema()[1] > 230
        img = d.panel("测试图层 · 点击穿透",26,85,650)
        overlay.show(img,x+56,y+188)
        settle(win)
        assert d.user.GetForegroundWindow() == front
        assert d.user.IsWindowVisible(overlay.hwnd)
        assert d.capture(area).tobytes() == before.tobytes(), "重复采集到图层"
        # Ask Windows which window receives the click, send only to our own canvas.
        point = d.w.POINT(x+85,y+211)
        hit = d.api(d.user,"WindowFromPoint",d.P,d.w.POINT)(point)
        assert hit == button, "命中目标不是测试按钮"
        send = d.api(d.user,"SendMessageW",d.w.LPARAM,d.P,d.I,d.w.WPARAM,d.w.LPARAM)
        assert send(hit,0xF0,0,0) == 0
        for msg in (0x201,0x202):
            send(hit,msg,int(msg==0x201),23|(19<<16))
        settle(win)
        assert send(hit,0xF0,0,0) == 1, "按钮没有收到点击"
        d.user.DestroyWindow(button)
        overlay.hide()
        previous = before
        for _ in range(2):
            demo.advance()
            settle(win)
            new = d.capture(area)
            assert new.tobytes() != previous.tobytes()
            previous = new
        assert previous.convert("L").getextrema()[1] < 100
        print("PASS: A/B/blank captured, overlay visible, no activation, clean recapture,"
              " native hit test + one checkbox click")
    finally:
        overlay.close()
        win.destroy()


if __name__ == "__main__":
    if "--probe" in sys.argv:
        probe()
    else:
        root = tk.Tk()
        Demo(root)
        root.mainloop()
