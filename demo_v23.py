"""Offline bilingual layout demonstrator. No game, screenshot, network or audio."""
import json
import os
import sys
from pathlib import Path
from engines import Reading
from interface import arrange,intersects


def scenario(index,w,h):
    scale=w/1280
    out=[]
    reserved=[]
    def box(x,y,r,b):
        return tuple(round(i*scale) for i in (x,y,r,b))
    def add(i,s,z,*area):
        out.append((i,Reading(s,box(*area)),z))
        reserved.append(box(*area))
    if index<5:
        add(2,"Chapter 3","第3章",80,110,242,143)
        if index==4:
            add(1,"the storm.","我们得等暴风雨过去。",155,554,360,590)
        else:
            en=["Are we safe?","Are we safe? We need","Are we safe? We need to wait",
                "Are we safe? We need to wait out\nthe storm."][index]
            zh="我们安全了吗？"+("我们得等暴风雨过去。" if index==3 else "")
            add(1,en,zh,155,554,[410,580,760,835][index],632 if index==3 else 590)
    elif index==5:
        for i,(s,z) in enumerate([("Look for shelter","找个地方避雨"),("Wait for help","等待救援"),
                                  ("Go home","回家"),("Leave","离开")]):
            add(i,s,z,460,310+i*58,810,347+i*58)
    elif index==6:
        add(1,"The rain has stopped. We can go now.","雨停了，我们现在可以走了。",178,663,850,700)
    elif index==7:
        add(1,"Game 2","存档 2",100,130,220,160)
        reserved.append(box(100,167,441,204))
        for y in [250,360]:
            add(y,"New Game","新游戏",100,y,266,y+36)
        add(7,"DELETE","删除",680,550,814,586)
    else:
        add(1,"The path is blocked.\nWe'll have to take the bridge.\nCome on!",
            "路被堵住了。我们得走桥上过去。快走！",80,490,700,618)
    return out,reserved


def render(index,w,h,previous):
    items,reserved=scenario(index,w,h)
    px=round(24*w/1280)
    plans=arrange(items,reserved,(w,h),px,78,previous)
    nxt={i:(plans[i],r.box,(z,px,78)) for i,r,z in items if i in plans}
    return items,reserved,plans,nxt


def audit():
    summary=[]
    for mode in ("A","BC"):
        os.environ["YINGCI_MODE"]=mode
        for w,h in [(1280,720),(1920,1080),(2560,1440),(2560,1586)]:
            prev={}
            positions=[]
            missing=hits=outside=0
            for k in range(9):
                items,reserved,plans,prev=render(k,w,h,prev if k<=4 else {})
                missing+=len(items)-len(plans)
                for i,(im,x,y) in plans.items():
                    rect=(x,y,x+im.width,y+im.height)
                    hits+=sum(intersects(rect,b) for b in reserved)
                    outside+=int(min(x,y)<0 or rect[2]>w or rect[3]>h)
                    reserved.append(rect)
                    if i==1 and k<=3:
                        positions.append((x,y))
            shift=max((max(abs(a-c),abs(b-d)) for (a,b),(c,d) in zip(positions,positions[1:])),default=0)
            summary.append(dict(mode=mode,size=[w,h],missing=missing,overlap=hits,outside=outside,
                                positions=positions,max_shift=shift))
    print([(r['mode'],r['missing'],r['overlap'],r['max_shift']) for r in summary])
    Path("reports/v23-layout.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf8")


def demo():
    import tkinter as tk
    from PIL import ImageTk
    root=tk.Tk()
    root.title("映词 v2.3 · 双语排版回放 · 自制演示")
    w=min(1280,root.winfo_screenwidth()-80)
    h=round(w*9/16)
    canvas=tk.Canvas(root,width=w,height=h,bg="#162933",highlightthickness=0)
    canvas.pack()
    px=round(w/1280*24)
    def show(k=0,prev=None):
        canvas.delete("all")
        canvas.pictures=[]
        items,reserved,plans,nxt=render(k,w,h,prev if k<=4 else {})
        def label(x,y,s,color,font="Arial"):
            canvas.create_text(x,y,text=s,anchor="nw",fill=color,font=(font,-px,"bold"))
        label(35,25,"双语排版演示   /   %02d   ·   Esc 退出"%(k+1),"#88bcbd","Microsoft YaHei UI")
        for _,r,_ in items:
            label(*r.box[:2],r.text,"#ecf9da")
        if k==7:
            label(*reserved[1][:2],"2026-01-01 12:30","#d6e3e6")
        for im,x,y in plans.values():
            photo=ImageTk.PhotoImage(im)
            canvas.pictures.append(photo)
            canvas.create_image(x,y,image=photo,anchor="nw")
        root.after(1200 if k<4 else 2400,show,(k+1)%9,nxt if k<4 else {})
    root.bind("<Escape>",lambda e:root.destroy())
    show()
    root.mainloop()


if __name__=="__main__":
    audit() if "--check" in sys.argv else demo()
