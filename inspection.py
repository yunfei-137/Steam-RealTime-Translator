"""Ephemeral diagnostics UI. No capture, disk output or access to other windows."""
import tkinter as tk
from PIL import ImageTk
import desktop as d
from interface import intersects


def show_frame(app,frame,results):
    app.close_viewer()
    popup=app.viewer=tk.Toplevel(app.root)
    popup.title("单帧诊断 · 仅本机预览")
    popup.update_idletasks()
    if not d.user.SetWindowDisplayAffinity(d.handle(popup),0x11):
        app.close_viewer()
        app.status("无法保护诊断窗口，已取消显示单帧。")
        return
    popup.configure(bg="white")
    popup.protocol("WM_DELETE_WINDOW",app.close_viewer)
    popup.bind("<Escape>",lambda e:app.close_viewer())
    width,height=frame.size
    frame.thumbnail((min(850,popup.winfo_screenwidth()-100),
                     max(150,popup.winfo_screenheight()-370)))
    sx,sy=frame.width/width,frame.height/height
    canvas=tk.Canvas(popup,width=frame.width,height=frame.height,highlightthickness=0)
    canvas.pack()
    canvas.photo=ImageTk.PhotoImage(frame)
    canvas.create_image(0,0,image=canvas.photo,anchor="nw")
    text=tk.Text(popup,width=75,height=8,wrap="word",bg="white",fg="#15323d",
                 relief="flat",font=("Microsoft YaHei UI",-15),padx=12,pady=8)
    text.pack(fill="both",expand=True)
    for n,(reading,output) in enumerate(results,1):
        l,t,r,b=reading.box
        canvas.create_rectangle(l*sx,t*sy,r*sx,b*sy,outline="#4ffff2",width=2)
        canvas.create_text(l*sx,max(10,t*sy-10),text=str(n),fill="#4ffff2",anchor="w")
        text.insert("end",f"{n:02}    {reading.text}\n        {output or '未获得译文'}\n")
    if not results:
        text.insert("end","这一帧没有有效英文。请核对画面、字幕开关和窗口模式。")
    text.configure(state="disabled")
    tk.Button(popup,text="关闭并清除预览   ·   主面板点继续可恢复翻译",
              command=app.close_viewer,bg="#08786b",fg="white",relief="flat",pady=9).pack(fill="x")
    popup.lift()


def show_hud(app,area,now):
    if not app.hud_enabled.get() or app.check_mode or not app.pipe.global_mode:
        if app.hud:
            app.hud.hide()
        return
    l,t,r,b=area
    width,height=r-l,b-t
    if not app.hud:
        app.hud=d.Overlay()
    obstacles=list(app.pipe.reserved())
    for (img,x,y),_,_ in app.layers.previous.values():
        obstacles.append((x,y,x+img.width,y+img.height))
    if now-app.last_hud<.5 and app.hud.shown:
        if any(intersects(app.hud_rect,rect) for rect in obstacles):
            app.hud.hide()
        return
    app.last_hud=now
    if width<310 or height<100:
        app.hud.hide()
        return
    img=d.panel(f"映词   采集 {app.pipe.frames}   英文 {app.pipe.blocks}   图层 {app.layer_count()}",
                14,72,300)
    for x in (width-img.width-12,12,(width-img.width)//2):
        rect=x,12,x+img.width,12+img.height
        if not any(intersects(rect,other) for other in obstacles):
            app.hud_rect=rect
            app.hud.show(img,l+x,t+12)
            return
    app.hud.hide()
