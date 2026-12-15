"""Wall-clock replay through real workers, with no desktop/screen access."""
from pathlib import Path
from time import perf_counter as clock,sleep
import json
from bench_v12 import menu
from pipeline import Pipeline
from interface import arrange


def run(duration=30):
    p=Pipeline()
    p.global_mode=True
    try:
        start=clock()
        while not p.ready:
            p.pump()
            if clock()-start>15:
                raise TimeoutError("model")
            sleep(.01)
        p.frame(menu(0),clock())
        while len(p.outputs())!=15 and clock()-start<10:
            p.pump()
            sleep(.01)
        assert len(p.outputs())==15
        size=(1280,800)
        first=arrange(p.outputs(),p.reserved(),size,26,78)
        assert len(first)==15
        baseline={i:(r.text,zh,first[i][1:]) for i,r,zh in p.outputs()}
        samples=changes=holes=mismatches=0
        start=next_frame=clock()
        phase=0
        while clock()-start<duration:
            now=clock()
            if now>=next_frame and p.ocr_started is None:
                phase+=1
                p.frame(menu(0,phase),now)
                next_frame=now+.12
            p.pump()
            current=arrange(p.outputs(),p.reserved(),size,26,78)
            outputs={i:(r.text,zh,current[i][1:]) for i,r,zh in p.outputs() if i in current}
            holes+=int(bool(baseline.keys()-outputs.keys()))
            changes+=int(any(outputs[i][2]!=baseline[i][2] for i in baseline.keys()&outputs.keys()))
            mismatches+=int(any(outputs[i][:2]!=baseline[i][:2] for i in baseline.keys()&outputs.keys()))
            samples+=1
            sleep(.02)
        print("sampled",samples,"missing",holes,"moved",changes,"changed",mismatches,flush=True)
        data=dict(elapsed=round(clock()-start,2),samples=samples,frames=p.frames,ocr=p.returned,
                  holes=holes,moved=changes,wrong=mismatches)
        Path("reports/v21-stability.json").write_text(json.dumps(data,indent=2)+"\n",encoding="utf8")
        assert not (holes or changes or mismatches)
    finally:
        p.close()


if __name__=="__main__":
    run()
