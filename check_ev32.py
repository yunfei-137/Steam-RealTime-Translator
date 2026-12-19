import sys,ctypes as c,json
if len(sys.argv)!=3 or sys.argv[2] not in ("old","new"):
    raise SystemExit("check_ev32.py ENGINE old|new")
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
import desktop as d
from main import App,tk
from engines import Reading
get=d.api(d.user,'GetWindowDisplayAffinity',d.I,d.P,c.POINTER(d.D))
def flag(layer):
    f=d.D()
    d.check(get(layer.hwnd,c.byref(f)))
    return f.value
def widgets(w):
    yield w
    for child in w.winfo_children():yield from widgets(child)
root=tk.Tk()
root.withdraw()
app=App(root)
app.passive=True
out=[]
try:
    for mode in (None,'录入双语','只录游戏','录入双语','桌面安全模式'):
        if mode:
            if hasattr(app,"compat") and mode=="桌面安全模式":
                app.compat.set(True)
                app.change_source()
            else:
                next(w for w in widgets(root) if isinstance(w,tk.Radiobutton) and w.cget('value')==mode).invoke()
            assert app.record_mode.get()==mode
        app.overlay.show(d.panel("离屏检查",20,80,320),-30000,-30000)
        row=dict(mode=app.record_mode.get(),manual=flag(app.overlay),layers=[])
        app.overlay.hide()
        for n in (1,2):
            items=[(i,Reading("Ready?",(150,100+200*i,450,140+200*i)),"准备好了吗？") for i in range(n)]
            app.layers.update(items,tuple(r.box for _,r,_ in items),(960,620),(-30000,-30000),22,78)
            d.dwm.DwmFlush()
            row['layers'].append([flag(w) for w in app.layers.windows.values()])
            app.layers.clear()
        expected=0 if row["mode"]=="录入双语" else 17
        assert row["manual"]==expected and row["layers"]==[[expected],[expected,expected]],row
        out.append(row)
        print(row)
finally:
    app.close()
Path(f"reports/v40-affinity-{sys.argv[2]}.json").write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf8")
