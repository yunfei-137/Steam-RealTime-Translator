from unittest import TestCase
from unittest.mock import Mock,patch
from engines import Reading,Translator,term
from pipeline import Pipeline
from regions import Scene


class Flow(TestCase):
    def setUp(self):
        with patch("pipeline.Worker",side_effect=[Mock(),Mock()]):
            self.p=Pipeline()
        self.p.global_mode=True
        self.p.recognize.receive.return_value=self.p.translate.receive.return_value=[]
        self.first="Wait!"
        self.head="The weather took a turn for"
        self.end="the worse."
        self.whole=self.head+" "+self.end
        self.p.cache.update({self.first:"等等！",self.whole:"天气恶化了。"})

    def show(self,now,text,x=100,y=500):
        rows=() if not text else (Reading(text,(x,y,x+len(text)*14,y+30)),)
        self.p.observe(Scene(rows),now)
        self.p.pump(now)
        return [z for i,r,z in self.p.outputs()]

    def lead(self):
        v=self.first+" "+self.head
        self.show(0,v)
        self.show(.13,v)

    def test_tail(self):
        self.lead()
        self.assertEqual(self.show(.25,"the"),[])
        self.assertEqual(self.show(.37,self.end),["天气恶化了。"])
        self.assertEqual(self.show(.45,self.end),["天气恶化了。"])
        self.assertNotIn("天气恶化了。",self.show(.55,"Run!"))

    def test_short_ocr_gap(self):
        self.lead()
        self.show(.16,None)
        self.assertEqual(self.show(.26,self.end),["天气恶化了。"])

    def test_same_words_overlap(self):
        self.lead()
        self.assertEqual(self.show(.26,"turn for the worse."),["天气恶化了。"])

    def test_negative_controls(self):
        for change in ("reset","capital","distant","expired","question","other","ended","one","label","empty"):
            with self.subTest(change):
                self.p.reset()
                self.lead()
                if change=="reset": self.p.reset()
                if change=="ended": self.show(.18,self.head+".")
                if change=="one": self.show(.18,"I")
                if change=="empty": self.show(.19,None)
                s={"capital":"The worse.","question":"the worse?","other":"I feel fine.",
                   "label":"OPTIONS"}.get(change,self.end)
                self.show(1.6 if change in ("expired","empty") else .26,s,800 if change=="distant" else 100)
                self.assertFalse(any(t.reading.text.startswith(self.head+" ") for t in self.p.live().values()
                                     if t.missing is None))

    def test_late(self):
        self.lead()
        self.p.pump(.36)
        if self.p.translate.send.called:
            key,_=self.p.translate.send.call_args.args
            self.p.translate.receive.return_value=[(key,["过期片段"],None)]
        self.assertEqual(self.show(.4,self.end),["天气恶化了。"])

    def test_partial_date_not_covered(self):
        from regions import split_lines
        from types import SimpleNamespace as NS
        def w(text,x):
            return NS(text=text,bounding_rect=NS(x=x,y=10,width=60,height=22))
        scene=split_lines([NS(words=[w("Game",5),w("1",67),w("12:45",130)])],1)
        self.assertTrue(scene.obstacles)
        self.assertLessEqual(scene.blocks[0].box[2],130)


