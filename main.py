"""映词 — Windows dialogue overlay."""
import sys
import time
import tkinter as tk
from tkinter import ttk, messagebox

import desktop as d
from interface import Selection, Hotkey, layout
from pipeline import Pipeline

BG, INK, GREEN, MUTED = "#f1f5f5", "#172f39", "#08786b", "#506672"


class App:
    def __init__(self,root):
        self.root = root
        self.overlay = d.Overlay()
        self.pipe = Pipeline()
        self.hotkey = Hotkey()
        self.windows = {}
        self.target = self.process = self.region = self.reserve = self.size = None
        self.running = self.tracking = False
        self.practice = self.selector = self.rendered = None
        self.paint_count = 0
        self.next_frame = 0
        self.closed = False
        self.ui()
        self.refresh()
        self.status("请选择游戏窗口，或点「打开练习场」试用。")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(35,self.tick)

    def ui(self):
        root = self.root
        root.title("映词  ·  游戏双语字幕")
        root.configure(bg=BG)
        root.resizable(False,False)
        root.option_add("*Font", "{Microsoft YaHei UI} -15")
        root.option_add("*TCombobox*Listbox.font", "{Microsoft YaHei UI} -15")
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TCombobox",fieldbackground="white",padding=7,
                        bordercolor="#c5d1d2",arrowsize=14)
        style.map("TCombobox",fieldbackground=[("readonly","white")])
        def row(parent,bg=BG,**kw):
            f=tk.Frame(parent,bg=bg)
            f.pack(fill="x",**kw)
            return f
        def label(parent,text,px=15,colour=INK,bold=False,**kw):
            item = tk.Label(parent,text=text,bg=parent["bg"],fg=colour,anchor="w",
                            font=("Microsoft YaHei UI",-px,"bold" if bold else "normal"))
            item.pack(**kw)
            return item
        def button(parent,text,command,primary=False):
            return tk.Button(parent,text=text,command=command,relief="flat",bd=0,
                bg=GREEN if primary else "#e1eceb",fg="white" if primary else INK,
                activebackground="#095e57" if primary else "#ccdfdc",
                activeforeground="white" if primary else INK,
                cursor="hand2",padx=16,pady=8)
        title = row(root,"#15323d")
        label(title,"映词",27,"#f6faf9",True,side="left",padx=(23,12),pady=14)
        label(title,"游戏双语字幕   /   EN → 简中",15,"#c5d9dc",side="left")
        self.ready_label=label(title,"正在加载…",14,"#94e6cf",side="right",padx=22)
        card = row(root,"white",padx=18,pady=(16,0))
        head = row(card,"white",padx=17,pady=(14,9))
        label(head,"01    选择窗口",17,bold=True,side="left")
        button(head,"打开练习场",self.open_practice).pack(side="right")
        choose = row(card,"white",padx=17,pady=(0,10))
        self.combo = ttk.Combobox(choose,state="readonly",width=43,
                                   font=("Microsoft YaHei UI",-15))
        self.combo.pack(side="left",fill="x",expand=True,padx=(0,9))
        self.combo.bind("<<ComboboxSelected>>",self.select)
        button(choose,"刷新",self.refresh).pack(side="right")
        area = row(card,"white",padx=17,pady=(6,10))
        label(area,"02    框选对白",17,bold=True,side="left")
        self.region_label=label(area,"尚未框选",14,MUTED,side="right")
        picks = row(card,"white",padx=17,pady=(0,15))
        self.pick_btn = button(picks,"框选 / 重选对白",self.pick)
        self.pick_btn.pack(side="left",fill="x",expand=True)
        self.reserve_btn = button(picks,"设置备用字幕区（可选）",lambda:self.pick(True))
        self.reserve_btn.pack(side="left",fill="x",expand=True,padx=(10,0))
        look = row(root,"white",padx=18,pady=(12,0))
        line = row(look,"white",padx=17,pady=(9,5))
        self.px,self.alpha = tk.IntVar(value=26),tk.IntVar(value=78)
        for name,var,low,high in (("字号",self.px,16,44),("底色浓度 %",self.alpha,25,95)):
            label(line,name,14,MUTED,side="left")
            tk.Scale(line,from_=low,to=high,variable=var,orient="horizontal",
                     highlightthickness=0,bg="white",fg=INK,troughcolor="#cde2df",
                     activebackground=GREEN,bd=0,length=152,sliderlength=16,width=10,
                     command=self.preview).pack(side="left",expand=True)
        self.sample = tk.Label(look,bg="#364759",anchor="w",padx=12)
        self.sample.pack(fill="x",padx=17,pady=(0,14))
        self.preview()
        actions = row(root,padx=18,pady=(16,8))
        self.start_btn = button(actions,"开始翻译",self.toggle,True)
        self.start_btn.pack(side="left",fill="x",expand=True)
        button(actions,"退出",self.close).pack(side="right",padx=(10,0))
        self.status_text = label(root,"",14,INK,fill="x",padx=18,pady=(3,4))
        self.status_text.configure(wraplength=510,justify="left")
        self.key_label=label(root,"Ctrl + Shift + F8   暂停 / 继续     ·     切出游戏自动隐藏",
                             13,MUTED,fill="x",padx=18,pady=(0,16))

    def preview(self,*args):
        from PIL import Image,ImageTk
        back = Image.new("RGBA",(460,84),"#364759")
        card = d.panel("按住 [E] 打开大门。", self.px.get(),self.alpha.get(),460)
        back.alpha_composite(card,(0,(84-card.height)//2))
        self.preview_image=ImageTk.PhotoImage(back)
        self.sample.configure(image=self.preview_image)

    def status(self,text):
        if self.status_text["text"] != text:
            self.status_text.configure(text=text)

    def refresh(self):
        self.windows = d.windows()
        if self.practice and self.practice.window.winfo_exists():
            self.windows["字幕练习场 · 本地测试"] = d.handle(self.practice.window)
        self.combo["values"]=tuple(self.windows)
        key=next((k for k,v in self.windows.items() if v==self.target),None)
        if key and d.pid(self.target)==self.process:
            self.combo.set(key)
        else:
            self.combo.set("请选择已打开的游戏窗口")
            self.select()

    def select(self,*args):
        self.pause()
        self.target=self.windows.get(self.combo.get())
        self.process=d.pid(self.target) if self.target else None
        self.size=self.region=self.reserve=None
        self.region_label.configure(text="尚未框选")
        self.reserve_btn.configure(text="设置备用字幕区（可选）")
        self.status("点「框选 / 重选对白」，按住鼠标左键拖出文字区域。")

    def open_practice(self):
        from demo import Demo, AREA
        if not self.practice or not self.practice.window.winfo_exists():
            window = tk.Toplevel(self.root)
            self.practice = Demo(window)
            window.update_idletasks()
        self.practice.window.deiconify()
        self.practice.set("Hold [E] to open the gate.")
        self.practice.index=0
        self.practice.window.update_idletasks()
        self.refresh()
        self.combo.set("字幕练习场 · 本地测试")
        self.select()
        self.size=d.client(self.target)[2:]
        self.assign(AREA,False)
        self.root.lift()
        self.status("练习区已预选。点「开始翻译」后，在练习窗口按空格换句。")

    def valid(self):
        return self.target and d.user.IsWindow(self.target) and d.pid(self.target)==self.process

    def pick(self,reserve=False):
        if not self.valid() or not d.visible(self.target):
            self.status("请先恢复游戏窗口，点击刷新并选择游戏。")
            return
        if reserve and not self.region:
            self.status("请先框选对白，再选备用区。")
            return
        self.pause()
        geometry = d.client(self.target)
        if self.size and self.size!=geometry[2:]:
            self.invalidate()
            if reserve:
                return
        self.size=geometry[2:]
        self.root.withdraw()
        d.user.SetForegroundWindow(self.target)
        def done(area):
            self.selector=None
            self.root.deiconify()
            self.root.lift()
            if not self.valid() or d.client(self.target)!=geometry:
                self.invalidate()
            elif area is not None:
                self.assign(area,reserve)
            else:
                self.status("已取消框选。")
        try:
            self.selector=Selection(self.root,self.target,"备用字幕区" if reserve else "对白区",done)
        except (OSError,tk.TclError):
            self.root.deiconify()
            self.status("无法打开选区，请使用窗口化模式后重试。")

    def assign(self,rect,reserve):
        l,t,r,b = rect
        if r-l<100 or b-t<32 or not (0<=l<r<=self.size[0] and 0<=t<b<=self.size[1]):
            self.status("选区过小或超出窗口，请重新框选（至少 100 × 32）。")
            return
        if reserve:
            self.reserve=rect
            self.reserve_btn.configure(text=f"备用区  {r-l} × {b-t}  ·  重选")
        else:
            self.region=rect
            self.region_label.configure(text=f"已选  {r-l} × {b-t} 像素")
        self.status("准备就绪，点击开始翻译。")

    def invalidate(self):
        self.region=self.reserve=self.size=None
        self.region_label.configure(text="需要重选")
        self.reserve_btn.configure(text="设置备用字幕区（可选）")
        self.pause("窗口大小已改变，请重新框选对白。")

    def toggle(self):
        if self.selector:
            return
        if self.running:
            self.pause()
        elif self.pipe.failed:
            self.status(self.pipe.failed)
        elif not self.valid() or not self.region:
            self.status("请先选择窗口并框选对白。")
        else:
            self.running=True
            self.start_btn.configure(text="暂停翻译")
            d.user.SetForegroundWindow(self.target)
            self.status("等待游戏窗口到前台…")

    def hide(self):
        self.overlay.hide()
        self.rendered=None

    def suspend(self):
        self.hide()
        if self.tracking:
            self.tracking=False
            self.pipe.reset()
            self.next_frame=0

    def pause(self,why="已暂停。点击继续翻译，或按 Ctrl + Shift + F8。"):
        self.running=False
        self.suspend()
        self.start_btn.configure(text="继续翻译" if self.region else "开始翻译")
        self.status(why)

    def track(self,now):
        if not self.valid():
            self.pause("目标窗口已关闭，请点击刷新重新选择。")
            return
        if not d.visible(self.target):
            self.suspend()
            self.status("已隐藏，等待游戏恢复。")
            return
        x,y,width,height = geometry = d.client(self.target)
        if (width,height)!=self.size:
            self.invalidate()
            return
        area=d.offset(self.region,x,y)
        def available():
            return d.clear_view(self.target,area,self.overlay.hwnd)
        if not available():
            self.suspend()
            self.status("请点击游戏窗口或用 Alt + Tab 切回游戏，前台时自动翻译。" if
                        d.user.GetForegroundWindow()!=self.target else
                        "选区被遮挡或超出屏幕。请移开挡住对白的窗口。")
            return
        self.tracking=True
        if now>=self.next_frame:
            self.next_frame=now+.12
            pixels=d.capture(area).convert("L")
            if not available() or d.client(self.target)!=geometry:
                self.suspend()
                return
            self.pipe.frame(pixels,now)
        self.pipe.pump(now)
        state=self.pipe.dialogue
        if not state.output:
            self.hide()
            self.status("选区为黑屏，请检查窗口模式。" if self.pipe.black_since is not None else
                        "正在翻译…" if state.reading else "正在识别，等待清晰的英文对白。")
            return
        box=d.offset(state.reading.box,*self.region[:2])
        key=(state.output,box,x,y,self.px.get(),self.alpha.get())
        if self.rendered!=key and self.pipe.ocr_started is None:
            img,left,top=layout(state.output,box,self.size,self.reserve,*key[-2:])
            self.overlay.show(img,x+left,y+top)
            self.rendered=key
            self.paint_count+=1
        self.status("正在翻译，切出游戏会自动隐藏。")

    def tick(self):
        if self.closed:
            return
        try:
            while not self.hotkey.events.empty():
                if self.hotkey.events.get()=="toggle":
                    self.toggle()
                else:
                    self.key_label.configure(text="快捷键被占用，请使用窗口内的暂停按钮。")
            if self.pipe.ready:
                if self.ready_label["text"]!="●  本地离线":
                    self.ready_label.configure(text="●  本地离线")
            if not self.running or not self.pipe.ready:
                self.pipe.pump()
                if self.pipe.failed:
                    self.ready_label.configure(text="加载失败")
                    self.status(self.pipe.failed)
            else:
                self.track(time.perf_counter())
        except RuntimeError as error:
            self.pause(str(error))
        except (OSError,ValueError,tk.TclError):
            self.pause("无法采集或绘制。请切回窗口化模式并重新框选。")
        finally:
            if not self.closed:
                self.root.after(32,self.tick)

    def close(self):
        if self.closed:
            return
        self.closed=True
        self.overlay.close()
        self.hotkey.close()
        self.pipe.close()
        self.root.destroy()


def main():
    started=time.perf_counter()
    root=tk.Tk()
    try:
        app=App(root)
    except OSError as error:
        root.withdraw()
        if "--check" in sys.argv:
            raise
        messagebox.showerror("无法启动",f"请检查 Windows 版本和桌面显示环境。\n{error}")
        root.destroy()
        return
    if "--check" in sys.argv:
        from verify import run
        try:
            run(app,started)
        finally:
            app.close()
        print("PASS: closed")
    else:
        root.mainloop()


if __name__=="__main__":
    main()
