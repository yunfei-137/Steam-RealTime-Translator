"""Freeze fresh inputs, mask the two engines' positions, reveal only after review."""
from pathlib import Path
import sys, subprocess, json, random
ROOT=Path(__file__).resolve().parent
HOLDOUT=[
    "They can store the food here.","Can we get back before dark?",
    "Go to the clothing store.","The shoe shop is closed.","Search the drug store.",
    "Open the back door.","That's not our car.","Visit the furniture store.",
    "We still have 11 minutes.","Where is the shelter?","She has a broken radio.",
    "Leave the flower shop.","I can't hear you.","Find the toy store.","He is still outside."
]


def run():
    from bench_v22 import canvas
    from engines import Recognizer,Translator
    rec,tr=Recognizer(),Translator()
    rows=[]
    for text in HOLDOUT:
        src=" ".join(b.text for b in rec((canvas([text]),True)).blocks)
        rows.append([src,tr([src])[0] if src else None])
    return rows


if __name__=="__main__":
    if len(sys.argv)>1:
        sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
        print(json.dumps(run()))
    else:
        randomizer=random.Random(515)
        versions=[json.loads(subprocess.check_output([sys.executable,__file__,str(path)]))
                  for path in (ROOT/'.local/verify-v21',ROOT)]
        report=[]
        for i,source in enumerate(HOLDOUT):
            pair=[version[i] for version in versions]
            report.append(dict(source=source,v21=pair[0],v22=pair[1]))
            randomizer.shuffle(pair)
            print(i,source,pair[0][1],"/",pair[1][1])
        (ROOT/'reports/v22-holdout.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding='utf8')