class Language(TestCase):
    def test_wrapped_indefinite_subject(self):
        from bench_v21 import frame
        from engines import Recognizer
        rec=Recognizer()
        for text,count in [("Nobody is coming.",1),("Everyone was waiting.",1),
                           ("Nothing has changed.",1),("Someone is here.",1),
                           ("Nobody Leave",2)]:
            with self.subTest(text),patch("bench_v21.LINES",[(text,"")]*8):
                blocks=rec((frame(7,False),True)).blocks
                self.assertEqual(len(blocks),count)
                self.assertEqual(" ".join(r.text for r in blocks),text)

    def test_name_context_expires(self):
        from contextual import SceneNames
        memory=SceneNames()
        r=Reading("Talk to James and Rose",(50,420,640,462))
        memory.observe([r],0)
        memory.observe([r],.1)
        self.assertEqual(memory.protect("Rose is here."),"{Rose} is here.")
        self.assertEqual(memory.protect("Pick a rose."),"Pick a rose.")
        memory.observe([],1,cut=True)
        self.assertEqual(memory.protect("Rose is here."),"Rose is here.")

    def test_interaction_layout(self):
        from contextual import pair_interactions
        a=Reading("Talk To",(0,100,130,130))
        b=Reading("Joe, Sky and Rose",(0,136,300,166))
        self.assertEqual(len(pair_interactions([a,b])),1)
        self.assertEqual(len(pair_interactions([a,Reading("Go Home",b.box)])),2)

    def test_external_choices_do_not_join(self):
        from continuity import Continuity
        c=Continuity()
        a=Reading("You should talk to",(200,540,400,575))
        b=Reading("the doctor.",(200,540,380,575))
        for i in (0,.15):c.advance([a],i,[(2,1)])
        self.assertEqual(c.advance([b],.25,[(1,2)]),[b])
        c.advance([a],.35)
        c.advance([a],.46)
        self.assertEqual(c.advance([b],.56,cut=True),[b])

    def test_light_on_light(self):
        from vision_bench import cards
        from vision import ink_view
        from engines import Recognizer
        im,s,_=list(cards())[7]
        ink,_=ink_view(im.crop((0,510,1280,670)))
        self.assertIn(s,[r.text for r in Recognizer()((ink,True)).blocks])

    def test_menu_negative_controls(self):
        from engines import Recognizer
        from bench_v22 import canvas
        rec=Recognizer()
        for text in ["New Gang","New Name","New Game"]:
            self.assertEqual(rec((canvas([text]),True)).blocks[0].text,text)

    def test_context_number_and_hallucination(self):
        t=Translator.__new__(Translator)
        meta=t.prepare("She will come home.")[1]
        with self.assertRaises(RuntimeError):
            t.finish("她会回来，一美元。",meta)
        self.assertIn("美元",t.finish("一美元。",t.prepare("One dollar.")[1]))

    def test_anchored_layout(self):
        from demo_v23 import render
        for w,h in [(1280,720),(1920,1080),(2560,1440)]:
            prev={}
            points=[]
            for k in range(4):
                items,boxes,plans,prev=render(k,w,h,prev)
                self.assertEqual(len(plans),len(items))
                points.append(plans[1][1:])
            self.assertEqual(len(set(points)),1)

    def test_menu(self):
        self.assertEqual(term("DELETE"),"删除")
        self.assertEqual(term("Episode 8"),"第8集")
        self.assertIn("汽水",term("Soda fountain"))
        self.assertNotEqual(term("New Gang"),term("New Game"))

    def test_entities(self):
        self.assertNotIn("鸭子",term("Talk to Joe and Duck"))
        self.assertIn("Joe",term("Talk to Joe and Duck"))
        self.assertIsNone(term("a duck"))
        self.assertEqual(term("Duck!"),"快躲开！")


class OptionalModel(TestCase):
    def setUp(self):
        from local_mt import LocalMT
        self.b=LocalMT()
        self.addCleanup(self.b.executor.shutdown)

    def test_default_does_not_start_or_submit(self):
        self.assertIsNone(self.b.begin("We will get there."))
        self.assertIsNone(self.b.server)
        self.assertEqual(self.b.choose(None,"原结果"),"原结果")

    def test_partial_text_stays_on_standard_path(self):
        from local_mt import eligible,suspect
        self.assertFalse(eligible("Your house is on the"))
        self.assertTrue(eligible("Your house is on the hill."))
        self.assertFalse(suspect("They are walking.","在走。"))
        self.assertTrue(suspect("A car is outside.","车外。"))

    def test_missing_component(self):
        with patch("local_mt.check",side_effect=OSError),patch("local_mt.subprocess.Popen") as start:
            self.b.start()
            start.assert_not_called()
            self.assertIn("回退",self.b.status)

    def test_deadline_and_failure(self):
        from concurrent.futures import Future
        from time import perf_counter
        f=Future()
        f.started=perf_counter()-2
        self.assertEqual(self.b.choose(f,"过短","The road is blocked."),"过短")
        f.set_result("晚到的答案")
        self.assertEqual((self.b.used,self.b.late),(0,1))
        bad=Future()
        bad.set_exception(RuntimeError())
        self.assertEqual(self.b.choose(bad,"可靠的译文"),"可靠的译文")
        self.assertEqual(self.b.fallbacks,1)

    def test_no_queue_and_no_placeholder_loss(self):
        from concurrent.futures import Future
        self.b.pending=Future()
        self.b.status="混元对白"
        self.assertIsNone(self.b.begin("Take your book."))
        self.assertEqual(self.b.late,1)
        self.b.pending.cancel()
        for s in ("Press [E] to open.", "Follow {Anna} home.", "There are 10 boxes."):
            self.assertIsNone(self.b.begin(s))

    def test_broken_connection_and_incomplete_reply(self):
        from http.client import IncompleteRead
        self.b.status="混元对白"
        self.b.server=Mock()
        self.b.server.poll.return_value=None
        with patch.object(self.b,"generate",side_effect=[IncompleteRead(b""),"English","译文：多余"]):
            for _ in range(3):
                self.assertIsNone(self.b.translate("She is coming home."))
        self.assertIn("回退",self.b.status)
        self.b.server.terminate.assert_called_once()

    def test_fast_alternative(self):
        self.b.status="混元对白"
        with patch.object(self.b,"translate",return_value="明天有雨。"):
            result=self.b.begin("It is raining tomorrow.")
            result.result(timeout=2)
            self.assertEqual(self.b.choose(result,"明天会下雨。"),"明天有雨。")
            self.assertEqual(self.b.used,1)
