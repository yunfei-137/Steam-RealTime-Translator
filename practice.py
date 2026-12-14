"""Original test window with an interactive scene and five deterministic layouts."""
import tkinter as tk
from PIL import Image,ImageDraw,ImageFont

SIZE=(1200,680)
CHOICES=("We can wait here.", "Let's take the train.", "Where is the station?", "We need a new plan.")
PROMPTS=("Open the map.", "Call the doctor.", "Take the last bus.", "Go back home.")
MENU=("New game","Load game","Settings","Subtitles","Sound effects","Main menu")
FIRST="The last train is waiting for us."


def scene(style=0,first=FIRST,changed=-1,timer=15):
    if style==4:
        return [(96,36+i*98,s) for i,s in enumerate(MENU)]
    slots=[
        [(68,202),(640,202),(68,354),(640,354)],
        [(76,180+i*103) for i in range(4)],
        [(84,229+i*48) for i in range(4)],
        [(415,148),(48,300),(798,300),(415,456)]
    ][style]
    choices=[PROMPTS[i] if i==changed else s for i,s in enumerate(CHOICES)]
    return [(68,37,first),*( (x,y,s) for (x,y),s in zip(slots,choices)),
            (68,563,"Press [E] to continue."),(1060,36,str(timer))]


def fixture(style=0,first=FIRST,changed=-1,timer=15,phase=0,shift=0,light=245):
    im=Image.new("L",SIZE,28+phase%8)
    draw=ImageDraw.Draw(im)
    for i in range(6):
        dx=(phase*5+i*213)%1330-120
        draw.polygon([(dx,680),(dx+150,0),(dx+220,0),(dx+55,680)],fill=39+i)
    font=ImageFont.truetype("segoeui.ttf",29)
    for x,y,text in scene(style,first,changed,timer):
        draw.text((x+shift,y+shift),text,font=font,fill=light)
    return im


class Playground:
    def __init__(self,window):
        self.window=window
        self.index=0
        self.changed=-1
        self.seconds=15
        self.moving=True
        window.title("映词练习场   ·   空格换布局    /    1–4 换选项    /    M 动画开关")
        window.geometry("1200x680+60+60")
        self.panel=tk.Canvas(window,bg="#121f31",highlightthickness=0)
        self.panel.pack(fill="both",expand=True)
        window.bind("<space>",self.advance)
        window.bind("<Key>",self.key)
        self.paint()
        self.timer=window.after(1000,self.tick)
        window.bind("<Destroy>",self.stop)

    def stop(self,event):
        if event.widget==self.window:
            self.window.after_cancel(self.timer)

    def paint(self,first=FIRST):
        self.panel.delete("all")
        for i in range(9):
            x=(i*187+self.seconds*6)%1550-300
            self.panel.create_polygon(x,680,x+230,0,x+325,0,x+76,680,fill="#172939")
        for x,y,s in scene(self.index,first=first,changed=self.changed,timer=self.seconds):
            self.panel.create_text(x,y,text=s,anchor="nw",font=("Segoe UI",-29),
                                  fill="#f4f8fa" if x!=1060 else "#ffc87a")
        if self.index!=4:
            self.panel.create_line(68,140,68+70*self.seconds,140,width=4,fill="#64d2b7")

    def key(self,event):
        if event.char in ("1","2","3","4"):
            self.changed=int(event.char)-1
            self.paint()
        elif event.keysym.lower()=="m":
            self.moving=not self.moving

    def advance(self,event=None):
        self.index=(self.index+1)%5
        self.changed=-1
        self.paint()

    def tick(self):
        if self.moving:
            self.seconds=self.seconds-1 if self.seconds>1 else 15
            self.paint()
        self.timer=self.window.after(1000,self.tick)
