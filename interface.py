"""Overlay layout, selection and global pause shortcut."""
import ctypes as c
from queue import SimpleQueue
from threading import Thread
import tkinter as tk
from functools import lru_cache
import desktop as d
from continuity import enabled
from quality32 import FLOW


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


@lru_cache(maxsize=64)
def cached_panel(text,px,alpha,width):
    return d.panel(text,px,alpha,width)


def arrange(items,reserved,size,px,alpha,previous=None):
    """Pack captions near the source. Keep neighbours fixed across local changes."""
    from engines import ChoiceReading
    w,h=size
    occupied=[(l-4,t-4,r+4,b+4) for l,t,r,b in reserved]
    previous=previous or {}
    out={}

    def fits(x,y,img):
        area=(x,y,x+img.width,y+img.height)
        if x<1 or y<1 or area[2]>=w or area[3]>=h:
            return False
        if any(intersects(area,other) for other in occupied):
            return False
        occupied.append(area)
        return True

    # Prefer a single aligned side column for dense, centred choice lists.
    groups=[]
    for item in sorted(items,key=lambda it:it[1].box[1]):
        l,t,r,b=item[1].box
        for group in groups:
            x,y,a,z=group[-1][1].box
            line_h=max(b-t,z-y)
            if (0<=t-z<=1.35*line_h and min(b-t,z-y)>.55*line_h and
                    (abs(l+r-x-a)<2*line_h or abs(x-l)<.5*line_h)):
                group.append(item)
                break
        else:
            groups.append([item])
    for group in groups:
        if len(group)<3 and not all(isinstance(row,ChoiceReading) for _,row,_ in group):
            continue
        left=min(it[1].box[0] for it in group)
        right=max(it[1].box[2] for it in group)
        for space,side in ((w-right-20,1),(left-20,-1)):
            if space<130:
                continue
            for font_size in dict.fromkeys([px,min(px,20),min(px,16),14]):
                panels=[cached_panel(text,font_size,alpha,min(space,780))
                        for _,_,text in group]
                x=right+14 if side==1 else left-14-max(im.width for im in panels)
                candidate={}
                start=len(occupied)
                for (i,reading,_),img in zip(group,panels):
                    l,t,r,b=reading.box
                    y=(t+b-img.height)//2
                    if not fits(x,y,img):
                        del occupied[start:]
                        break
                    candidate[i]=(img,x,y)
                else:
                    out.update(candidate)
                    break
            if group[0][0] in out:
                break

    for i,reading,text in items:
        if i in out:
            continue
        if i in previous:
            old,box,style=previous[i]
            img,x,y=old
            l,t,r,b=reading.box
            a,u,c,v=box
            anchored=(abs(b-v)<=5 and min(abs(l-a),abs(l+r-a-c)/2)<=6)
            if anchored and style==(text,px,alpha) and fits(x,y,img):
                out[i]=old
    for i,reading,text in items:
        if i in out:
            continue
        l,t,r,b=reading.box
        # Reserve a stable left edge for growing dialogue. Do not let the
        # moving right edge drag finished sentences along with it.
        caption=(enabled("B") and t>.45*h and
                 (len(reading.text.split())>=3 or reading.text.endswith((".","?","!"))))
        if caption:
            width=min(w-8,max(420,round(.72*w)))
            img=cached_panel(text,px,alpha,width)
            start=max(2,min(l-10,w-img.width-3))
            if i in previous:
                (_,x,y),(a,u,c,v),style=previous[i]
                follows=bool(style[0]) and text.startswith(style[0]) and min(r,c)>max(l,a)
                if (style[1:]==(px,alpha) and abs(t-u)<max(44,(b-t)*1.1)
                        and (follows or min(abs(a-l),abs(a+c-l-r)/2)<max(24,b-t))
                        and fits(x,y,img)):
                    out[i]=(img,x,y)
                    continue
            # Place a low single line above its source if a second line
            # would force an immediate flip. Fit the whole panel first.
            below=b+8
            above=t-8-img.height
            reserve=max(28,round(1.25*(b-t)))+round(1.45*px)
            # Keep the anchor above a low paragraph if three rows would flip it.
            if FLOW and below+img.height+max(reserve,round(2.6*(b-t)+2.9*px))>=h:
                places=[above,below]
            elif below+img.height+reserve<h:
                places=[below+reserve-round(1.45*px),below,above]
            else:
                places=[above,below]
            for y in places:
                if fits(start,y,img):
                    out[i]=(img,start,y)
                    break
            if i in out:
                continue
        for font_size in dict.fromkeys([px,min(px,20),min(px,16),14]):
            width=min(w-6,max(260,min(780,max(r-l+48,w//3))))
            img=cached_panel(text,font_size,alpha,width)
            a=max(2,min((l+r-img.width)//2,w-img.width-2))
            mid=(t+b-img.height)//2
            places=[(a,b+8),(a,t-img.height-8),(r+14,mid),(l-img.width-14,mid)]
            if font_size<=16:
                # Tight menu rows can share a side column while preserving row alignment.
                places.extend((x,mid) for x in range(r+22,w-img.width,24))
            for x,y in places:
                if fits(x,y,img):
                    out[i]=(img,x,y)
                    break
            if i in out:
                break
    return out


class Layers:
    def __init__(self):
        self.windows={}
        self.spare=[]
        self.previous={}
        self.drawn={}
        self.rects={}
        self.signature=None

    def handles(self):
        return {win.hwnd for win in self.windows.values()}

    def release(self,i):
        layer=self.windows.pop(i)
        layer.hide()
        if len(self.spare)<12:
            self.spare.append(layer)
        else:
            layer.close()
        self.drawn.pop(i,None)
        self.rects.pop(i,None)

    def update(self,items,reserved,size,origin,px,alpha):
        key=(tuple(items),reserved,size,origin,px,alpha)
        if self.signature==key:
            return 0
        plans=arrange(items,reserved,size,px,alpha,self.previous)
        for i in self.windows.keys()-plans.keys():
            self.release(i)
        pending={}
        next_layout={}
        count=0
        for i,reading,text in items:
            if i not in plans:
                continue
            image,x,y=plans[i]
            if i not in self.windows:
                self.windows[i]=self.spare.pop() if self.spare else d.Overlay()
                if getattr(self,"record",False):
                    self.windows[i].recordable(True)
            x,y=x+origin[0],y+origin[1]
            target=(id(image),x,y)
            if target!=self.drawn.get(i):
                pending[i]=(target,(x,y,x+image.width,y+image.height))
            next_layout[i]=(plans[i],reading.box,(text,px,alpha))
        # Even when both layouts fit, moving one panel through a neighbour's
        # previous position can briefly show both. Vacate destinations first.
        while pending:
            for i,(target,rect) in pending.items():
                if not any(j!=i and intersects(rect,old) for j,old in self.rects.items()):
                    break
            else:
                # A cycle (such as a swap): hide one participant only.
                j=next(k for k in pending if k in self.rects)
                self.windows[j].hide()
                self.rects.pop(j)
                self.drawn.pop(j,None)
                continue
            self.windows[i].show(plans[i][0],*target[1:])
            self.drawn[i]=target
            self.rects[i]=rect
            count+=1
            del pending[i]
        self.previous=next_layout
        self.signature=key
        return count

    def clear(self):
        for i in list(self.windows):
            self.release(i)
        self.previous.clear()
        self.drawn.clear()
        self.signature=None

    def close(self):
        self.clear()
        for layer in self.spare:
            layer.close()
        self.spare.clear()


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


def bindings(preset):
    if preset=="关闭":
        return []
    modifier,first=preset.split("+F")
    if modifier not in ("Ctrl","Alt") or first not in ("5","8"):
        raise ValueError("无效快捷键")
    return [(name,0x4000 | (2 if modifier=="Ctrl" else 1),0x6f+int(first)+offset)
            for offset,name in enumerate(("toggle","test","probe"))]


class Hotkey:
    """Own a message queue only while the selected game has the foreground."""
    def __init__(self,preset):
        from threading import Event
        self.events=SimpleQueue()
        self.thread_id=None
        self.stop=Event()
        self.keys=bindings(preset)
        self.thread=Thread(target=self.listen,daemon=True)
        self.thread.start()

    def listen(self):
        user=d.user
        msg=d.w.MSG()
        registered={}
        try:
            user.PeekMessageW(c.byref(msg),None,0,0,0)
            self.thread_id=c.windll.kernel32.GetCurrentThreadId()
            for i,(name,mod,key) in enumerate(self.keys,1):
                if user.RegisterHotKey(None,i,mod,key):
                    registered[i]=name
                else:
                    self.events.put(("busy",name))
            while registered and not self.stop.is_set() and user.GetMessageW(c.byref(msg),None,0,0)>0:
                if msg.message==0x312 and msg.wParam in registered:
                    self.events.put(("action",registered[msg.wParam]))
        finally:
            for i in registered:
                user.UnregisterHotKey(None,i)
            self.thread_id=None

    def close(self):
        self.stop.set()
        if self.thread_id:
            d.user.PostThreadMessageW(self.thread_id,0x12,0,0)
        self.thread.join(.3)
