"""Frozen synthetic scenarios only. No source videos or private paths."""
import json, sys, os
from pathlib import Path
import bench_v23 as b

SEALED="""The ferry leaves at noon.
She missed the last train.
He was supposed to meet us at the station.
Our tickets are still valid.
Did you catch the bus?
I won't board without you.
They gave us a lift.
We have a flat tire.
I took the wrong exit.
Pull over!
The judge let him go.
She was found guilty.
Nobody saw the suspect.
That's against the law.
I didn't call the police.
They dropped the charges.
The witness changed her story.
It's none of your business.
Keep this between us.
He is innocent.
The soup is boiling over.
Don't burn your hands!
Is this milk still good?
She set the table.
We are out of flour.
He can't eat nuts.
Give me a slice.
It tastes like fish.
I spilled the beans.
Dinner is on me.""".splitlines()
FRESH="""Can I get a refund?
The cashier gave me the wrong change.
Do you have a receipt?
The price went up.
The store closes at six.
This shirt is too tight.
She paid in cash.
They are sold out.
Where is the fitting room?
I left my wallet at home.
We lost sight of the shore.
The tide is coming in.
He fell overboard.
Our boat is leaking.
Drop the anchor!
The wind has changed.
Can you swim?
The captain is asleep.
She doesn't like sailing.
They made it back to port.
There's a storm coming.
It stopped raining.
The snow is melting.
The lake froze last night.
Take your umbrella.
It might clear up soon.
We got caught in the rain.
The weather is getting worse.
I can't see through the fog.
The wind blew the roof off.""".splitlines()
UNSEEN="""The path is covered in mud.
Someone has been here before.
You should stay close to me.
We can't cross the bridge.
Is that your backpack?
She was trying to help.
Don't leave the gate open.
They were right behind us.
I heard a noise upstairs.
Can you keep a secret?
It wasn't his fault.
Nobody told me about this.
He doesn't know where she went.
I've got a bad feeling about this.
I thought you were dead.
We need to stick together.
How much food is left?
I don't trust that man.
The little girl is scared.
She never came back.
Where did you put the batteries?
The truck won't start.
We ran out of water.
There's a hole in the fence.
Keep your hands where I can see them.
They're getting closer.
Did anyone get hurt?
Get away from the door!
We're not safe here.
I'll meet you outside.""".splitlines()
CROSS=[
("Look up.","A wire is dangling from","the ceiling."),
("It's raining.","We can take shelter under","the stairs."),
("Be careful.","Did she go back to","the clinic?"),
("Hold on.","He hid the money inside","a blue bag."),
("I'm sorry.","The weather took a turn for","the worse."),
("Hurry up!","We should stop before","the sun sets."),
("Get ready.","They are hiding behind","a wall."),
("It's fine.","We have been waiting for","a doctor."),
("Tell me.","Can you see anyone near","the gate?"),
("Keep moving.","There is a shortcut through","the woods.")]
if __name__=="__main__":
    kind,name=sys.argv[1:3]
    if "--old" in sys.argv:
        sys.path.insert(0,str(Path(".local/v30-control").resolve()))
    if kind=="unseen":
        rows=b.paced(UNSEEN)["rows"]
    elif kind=="cross":
        b.PAIRS=CROSS
        rows=b.dialogue()
    elif kind=="fresh":
        rows=b.paced(FRESH)["rows"]
    elif kind=="hold":
        rows=b.paced(SEALED)["rows"]
    elif kind=="long":
        from bench24 import LONG
        b.PAIRS=LONG
        rows=b.dialogue()
    else:
        raise ValueError(kind)
    from local_mt import backend
    from quality32 import counts
    Path("reports", "v32-"+name+".json").write_text(json.dumps(dict(rows=rows,route=dict(counts),status=backend.status,
        enhanced=backend.used, late=backend.late, fallback=backend.fallbacks),ensure_ascii=False,indent=2),encoding="utf8")
    print(name,len(rows))
