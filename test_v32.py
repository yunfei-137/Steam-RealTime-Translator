import unittest
from quality24 import clean
from continuity import Continuity
from engines import Reading
from local_mt import eligible

BAD=[("Oh.","ぱ摆。"), ("Sad kid.","可怜的孩子可怜的孩子我刚刚和他谈过了。"),
     ("She is friendly.","她很友好，1号"),("Okay!","⊿拜肈！"),("Stop.","停下。我见过他。"),
     ("He pushed her.","她推了他。"),("She didn't help him.","她帮助了他。"),
     ("I left.","我走了，Jack。"),("Open it.","打开它，五公斤。")]
GOOD=[("ぱ is here.","ぱ在这里。"),("Run, run!","快跑快跑！"),
      ("Press [F1].","按[F1]。"),("Room 11","11号房"),("Rose!","Rose！"),
      ("Use 40%","使用40%"),("She pushed him.","她推了他。"),("Two dogs.","2只狗。"),
      ('"Stay!"','“留下！”')]
class Test32(unittest.TestCase):
    def test_bad(self):
        for s,z in BAD:
            with self.subTest(s=s):self.assertIsNone(clean(s,z))
    def test_good(self):
        for s,z in GOOD:
            with self.subTest(s=s):self.assertEqual(clean(s,z),z)
    def test_short(self):
        self.assertTrue(eligible("Oh!"))
        self.assertFalse(eligible("F1"))
    def test_growth(self):
        c=Continuity()
        def see(s,n):
            return c.advance([Reading(s,(100,400,650,445))],n)[0].text
        see("Can we get to",0)
        see("Can we get to the",.11)
        self.assertEqual(see("station?",.24),"Can we get to the station?")
    def test_no_join(self):
        for s in ["He is safe.","Stop!","no.","what happened?","[E] Read","EXIT","2 days","Go on.","...","i know."]:
            c=Continuity()
            for i in range(2):c.advance([Reading("She walked into the",(5,50,320,80))],i*.1)
            self.assertEqual(c.advance([Reading(s,(5,50,320,80))],.22)[0].text,s)

    def test_confirmed_head_lost_period(self):
        from pipeline import Track
        t=Track({})
        first=Reading("She needs help.",(5,40,450,80))
        t.update(first,0)
        t.update(first,.08)
        t.output="她需要帮助。"
        t.update(Reading("She needs help We have to",(5,40,450,120)),.2)
        self.assertEqual(t.shown()[1],"她需要帮助。")

    def test_layer_separate_valid_repeats(self):
        from pipeline import Track
        t=Track({})
        t.update(Reading("Are you ready? Is he ready?",(5,40,450,80)),0)
        t.parts[0].output="准备好了吗？"
        t.parts[1].output="准备好了吗？"
        t.compose()
        self.assertEqual(t.shown()[1],"准备好了吗？准备好了吗？")

    def test_new_number_in_numbered_dialogue(self):
        self.assertIsNone(clean("Two children.","两个孩子，11号。"))

    def test_valid_symbol(self):
        self.assertEqual(clean("Temperature 20°C","温度20°C"),"温度20°C")

    def test_partial_answer(self):
        from pipeline import Track
        t=Track({})
        t.update(Reading("He is safe. They are coming.",(5,40,450,80)),0)
        t.parts[1].output="他们来了。"
        t.compose()
        self.assertEqual(t.shown()[1],"他们来了。")

    def test_recovery_current_only(self):
        from concurrent.futures import Future
        from pipeline import Track
        from collections import OrderedDict
        t=Track(OrderedDict())
        r=Reading("She forgot her keys.",(20,400,400,440))
        t.update(r,0)
        f=Future()
        t.assist=f
        t.failed=True
        f.set_result("她忘带钥匙了。")
        t.recover()
        self.assertEqual(t.output,"她忘带钥匙了。")
        t.output="不许覆盖"
        t.assist=f
        t.recover()
        self.assertEqual(t.output,"不许覆盖")
        t.update(Reading("He walked away.",r.box),.1)
        t.failed=True
        t.recover()
        self.assertIsNone(t.output)

    def test_early_dispatch_during_busy_batch(self):
        from unittest.mock import patch,Mock
        from concurrent.futures import Future
        from pipeline import Pipeline
        from regions import Scene
        with patch("pipeline.Worker",side_effect=[Mock(),Mock()]):
            p=Pipeline()
        p.global_mode=True
        p.recognize.receive.return_value=p.translate.receive.return_value=[]
        pending=Future()
        with patch("pipeline.backend") as backend:
            backend.status="混元对白"
            backend.pending=None
            backend.begin.return_value=pending
            p.batch=.1
            row=Reading("She found another way.",(10,400,540,450))
            p.observe(Scene((row,)),.2)
            p.pump(.2)
            backend.begin.assert_called_once_with(row.text)
            self.assertFalse(p.translate.send.called)
            p.batch=None
            p.pump(.3)
            batch=p.translate.send.call_args.args[1]
            self.assertEqual(batch.candidate,(row.text,pending))
            self.assertEqual(backend.begin.call_count,1)
            p.reset()
            pending.set_result("她找到了另一条路。")
            p.pump(.4)
            self.assertEqual(p.outputs(),[])

    def test_unfounded_quantity(self):
        self.assertIsNone(clean("One more bottle.","再来99瓶。"))
        self.assertIsNone(clean("Bring 3 boxes.","搬来4箱。"))
        self.assertIsNone(clean("Only two remain.","还剩200人。"))
        for s,z in [("Two books.","2本书。"),("Level 11","第11关"),("Chapter Three","第3章"),("Press [F2]","按[F2]")]:
            self.assertEqual(clean(s,z),z)

    def test_output_integrity(self):
        self.assertIsNone(clean("Wait for him.","等他【译文】"))
        self.assertIsNone(clean("The dog ran away.","狗跑了狗跑掉了狗跑了。"))
        self.assertIsNone(clean("We should go.","我们该走了。她早已去世。"))
        self.assertEqual(clean("Go! Go! Go!","快跑！快跑！快跑！"),"快跑！快跑！快跑！")

    def test_roll_has_real_overlap(self):
        c=Continuity()
        box=(100,400,680,446)
        for i in range(2):
            c.advance([Reading("We have been waiting for",box)],i*.1)
        self.assertEqual(c.advance([Reading("for our friends.",box)],.25)[0].text,
                         "We have been waiting for our friends.")

    def test_no_partial_handoff(self):
        c=Continuity()
        box=(100,400,680,446)
        for i in range(2):
            c.advance([Reading("We have been waiting for",box)],i*.1)
        c.advance([Reading("the",box)],.22)
        self.assertEqual(c.advance([Reading("they left us.",box)],.3)[0].text,"they left us.")

    def test_transient_timeout_backoff(self):
        from unittest.mock import Mock,patch
        from local_mt import LocalMT
        mt=LocalMT()
        self.addCleanup(mt.executor.shutdown)
        mt.status="混元对白"
        mt.server=Mock()
        mt.server.poll.return_value=None
        with patch("local_mt.clock",return_value=5),patch.object(mt,"generate",side_effect=TimeoutError):
            for _ in range(3):
                self.assertIsNone(mt.translate("I need some help."))
            self.assertIsNone(mt.begin("I need some help."))
            mt.server.terminate.assert_not_called()
        with patch("local_mt.clock",return_value=30),patch.object(mt,"generate",return_value="我需要帮助。"):
            f=mt.begin("I need some help.")
            self.assertEqual(f.result(2),"我需要帮助。")
            self.assertEqual(mt.errors,0)

    def test_report_permissions_no_recording_claim(self):
        from ev_status import CaptureStatus
        from unittest.mock import Mock,patch
        status=CaptureStatus()
        layers=Mock(windows={1:Mock(shown=True),2:Mock(shown=True)})
        manual=Mock(shown=False)
        with patch("ev_status.read",side_effect=[0,0,17,None]):
            status.inspect("录入双语",layers,manual)
            self.assertIn("成片需回看",status.describe("录入双语"))
            self.assertIn("等待",status.describe("只录游戏"))
            status.inspect("录入双语",layers,manual)
            self.assertIn("异常",status.describe("录入双语"))
            self.assertEqual(status.errors,1)

    def test_literal_controls(self):
        from quality32 import idioms
        for s in ["She spilled the beans on the table.","He is running the show on TV.",
                  "The boat turned left.","Room 0K","Temperature 0K"]:
            self.assertEqual(idioms(s),s)

    def test_direction_and_equipment(self):
        from quality32 import phrase
        self.assertEqual(phrase("They must stay close to her."),"他们必须跟紧她。")
        self.assertEqual(phrase("Stay close to us!"),"跟紧我们！")
        self.assertIsNone(phrase("Don't stay close to them."))
        self.assertEqual(phrase("Our generator won't start."),"我们的发电机启动不了。")
        self.assertIsNone(phrase("The meeting won't start."))
        self.assertIsNone(clean("Stay close to her!","和她保持距离！"))
