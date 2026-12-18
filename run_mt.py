"""Local opt-in only. A failed backend never blocks the standard UI."""
from local_mt import backend
from pathlib import Path
from threading import Thread
import runpy,sys

if __name__=="__main__":
    try:
        if len(sys.argv)>1 and sys.argv[1] in ("bench_v23.py","bench_v21.py","bench_v22.py","bench32.py","probe32.py"):
            backend.start()
            if backend.status!="混元对白":
                raise SystemExit(backend.status)
            sys.argv=sys.argv[1:]
            runpy.run_path(str(Path(__file__).parent/sys.argv[0]),run_name="__main__")
            print("enhanced",backend.used,"fallback",backend.fallbacks,"late",backend.late)
        else:
            from main import main
            Thread(target=backend.start,daemon=True,name="本机翻译预热").start()
            main()
    finally:
        backend.stop()
