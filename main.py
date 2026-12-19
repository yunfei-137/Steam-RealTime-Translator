"""映词 — Windows dialogue overlay."""
import sys
import time
import tkinter as tk
from tkinter import ttk, messagebox

import desktop as d
from interface import Selection, Hotkey, layout, Layers
from pipeline import Pipeline
from diagnostics import Timeline
from input_mode import LayoutGuard
from window_mode import Borderless
from local_mt import backend

BG, INK, GREEN, MUTED = "#f1f5f5", "#172f39", "#08786b", "#506672"


class App:
    def __init__(self,root):
        self.root = root
        self.feed=None
        from ev_status import CaptureStatus
        self.ev_status=CaptureStatus()
        self.record_mode=tk.StringVar(value="只录游戏")
        self.overlay = d.Overlay()
        self.layers=Layers()
        self.mode=tk.StringVar(value="global")
        self.stats=tk.BooleanVar(value=False)
        self.hud_enabled=tk.BooleanVar(value=False)
        self.hud=None
        self.last_hud=0
        self.timeline=Timeline()
        self.check_mode=self.shot=self.viewer=None
        self.check_time=self.test_until=0
        self.last_stats=0
        self.capture_seconds=self.paint_seconds=0
        self.pipe = Pipeline()
        self.border=Borderless()
        self.language=LayoutGuard()
        self.english=tk.BooleanVar(value=False)
        self.hotkey=self.badge=self.freeze=self.snapshot=None
        self.badge_until=self.snapshot_until=0
        self.passive=False
        self.preset=tk.StringVar(value="Ctrl+F8")
        self.windows = {}
        self.identities = {}
        self.viewport = None
        self.target = self.process = self.region = self.reserve = self.size = None
        self.running = self.tracking = False
        self.practice = self.selector = self.rendered = None
        self.paint_count = 0
        self.next_frame = 0
        self.closed = False
        self.ui()
        root.update_idletasks()
        self.panel_excluded=bool(d.user.SetWindowDisplayAffinity(d.handle(root),0x11))
        self.refresh()
        self.status("请选择游戏窗口，或点「打开练习场」试用。")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.tick_id=root.after(35,self.tick)

    def ui(self):
        root = self.root
        root.title("映词 v4.0  ·  Steam实时翻译工具")
        root.configure(bg=BG)
        root.minsize(600,min(700,root.winfo_screenheight()-80))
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
        self.sidebar=tk.Frame(root,bg="white")
        root=tk.Frame(root,bg=BG)
        root.pack(side="left",fill="both",expand=True)
        title = row(root,"#15323d")
        label(title,"映词",27,"#f6faf9",True,side="left",padx=(23,12),pady=14)
        label(title,"游戏实时翻译   /   EN → 简中",15,"#c5d9dc",side="left")
        self.ready_label=label(title,"正在加载…",14,"#94e6cf",side="right",padx=22)
        footer=tk.Frame(root,bg=BG)
        footer.pack(side="bottom",fill="x")
        style.configure("TNotebook",background=BG,borderwidth=0)
        style.configure("TNotebook.Tab",padding=(20,9),font=("Microsoft YaHei UI",-15,"bold"))
        style.map("TNotebook.Tab",foreground=[("selected",GREEN)],background=[("selected","white")])
        tabs=ttk.Notebook(root)
        tabs.pack(fill="both",expand=True,padx=18,pady=(14,0))
        home=tk.Frame(tabs,bg="white")
        advanced=tk.Frame(tabs,bg="white")
        tabs.add(home,text="游戏翻译")
        tabs.add(advanced,text="窗口与快捷键")
        detail=tk.Frame(tabs,bg="white")
        tabs.add(detail,text="故障排查")
        card = row(home,"white")
        head = row(card,"white",padx=17,pady=(14,9))
        label(head,"01    选择窗口",17,bold=True,side="left")
        button(head,"打开练习场",self.open_practice).pack(side="right")
        choose = row(card,"white",padx=17,pady=(0,10))
        self.combo = ttk.Combobox(choose,state="readonly",width=43,
                                   font=("Microsoft YaHei UI",-15))
        self.combo.pack(side="left",fill="x",expand=True,padx=(0,9))
        self.combo.bind("<<ComboboxSelected>>",self.select)
        self.combo.bind("<MouseWheel>",lambda e:"break")
        button(choose,"刷新",self.refresh).pack(side="right")
        area = row(card,"white",padx=17,pady=(6,10))
        label(area,"02    翻译范围",17,bold=True,side="left")
        self.region_label=label(area,"整个游戏窗口",14,MUTED,side="right")
        modes=row(card,"white",padx=17,pady=(0,10))
        for value,name in (("global","自动识别整个窗口"),("manual","只翻译框选区域")):
            tk.Radiobutton(modes,text=name,variable=self.mode,value=value,command=self.select,
                bg="white",fg=INK,activebackground="white",selectcolor="#d2eee6",
                cursor="hand2").pack(side="left",padx=(0,16))
        self.area_hint=label(modes,"含对白、选项和物品",13,MUTED,side="right")
        self.picks=picks = row(card,"white",padx=17,pady=(0,15))
        picks.pack_forget()
        self.pick_btn = button(picks,"框选 / 重选对白",self.pick)
        self.pick_btn.pack(side="left",fill="x",expand=True)
        self.reserve_btn = button(picks,"译文放不下时显示在这里",lambda:self.pick(True))
        self.reserve_btn.pack(side="left",fill="x",expand=True,padx=(10,0))
        label(advanced,"游戏窗口",17,bold=True,padx=18,pady=14,anchor="w",fill="x")
        tools=row(advanced,"white",padx=18)
        modebar=row(advanced,"white",padx=18,pady=16)
        self.window_btn=button(tools,"铺满屏幕",self.switch_window)
        self.window_btn.pack(side="left")
        tk.Checkbutton(tools,text="游戏在前台时请求切到英文键盘",variable=self.english,
                       activebackground="white",bg="white",fg=INK).pack(side="left",padx=(7,3))
        label(modebar,"快捷键",14,MUTED,side="left",padx=(4,4))
        choice=ttk.Combobox(modebar,state="readonly",width=9,textvariable=self.preset,
                            values=("Ctrl+F8","Ctrl+F5","Alt+F8","Alt+F5","关闭"))
        choice.bind("<MouseWheel>",lambda event:"break")
        choice.pack(side="left")
        button(modebar,"恢复默认快捷键",lambda:self.preset.set("Ctrl+F8")).pack(side="right")
        label(advanced,"游戏可能拒绝切换。需要中文聊天时请关闭此项。",14,MUTED,padx=18,anchor="w",fill="x")
        self.compat=tk.BooleanVar(value=False)
        tk.Checkbutton(advanced,text="改用桌面采集（仅在窗口采集失败时使用）",variable=self.compat,
                       command=self.change_source,bg="white",fg=INK).pack(anchor="w",padx=18,pady=(20,4))
        label(advanced,"请保持游戏无遮挡。桌面采集会排除中文录制。",14,MUTED,padx=18,anchor="w",fill="x")
        capturebar=row(home,"white",padx=17,pady=(0,4))
        label(capturebar,"03    录屏内容",17,INK,True,side="left")
        self.capture_buttons=[]
        for mode,caption in (("只录游戏","只录游戏"),("录入双语","允许录入中文")):
            radio=tk.Radiobutton(capturebar,text=caption,value=mode,variable=self.record_mode,
                            command=self.switch_capture,bg="white",fg=INK,activebackground="white")
            radio.pack(side="left",padx=10)
            self.capture_buttons.append(radio)
        self.capture_hint=label(home,"",13,MUTED,padx=18,anchor="w",fill="x")
        self.capture_help()
        look = row(home,"white")
        line = row(look,"white",padx=17,pady=(7,5))
        self.px,self.alpha = tk.IntVar(value=26),tk.IntVar(value=78)
        for name,var,low,high in (("字号",self.px,16,44),("背景不透明度 %",self.alpha,25,95)):
            label(line,name,14,MUTED,side="left")
            tk.Scale(line,from_=low,to=high,variable=var,orient="horizontal",
                     highlightthickness=0,bg="white",fg=INK,troughcolor="#cde2df",
                     activebackground=GREEN,bd=0,length=135,sliderlength=16,width=10,
                     command=self.preview).pack(side="left",expand=True)
        self.sample = tk.Label(look,bg="#364759",anchor="w",padx=12)
        self.sample.pack(fill="x",padx=17,pady=(0,14))
        tk.Label(self.sample,text="预览",bg="#364759",fg="#d2e6e9",
                 font=("Microsoft YaHei UI",-13)).place(relx=1,x=-12,y=8,anchor="ne")
        self.preview()
        actions = row(footer,padx=18,pady=(16,8))
        self.start_btn = button(actions,"开始翻译",self.toggle,True)
        self.start_btn.pack(side="left",fill="x",expand=True)
        label(detail,"看不到中文？先试显示，再检查当前画面。",16,INK,True,padx=18,pady=16,anchor="w",fill="x")
        checks=row(detail,"white",padx=18,pady=8)
        self.check_button=button(checks,"检查当前画面",self.check_click)
        self.check_button.pack(side="left")
        button(checks,"试显示中文字幕",lambda:self.probe("test")).pack(side="left",padx=8)
        button(checks,"复制诊断摘要",self.copy_report).pack(side="left")
        for caption,var,action in (("查看运行详情",self.stats,self.diagnostics),
                                   ("在游戏里显示运行状态",self.hud_enabled,None)):
            tk.Checkbutton(detail,text=caption,variable=var,command=action,bg="white",fg=INK).pack(anchor="w",padx=18,pady=6)
        label(detail,"诊断摘要不含窗口标题、游戏台词或截图。",14,MUTED,padx=18,anchor="w",fill="x")
        self.status_text = label(footer,"",14,GREEN,True,fill="x",padx=18,pady=(3,4))
        self.status_text.configure(wraplength=555,justify="left")
        self.key_label=label(footer,"",
                             13,MUTED,fill="x",padx=18,pady=(0,16))
        self.key_hint()
        self.preset.trace_add("write",self.key_hint)
        label(self.sidebar,"实时诊断",20,bold=True,anchor="w",padx=16,pady=(20,6))
        self.info=label(self.sidebar,"",14,INK,fill="x",padx=16)
        self.info.configure(justify="left",width=36,anchor="nw")
        self.notice=label(self.sidebar,"仅本机内存 · 报告不含截图与原文",13,MUTED,
                          anchor="w",padx=16,pady=(8,14))

    def diagnostics(self):
        if self.stats.get():
            if not self.sidebar.winfo_manager():
                self.sidebar.pack(side="left",fill="both")
            self.info.configure(text=self.ev_status.describe(self.record_mode.get())+"\n"+self.language.message+"\n"+
                self.timeline.report(self.pipe,self.layer_count(),time.perf_counter(),5))
        else:
            self.sidebar.pack_forget()

    def layer_count(self):
        return len(self.layers.windows)+int(self.overlay.shown and self.check_mode!="test")

    def copy_report(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.ev_status.describe(self.record_mode.get())+"\n"+self.timeline.report(self.pipe,self.layer_count(),time.perf_counter(),480))
        self.status("已复制状态和计数，不含截图、窗口标题或游戏文字。")

    def preview(self,*args):
        from PIL import Image,ImageTk
        from PIL import ImageDraw,ImageFont
        back = Image.new("RGBA",(460,88),"#364759")
        draw=ImageDraw.Draw(back)
        try:
            font=ImageFont.truetype("segoeui.ttf",16)
        except OSError:
            font=ImageFont.load_default()
        draw.text((16,4),"Hold [E] to open the gate.",font=font,fill="white")
        card = d.panel("按住 [E] 打开大门。", self.px.get(),self.alpha.get(),460)
        back.alpha_composite(card,(8,max(23,88-card.height)))
        self.preview_image=ImageTk.PhotoImage(back)
        self.sample.configure(image=self.preview_image)

    def status(self,text):
        if hasattr(self,"start_btn"):
            ready=self.valid() and (self.pipe.global_mode or self.region)
            self.start_btn.configure(state="normal" if ready or self.running else "disabled")
        if self.status_text["text"] != text:
            self.status_text.configure(text=text)

    def refresh(self):
        self.windows = d.windows()
        if self.practice and self.practice.window.winfo_exists():
            self.windows["字幕练习场 · 本地测试"] = d.handle(self.practice.window)
        self.combo["values"]=tuple(self.windows)
        self.identities={k:d.pid(v) for k,v in self.windows.items()}
        key=next((k for k,v in self.windows.items() if v==self.target),None)
        if key and d.pid(self.target)==self.process:
            self.combo.set(key)
        else:
            self.combo.set("请选择已打开的游戏窗口")
            self.select()

    def select(self,*args):
        self.pause()
        self.target=self.windows.get(self.combo.get())
        self.process=self.identities.get(self.combo.get())
        self.clear_snapshot()
        self.window_label()
        self.viewport=None
        self.timeline=Timeline()
        self.close_viewer()
        self.paint_count=0
        self.size=self.region=self.reserve=None
        self.region_label.configure(text="尚未框选")
        self.reserve_btn.configure(text="译文放不下时显示在这里")
        self.pipe.walking="walkingdead101.exe" in self.combo.get().lower()
        self.pipe.global_mode=self.mode.get()=="global"
        self.area_hint.configure(text="含对白、选项和物品" if self.pipe.global_mode else "框外内容不会翻译")
        self.pipe.new_session()
        if self.pipe.global_mode:
            self.picks.pack_forget()
            self.start_btn.configure(text="开始翻译")
            self.region_label.configure(text="整个游戏窗口")
            self.status("点击开始后切回游戏，自动翻译对白、选项和菜单。")
        else:
            self.picks.pack(fill="x",padx=17,pady=(0,15))
            self.start_btn.configure(text="开始翻译")
            self.status("点「框选 / 重选对白」，按住鼠标左键拖出文字区域。")

    def open_practice(self):
        from demo import Demo, AREA
        from practice import Playground
        cls=Playground if self.mode.get()=="global" else Demo
        if self.practice and not isinstance(self.practice,cls) and self.practice.window.winfo_exists():
            self.practice.window.destroy()
        if not self.practice or not self.practice.window.winfo_exists():
            window = tk.Toplevel(self.root)
            self.practice = cls(window)
            window.update_idletasks()
        self.practice.window.deiconify()
        if cls is Demo:
            self.practice.set("Hold [E] to open the gate.")
        else:
            self.practice.index=0
            self.practice.changed=-1
            self.practice.paint()
        self.practice.index=0
        self.practice.window.update_idletasks()
        self.refresh()
        self.combo.set("字幕练习场 · 本地测试")
        self.select()
        self.size=d.client(self.target)[2:]
        self.root.lift()
        if cls is Demo:
            self.assign(AREA,False)
            self.status("练习区已预选。点「开始翻译」后，在练习窗口按空格换句。")
        else:
            self.status("点「开始翻译」。练习窗中按空格换布局，按 1–4 换选项。")

    def valid(self):
        return self.target and d.user.IsWindow(self.target) and d.pid(self.target)==self.process

    def pick(self,reserve=False):
        if not self.valid() or not d.visible(self.target):
            self.status("请先恢复游戏窗口，点击刷新并选择游戏。")
            return
        if reserve and not self.region:
            self.status("请先框选对白，再选备用区。")
            return
        resume=self.running and not self.check_mode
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
            if resume and self.region and self.valid():
                self.toggle()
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
        self.reserve_btn.configure(text="译文放不下时显示在这里")
        self.pause("窗口大小已改变，请重新框选对白。")

    def window_label(self):
        self.window_btn.configure(text="还原窗口" if self.border.matches(self.target,self.process)
                                  else "铺满屏幕")

    def switch_window(self):
        if self.selector or not self.valid():
            self.status("请先选择已打开的游戏窗口。")
            return
        resume=self.running and not self.check_mode
        self.pause()
        try:
            if self.border.matches(self.target,self.process):
                if not self.border.restore(self.target,self.process):
                    raise RuntimeError("窗口已失效，请重新选择。")
                msg="已还原原始窗口。"
            else:
                if d.user.IsIconic(self.target):
                    d.user.ShowWindow(self.target,9)
                _,_,w,h=self.border.enable(self.target,self.process)
                msg=f"已按比例调整为 {w} × {h}。可随时点「还原窗口」。"
            self.region=self.reserve=self.size=None
            if self.mode.get()=="global":
                self.start_btn.configure(text="开始翻译")
                if resume:
                    self.toggle()  # revalidate the selected process and acquire a fresh client area
                else:
                    self.status(msg+" 点开始翻译。")
            else:
                self.region_label.configure(text="请重新框选")
                self.reserve_btn.configure(text="译文放不下时显示在这里")
                self.status(msg+" 请重新框选。")
        except RuntimeError as exc:
            self.status(str(exc))
        except (OSError,ValueError):
            self.status("无法调整游戏窗口。请先切为普通窗口，确认映词和游戏权限一致。")
        finally:
            self.window_label()

    def key_hint(self,*args):
        self.stop_keys()
        self.busy_keys=set()
        preset=self.preset.get()
        if preset=="关闭":
            hint="快捷键已关闭，可用面板按钮操作"
        else:
            mod,num=preset.split("+F")
            hint=f"游戏前台   {preset} 暂停/继续    {mod}+F{int(num)+1} 试显    {mod}+F{int(num)+2} 单帧"
        self.key_label.configure(text=hint)

    def stop_keys(self):
        if self.hotkey:
            self.hotkey.close()
            self.hotkey=None

    def actions(self):
        front=bool(self.valid() and d.user.GetForegroundWindow()==self.target
                   and not self.selector and d.visible(self.target))
        assist=self.english.get() and self.process!=d.os.getpid()
        self.language.tick(self.target,self.process,front and self.running and not self.check_mode,assist)
        if not front or self.preset.get()=="关闭" or self.passive:
            self.stop_keys()
            return
        if not self.hotkey:
            self.hotkey=Hotkey(self.preset.get())
        while not self.hotkey.events.empty():
            kind,name=self.hotkey.events.get()
            if kind=="busy":
                self.busy_keys.add({"toggle":"暂停","test":"试显","probe":"单帧"}[name])
                self.key_label.configure(text="、".join(sorted(self.busy_keys))+" 快捷键被占用。请改选组合或使用按钮。")
            elif self.check_mode:
                if name=="toggle":
                    self.pause()
            elif name=="toggle":
                self.toggle()
            elif self.running and self.tracking:
                if name=="test":
                    self.badge_until=time.perf_counter()+3
                elif self.freeze is None:
                    self.freeze="request"

    def inspect_live(self,now,area):
        if self.badge_until>now:
            if not self.badge:
                self.badge=d.Overlay()
            l,t,r,b=area
            if not self.badge.shown and r-l>=250 and b-t>80:
                img=d.panel("试显 · 中英对照",20,78,246)
                self.badge.show(img,(l+r-img.width)//2,t+12)
        elif self.badge:
            self.badge.hide()
        p=self.pipe
        if self.freeze=="pending" and (now>self.freeze_until or p.black_since is not None or (
                p.ocr_started is None and p.batch is None and
                all(t.settled() for t in p.live().values() if t.reading))):
            self.freeze=None
            results=[(t.reading,t.shown()[1] if t.shown() else None) for t in p.live().values()
                     if t.reading and t.missing is None]
            if p.last is not None and p.ocr_started is None:
                self.snapshot=(p.last.copy(),results)
                self.snapshot_until=now+60
                self.check_button.configure(text="查看上次检查")

    def clear_snapshot(self):
        self.snapshot=None
        self.check_button.configure(text="检查当前画面")

    def check_click(self):
        if self.snapshot:
            from inspection import show_frame
            frame,results=self.snapshot
            self.clear_snapshot()
            show_frame(self,frame,results)
        else:
            self.probe("probe")

    def toggle(self):
        if self.selector:
            return
        if self.running:
            self.pause()
        elif self.pipe.failed:
            self.status(self.pipe.failed)
        elif not self.valid():
            self.status("请先从下拉列表选择目标窗口。")
        elif not self.pipe.global_mode and not self.region:
            self.status("请先框选对白。")
        else:
            self.close_viewer()
            self.running=True
            self.timeline.change("wait",time.perf_counter())
            self.start_btn.configure(text="暂停翻译")
            if d.user.IsIconic(self.target):
                d.user.ShowWindow(self.target,9)
            d.user.SetForegroundWindow(self.target)
            if self.process!=d.os.getpid() and self.root.state()=="normal":
                self.root.iconify()
            self.status("等待游戏窗口到前台…")

    def hide(self):
        if self.hud:
            self.hud.hide()
        if self.badge:
            self.badge.hide()
        self.overlay.hide()
        self.layers.clear()
        self.rendered=None

    def change_source(self):
        self.record_mode.set("桌面安全模式" if self.compat.get() else "只录游戏")
        self.switch_capture()

    def capture_help(self):
        mode=self.record_mode.get()
        desktop=mode=="桌面安全模式"
        self.compat.set(desktop)
        for radio in self.capture_buttons:
            radio.configure(state="disabled" if desktop else "normal")
        self.capture_hint.configure(text={
            "只录游戏":"自己仍能看到中文。映词会请求录屏软件排除译文。",
            "录入双语":"请在 EV 录制游戏所在屏幕区域，回看 10 秒短片确认中文。",
            "桌面安全模式":"桌面采集只录游戏。请在「窗口与快捷键」中切回窗口采集。"
        }[mode])

    def switch_capture(self):
        self.capture_help()
        self.ev_status.last=None
        self.pause("设置已更改，请确认后继续翻译。")
        self.clear_snapshot()
        self.layers.close()
        self.layers=Layers()
        record=self.record_mode.get()=="录入双语"
        try:
            self.overlay.recordable(record)
            self.layers.record=record
        except OSError:
            self.overlay.close()
            self.overlay=d.Overlay()
            self.record_mode.set("只录游戏")
            self.capture_help()
            self.status("切换失败，已恢复排除录屏。")

    def stop_feed(self):
        if getattr(self,"feed",None):
            self.feed.close()
            self.feed=None

    def suspend(self):
        self.stop_feed()
        self.freeze=None
        self.badge_until=0
        self.hide()
        if self.tracking:
            self.tracking=False
            self.pipe.reset()
            self.next_frame=0

    def pause(self,why="已暂停。点继续翻译，或在游戏中使用已设置的快捷键。"):
        if self.check_mode:
            self.root.deiconify()
        self.shot=self.check_mode=None
        self.test_until=0
        self.running=False
        self.language.release()
        self.timeline.change("pause",time.perf_counter())
        self.suspend()
        self.start_btn.configure(text="继续翻译" if self.region or self.pipe.global_mode and self.valid() else "开始翻译")
        self.status(why)

    def close_viewer(self):
        if self.viewer:
            self.viewer.destroy()
            self.viewer=None

    def probe(self,kind):
        if self.running:
            self.pause()
        self.toggle()
        if self.running:
            self.check_mode=kind
            self.check_time=time.perf_counter()+2
            self.test_until=0
            self.timeline.change(kind,time.perf_counter())
            self.status("请在两秒内切回游戏。检查结束将返回面板并暂停翻译。")

    def finish_check(self,message,results=None):
        frame=self.shot
        self.pause(message)
        self.timeline.change("done",time.perf_counter())
        self.root.deiconify()
        self.root.lift()
        if results is not None:
            from inspection import show_frame
            show_frame(self,frame,results)

    def blocked(self,code,message):
        self.suspend()
        now=time.perf_counter()
        self.timeline.change(code,now)
        self.status(message)
        if self.check_mode and (self.shot is not None or self.test_until or now>self.check_time+6):
            self.finish_check("检查已取消。"+message)

    def run_test(self,now,area):
        if now<self.check_time:
            return
        if not self.test_until:
            l,t,r,b=area
            if r-l<260 or b-t<80:
                self.finish_check("窗口太小，请放大后再测。")
                return
            img=d.panel("蒙版测试 · 中文示例",20,80,r-l-6)
            self.overlay.show(img,(l+r-img.width)//2,t+12)
            self.test_until=now+3
        elif now>=self.test_until:
            self.finish_check("测试结束。若未看到中文示例，请用窗口化模式再试。")

    def single_result(self,now):
        p=self.pipe
        if self.shot is None:
            return
        if p.black_since is not None:
            self.finish_check("这一帧为黑屏，请切换窗口化后重试。",[])
        elif p.ocr_started is None and p.batch is None and all(
                tr.settled() for tr in p.live().values() if tr.reading):
            results=[(tr.reading,tr.shown()[1] if tr.shown() else None) for tr in p.live().values() if tr.reading]
            self.timeline.last_good=self.timeline.describe(p,0,now)
            self.finish_check(f"单帧识别 {len(results)} 块。预览仅在本机保留，已暂停。",results)
        elif now>self.check_time+20:
            self.finish_check("诊断超时，请缩小区域后再试。")

    def live_status(self,now,area):
        p=self.pipe
        n=self.layer_count()
        total=len(p.outputs())
        if p.black_since is not None:
            code,msg="black","游戏画面为黑屏，请切换窗口化模式。"
        elif any(t.failed for t in p.live().values()):
            code,msg="failed","部分译文未通过检查，已保留英文。请点检查当前画面。"
        elif n<total:
            code,msg="layout",f"已译 {total} 条，仅放下 {n} 条。请减小字号。"
        elif n:
            code,msg="live",f"已绘制 {n} 条译文。看不到时请点「试显示中文字幕」。"
        elif p.batch is not None:
            code,msg="translate","已识别英文，正在本机翻译。"
        elif p.waiting_signs:
            code,msg="sign","等待招牌完整，其他区域继续翻译。"
        elif p.blocks:
            code,msg="stable","已读到英文，正在确认文字是否稳定。"
        elif p.last is None or not p.returned:
            code,msg="ocr","已采集画面，正在识别英文。"
        elif p.filtered:
            code,msg="filtered","只读到数字或短标记。若有对白请点「检查当前画面」。"
        else:
            code,msg="empty","画面已采集，未读到英文。有字幕时请点「检查当前画面」。"
        count=sum(bool(t.output) for tr in p.live().values() if tr.parts and not tr.output for t in tr.parts)
        if code=="live" and count:
            msg=f"已完成 {count} 句，下一句识别中。"
        if code in ("stable","translate","live") and p.flow.joined:
            msg="已接上前一屏未完的对白。" if code=="live" else "正在接上一屏的对白。"
        elif code=="layout":
            msg="译文等待位置，试试缩小字号或手动框选。"
        self.timeline.change(code,now)
        self.status(msg)
        if p.black_since is None and p.last_frame is not None:
            self.timeline.last_good=self.timeline.describe(p,n,now)
        from inspection import show_hud
        try:
            show_hud(self,area,now)
        except OSError:
            self.hud_enabled.set(False)
            if self.hud:
                self.hud.hide()
            self.status("状态条不可用，已关闭。可在「实时诊断」查看记录。")

    def track(self,now):
        if not self.valid():
            self.pause("目标窗口已关闭，请点击刷新重新选择。")
            self.timeline.change("invalid",now)
            return
        if not d.visible(self.target):
            self.blocked("hidden","游戏已隐藏或最小化。恢复游戏窗口后自动继续。")
            return
        x,y,width,height = geometry = d.client(self.target)
        if self.pipe.global_mode:
            area=d.game_area(self.target,geometry)
            if not area:
                self.blocked("outside","游戏在屏幕外，请将游戏移回显示器。")
                return
            region=d.offset(area,-x,-y)
            if region!=self.region or (width,height)!=self.size:
                if self.shot is not None or self.test_until:
                    self.finish_check("检查时游戏尺寸发生变化，请重试。")
                    return
                if self.tracking:
                    self.timeline.change("reset",now)
                self.suspend()
                self.size=width,height
                self.region=region
        elif (width,height)!=self.size:
            self.invalidate()
            return
        area=d.offset(self.region,x,y)
        self.viewport=area
        l,t,r,b=area
        mode="无边框" if self.border.matches(self.target,self.process) else "可见区"
        self.timeline.area=f"{mode} {r-l}×{b-t}"
        exceptions=self.layers.handles()|{self.overlay.hwnd}
        if self.hud:
            exceptions.add(self.hud.hwnd)
        if self.badge:
            exceptions.add(self.badge.hwnd)
        isolated=hasattr(self,"record_mode") and self.record_mode.get()!="桌面安全模式"
        if isolated:
            self.timeline.area+=" · 窗口隔离 · "+self.record_mode.get()+"（待回看）"
        else:
            self.timeline.area+=" · 桌面安全"
        if not getattr(self,"panel_excluded",True):
            self.timeline.area+=" · 面板未排除，请最小化"
        def available():
            if not isolated:
                return self.valid() and d.clear_view(self.target,area,exceptions)
            return (self.valid() and d.user.GetForegroundWindow()==self.target
                    and d.visible(self.target) and d.visible_area(area,d.screens())==area
                    and not d.covered_by(self.target,area,d.handle(self.root)))
        if not available():
            if d.user.GetForegroundWindow()!=self.target:
                self.blocked("wait","已暂停采集。请用 Alt + Tab 切回游戏，前台时自动继续。")
            elif d.visible_area(area,d.screens())!=area:
                self.blocked("outside","选区超出屏幕，请移动窗口或重新框选。")
            elif d.covered_by(self.target,area,d.handle(self.root)):
                self.blocked("tool","面板挡住游戏。请收起映词并切回游戏。")
            elif d.covering_layer(self.target,area,exceptions):
                self.blocked("full_cover","整个区域被覆盖。请收起悬浮层，或将游戏切为窗口化再点「铺满屏幕」。")
            else:
                self.blocked("covered","有窗口遮挡采集区。请收起悬浮窗或改用手动框选。")
            return
        if self.check_mode=="test":
            self.run_test(now,area)
            return
        if self.check_mode and now<self.check_time:
            return
        if not self.tracking and not self.check_mode:
            self.timeline.change("capture",now)
        self.tracking=True
        p=self.pipe
        # A desktop read can cost another 50 ms. Render a completed translation
        # before starting that read, then service the due capture on the next tick.
        ready_text=p.batch is not None and not p.translate.results.empty()
        if (self.shot is None and self.freeze!="pending" and now>=self.next_frame
                and p.ocr_started is None and not ready_text):
            self.next_frame=now+p.sample_interval()
            before=time.perf_counter()
            if isolated:
                from window_feed import WindowFeed
                key=self.target,self.process,area,geometry
                if self.feed is None or self.feed.key!=key:
                    self.stop_feed()
                    self.feed=WindowFeed(*key)
                pixels=self.feed.take()
                if pixels is None:
                    self.status("正在连接游戏窗口…")
                    return
            else:
                pixels=d.capture(area)
            if not p.global_mode or not p.rgb:
                pixels=pixels.convert("L")
            duration=time.perf_counter()-before
            self.capture_seconds+=duration
            self.timeline.capture_ms=self.feed.copy_ms if isolated else duration*1000
            if not available() or d.client(self.target)!=geometry:
                self.blocked("moved","窗口变化，已丢弃本帧。保持游戏在前台即可继续。")
                return
            if self.check_mode=="probe":
                self.shot=pixels.convert("L")
            now=time.perf_counter()
            if self.freeze=="request":
                self.freeze="pending"
                self.freeze_until=now+2
                p.recheck=True
            p.frame(pixels,now)
            if p.black_since is None:
                self.timeline.frames.append(now)
        p.pump(now)
        if self.check_mode=="probe":
            self.single_result(now)
            return
        before=time.perf_counter()
        last_count=self.paint_count
        if p.global_mode:
            l,t,r,b=area
            self.paint_count+=self.layers.update(p.outputs(),p.reserved(),(r-l,b-t),(l,t),
                                                self.px.get(),self.alpha.get())
        elif not p.dialogue.shown():
            self.hide()
        else:
            state=p.dialogue
            from quality24 import clean
            row,caption=state.shown()
            caption=clean(row.text,caption)
            if not caption:
                self.hide()
                return
            box=d.offset(state.reading.box,*self.region[:2])
            key=(caption,box,x,y,self.px.get(),self.alpha.get())
            if self.rendered!=key:
                img,left,top=layout(caption,box,self.size,self.reserve,*key[-2:])
                self.overlay.show(img,x+left,y+top)
                self.rendered=key
                self.paint_count+=1
        duration=time.perf_counter()-before
        self.paint_seconds+=duration
        if last_count!=self.paint_count:
            if hasattr(self,"ev_status"):
                self.ev_status.inspect(self.record_mode.get(),self.layers,self.overlay)
            self.timeline.paint_ms=duration*1000
        self.live_status(now,area)
        self.inspect_live(now,area)

    def tick(self):
        self.tick_id=None
        if self.closed:
            return
        try:
            if self.stats.get() and time.perf_counter()-self.last_stats>.5:
                self.last_stats=time.perf_counter()
                self.diagnostics()
            self.actions()
            if self.snapshot and time.perf_counter()>=self.snapshot_until:
                self.clear_snapshot()
            if self.pipe.ready:
                status="●  "+("离线引擎就绪" if backend.status=="标准离线" else backend.label())
                if self.ready_label["text"]!=status:
                    self.ready_label.configure(text=status)
            if not self.running or not self.pipe.ready:
                self.pipe.pump()
                if self.pipe.failed:
                    self.ready_label.configure(text="加载失败")
                    self.status(self.pipe.failed)
            else:
                self.track(time.perf_counter())
        except RuntimeError as error:
            if self.passive:
                print("runtime",str(error)[:90],type(error.__cause__).__name__,flush=True)
            self.pause(str(error))
            self.timeline.change("error",time.perf_counter())
        except (OSError,ValueError,tk.TclError) as exc:
            if self.passive:
                import traceback
                print(type(exc).__name__,getattr(exc,"winerror",None),[(f.name,f.lineno) for f in traceback.extract_tb(exc.__traceback__)],flush=True)
            self.pause("无法采集或绘制。请切回窗口化模式并重新框选。")
            self.timeline.change("error",time.perf_counter())
        finally:
            if not self.closed:
                self.tick_id=self.root.after(self.poll_interval(),self.tick)

    def poll_interval(self):
        if not self.running or not self.tracking:
            return 32
        if self.pipe.ocr_started is None and self.shot is None and self.freeze!="pending":
            due=max(1,round(1000*(self.next_frame-time.perf_counter())))
            return min(10 if self.pipe.batch is not None else 24,due)
        return 10

    def close(self):
        if self.closed:
            return
        self.closed=True
        self.stop_feed()
        if getattr(self,"tick_id",None):
            self.root.after_cancel(self.tick_id)
            self.tick_id=None
        self.language.release()
        try:
            self.border.close()
        except (RuntimeError,OSError,ValueError):
            messagebox.showwarning("还原未完成","已保留恢复信息。重新打开映词，选择原窗口并点还原窗口。")
        self.snapshot=self.shot=None
        if self.badge:
            self.badge.close()
        self.close_viewer()
        if self.hud:
            self.hud.close()
        self.layers.close()
        self.overlay.close()
        self.stop_keys()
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
