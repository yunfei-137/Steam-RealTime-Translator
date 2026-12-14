import unittest
from unittest.mock import patch,Mock

from engines import Reading, Recognizer, Translator, negative_clause
from regions import Scene
from pipeline import Pipeline
from practice import fixture, scene, SIZE
from interface import arrange,intersects


def block(s,x=100,y=100):
    return Reading(s,(x,y,x+250,y+25))


class IndependentTracks(unittest.TestCase):
    def setUp(self):
        with patch("pipeline.Worker",side_effect=[Mock(),Mock()]):
            self.p=p=Pipeline()
        p.global_mode=True
        p.recognize.receive.return_value=[]
        p.translate.receive.return_value=[]

    def accept(self,results,t):
        p=self.p
        key,_=p.translate.send.call_args.args
        p.translate.receive.return_value=[(key,results,None)]
        p.pump(t)
        p.translate.receive.return_value=[]

    def test_delayed_batch_can_only_update_live_neighbours(self):
        p=self.p
        a,b=block("Open"),block("Exit",470)
        p.observe(Scene((a,b)),0)
        p.pump(.18)
        p.observe(Scene((block("Save"),b)),.19)
        self.accept(["打开","退出"],.40)
        self.assertEqual([s for _,_,s in p.outputs()],["退出"])
        self.accept(["保存"],.55)
        self.assertEqual([s for _,_,s in p.outputs()],["保存","退出"])
        self.assertEqual(p.translation_count,3)

    def test_repeated_options_and_move(self):
        p=self.p
        p.observe(Scene((block("Wait"),block("Wait",470))),0)
        p.pump(.20)
        self.accept(["等待"],.23)
        self.assertEqual(p.translation_count,1)
        ids=[i for i,_,_ in p.outputs()]
        p.observe(Scene((block("Wait",475),block("Wait",110))),.35)
        self.assertEqual(ids,[i for i,_,_ in p.outputs()])
        self.assertEqual(p.outputs()[0][1].box[0],110)
        p.observe(Scene((block("Wait",475),)),.48)
        p.pump(.8)
        self.assertEqual([i for i,_,_ in p.outputs()],[ids[1]])

    def test_long_stable_sequence(self):
        p=self.p
        p.observe(Scene((block("I'm waiting."),)),0)
        p.pump(.17)
        self.accept(["我在等。"],.18)
        for i in range(1,91):
            now=.18+i*.12
            s=block("I'm waiting" if i%4 else "I'm waiting.",100+i%4,100+i%3)
            p.observe(Scene(() if i in (13,40,85) else (s,)),now)
            p.pump(now)
            self.assertEqual(p.outputs()[0][1].box[0],100)
            self.assertEqual(p.outputs()[0][2],"我在等。")
        self.assertEqual(p.translation_count,1)
        p.observe(Scene(()),11.1)
        p.pump(11.35)
        self.assertEqual(p.outputs(),[])

    def test_digit_change_not_ignored(self):
        p=self.p
        p.observe(Scene((block("We need 3 keys."),)),0)
        p.pump(.2)
        self.accept(["需要3把钥匙。"],.25)
        p.observe(Scene((block("We need 4 keys."),)),.3)
        self.assertFalse(p.outputs())

    def test_idle_and_timer(self):
        p=self.p
        data=fixture()
        p.frame(data,1)
        p.ocr_started=None
        p.frame(data,1.2)
        self.assertEqual(p.ocr_count,1)
        p.obstacles=((1059,38,1100,80),)
        p.frame(fixture(timer=13),1.3)
        self.assertEqual(p.ocr_count,1)
        p.frame(fixture(timer=13),1.6)
        self.assertEqual(p.ocr_count,2)

    def test_epoch_and_split_failures(self):
        p=self.p
        p.observe(Scene((block("Open"),block("Exit",470))),0)
        p.pump(.2)
        old=p.translate.send.call_args.args[0]
        p.reset()
        p.translate.receive.return_value=[(old,["旧","旧"],None)]
        p.pump(.24)
        self.assertFalse(p.outputs())
        p.observe(Scene((block("Open"),block("Exit",470))),.26)
        p.pump(.46)
        self.accept([None,"退出"],.5)
        self.assertEqual([s for _,_,s in p.outputs()],["退出"])

    def test_negation_scope(self):
        self.assertEqual(negative_clause("They do not believe us."),"他们不相信我们。")
        self.assertIsNone(negative_clause("They do not believe us because we lied."))


class RealScenes(unittest.TestCase):
    def test_fade_returns_to_same_blocks(self):
        ocr=Recognizer()
        with patch("pipeline.Worker"):
            p=Pipeline()
        p.global_mode=True
        first=ocr((fixture(0),True))
        p.observe(first,0)
        ids=list(p.tracks)
        for i,level in enumerate([190,110,40,180,245],1):
            p.observe(ocr((fixture(0,light=level,phase=i,shift=i%3),True)),i*.12)
        self.assertTrue(all(i in p.tracks and not p.tracks[i].missing for i in ids))

    def test_five_layouts(self):
        ocr=Recognizer()
        t=Translator()
        for i in range(5):
            with self.subTest(scene=i):
                view=ocr((fixture(i),True))
                self.assertCountEqual([v.text for v in view.blocks],
                                      [s for x,y,s in scene(i) if not s.isdigit()])
                items=list(zip(range(6),view.blocks,t([v.text for v in view.blocks])))
                occupied=[b.box for b in view.blocks]+list(view.obstacles)
                plans=arrange(items,occupied,SIZE,26,80)
                self.assertEqual(len(plans),6)
                for img,x,y in plans.values():
                    rect=x,y,x+img.width,y+img.height
                    self.assertFalse(any(intersects(rect,b) for b in occupied))
                    occupied.append(rect)
