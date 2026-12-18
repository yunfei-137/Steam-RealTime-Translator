"""New sealed inputs and rerunnable timing. No game data."""
import argparse,sys,json
from pathlib import Path
import bench_v23 as b
HOLD="""I can't afford to fail.
Please keep the heater on.
She isn't their mother.
You have our back.
It is getting cold outside.
The lights went out.
He needs a hand.
It's all over now.
Don't count on it.
I'm running low on fuel.
We are not alone.
He left the keys upstairs.
Wait until the sun comes up.
I'm not taking any chances.
Turn the fan off!
The first floor is empty.
There is no way out.
How long will it take?
She won't let us go.
Tell me when he arrives.""".splitlines()

LONG=[
("Stay alert.","There's a stranger standing just outside","the front door."),
("Keep quiet.","We can get out of here if we follow","the river."),
("Not yet.","Before it gets dark we need to find","a safe place."),
("Wait here.","We should get some medicine for","the children."),
("Don't move!","There might be another person behind","the truck."),
("It's cold.","We will have to spend the night in","the barn."),
("I know.","We can only carry enough food for","two more days."),
("Listen!","Do you think we should go back to","the house?"),
("Come on!","I don't want to leave without","my brother."),
("We're safe.","I think we should wait until","the storm ends.")]

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("kind",choices=["long","hold"])
    p.add_argument("name")
    p.add_argument("--old",action="store_true")
    args=p.parse_args()
    if args.old:sys.path.insert(0,str(Path(".local/base24").resolve()))
    if args.kind=="long":
        b.PAIRS=LONG
        rows=b.dialogue()
    else:
        rows=b.paced(HOLD)["rows"]
    Path("reports",args.name+".json").write_text(json.dumps(dict(rows=rows),ensure_ascii=False,indent=2),encoding="utf8")
    print(args.name,len(rows))
