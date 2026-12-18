"""10 minute offscreen endurance probe. Only synthetic input, no desktop or EV control."""
from time import monotonic,process_time,sleep
import json
from pathlib import Path
from bench_v12 import peak_memory
from bench_v21 import frame
from pipeline import Pipeline
from interface import arrange


def run():
    inputs=[frame(i,False).convert("RGB") for i in range(32)]
    p=Pipeline()
    p.global_mode=True
    rows=[]
    t=monotonic()
    try:
        while not p.ready:
            if monotonic()-t>40:raise TimeoutError()
            p.pump()
            sleep(.03)
        start=monotonic()
        cpu=process_time()
        last=-1
        next_sample=60
        while True:
            now=monotonic()
            elapsed=now-start
            if elapsed>=next_sample:
                rows.append(dict(seconds=round(elapsed,2),cpu_seconds=round(process_time()-cpu,3),
                                 peak_mib=peak_memory(),frames=p.frames,ocr=p.returned,
                                 cache=len(p.cache),hits=p.hits,translations=p.success,
                                 discarded=p.discarded,queue=p.translate.inputs.qsize()))
                Path('reports/v24-soak.json').write_text(json.dumps(rows,indent=2),encoding="utf8")
                print(rows[-1],flush=True)
                if next_sample>=600:break
                next_sample+=60
            p.pump()
            if int(elapsed)!=last and p.ocr_started is None:
                last=int(elapsed)
                p.frame(inputs[last%32],now)
            if p.outputs():
                arrange(p.outputs(),p.reserved(),(1280,720),26,78)
            sleep(.08)
    finally:
        p.close()


if __name__=="__main__":
    run()
