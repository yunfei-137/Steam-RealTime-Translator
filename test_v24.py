from unittest import TestCase
from unittest.mock import Mock,patch
from quality24 import clean,spoken
from local_mt import LocalMT
from engines import Translator,Reading
from window_feed import crop_rect
from continuity import Continuity


class Capture(TestCase):
    def test_client_crop(self):
        g=(-900,50,800,600)
        frame=(-901,20,-99,651)
        area=(-700,100,-300,500)
        self.assertEqual(crop_rect(frame,g,area,(802,631)),(201,80,601,480))
        self.assertEqual(crop_rect(frame,g,area,(800,600)),(200,50,600,450))
        with self.assertRaises(ValueError):
            crop_rect(frame,g,area,(1920,1080))
        with self.assertRaises(ValueError):
            crop_rect(frame,g,(-905,100,-300,500),(800,600))

    def test_affinity(self):
        import desktop
        overlay=desktop.Overlay.__new__(desktop.Overlay)
        overlay.hwnd=1
        with patch.object(desktop.user,"SetWindowDisplayAffinity",return_value=1) as flag:
            overlay.recordable(True)
            flag.assert_called_with(1,0)
            overlay.recordable(False)
            flag.assert_called_with(1,17)


class Quality(TestCase):
    def test_invalid_model_glyphs(self):
        s="Your car is outside."
        t=Translator.__new__(Translator)
        meta=t.prepare(s)[1]
        for c in ["\u200b","\ufffd","\ue000","▁","□","<unk>","{PLACE}","__NAME__"]:
            b=LocalMT()
            b.server=Mock()
            b.server.poll.return_value=None
            b.status="混元对白"
            value="你的车"+c+"在外面。"
            b.generate=Mock(return_value=value)
            self.assertIn(b.translate(s),[None,"你的车在外面。"])
            try: out=t.finish(value,meta)
            except RuntimeError:continue
            self.assertEqual(out,"你的车在外面。")

    def test_legitimate(self):
        for value in ["按 [E]","“Rose”有 11 个。","□ 50%","Alex 与 Lee","USB-C"]:
            self.assertEqual(clean(value,value),value)

    def test_font_and_cache(self):
        from pipeline import Pipeline
        from quality24 import missing_glyph
        from regions import Scene
        with patch("pipeline.Worker",side_effect=[Mock(),Mock()]):
            pipe=Pipeline()
        pipe.global_mode=True
        pipe.recognize.receive.return_value=pipe.translate.receive.return_value=[]
        text="Four friends arrived."
        pipe.cache[text]="坏"+chr(0xfffd)
        pipe.observe(Scene((Reading(text,(30,490,500,530)),)),.1)
        pipe.pump(.2)
        self.assertNotIn(text,pipe.cache)
        self.assertFalse(pipe.outputs())
        self.assertTrue(pipe.translate.send.called)
        if missing_glyph(chr(0x1fae0)):
            self.assertIsNone(clean(text,"译文"+chr(0x1fae0)))
        self.assertFalse(missing_glyph("□"))

    def test_alternate_subjects(self):
        for text,expected in [("He must hide.","他必须躲起来。"),("They have to turn back!","他们得往回走！"),
                              ("The radio is in the kitchen.","收音机在厨房里。")]:
            self.assertEqual(spoken(text),expected)
        self.assertIsNone(spoken("He must hide the evidence."))

    def test_subject_does_not_flash(self):
        from pipeline import Pipeline
        from regions import Scene
        with patch("pipeline.Worker",side_effect=[Mock(),Mock()]):
            p=Pipeline()
        p.global_mode=True
        p.recognize.receive.return_value=p.translate.receive.return_value=[]
        p.cache.update({"Look!":"看！","There":"那边","There!":"那边！"})
        def show(s,now):
            p.observe(Scene((Reading(s,(30,450,650,490)),)),now)
            p.pump(now)
            return [z for _,_,z in p.outputs()]
        self.assertEqual(show("Look! There",.1),["看！"])
        self.assertEqual(show("Look! There",.2),["看！"])
        p.reset()
        self.assertEqual(show("Look! There!",.6),["看！那边！"])

    def test_grammar(self):
        self.assertIn("开着",spoken("Leave the fan on."))
        self.assertIn("打开",spoken("Switch the fan on."))
        self.assertIsNone(spoken("We left the fan on the table."))
        self.assertIsNone(spoken("You have my back against the wall."))

    def test_voice_cut_and_growth(self):
        for i in range(10):
            f=Continuity()
            def row(s):return Reading(s,(35,480,420,510))
            a=row("We will have to repair")
            for now in (.01,.12):
                f.advance([a],now,[(1,2)])
            end=row(["the bell.","a gate.","the farm.","our car.","my truck."][i%5])
            values=f.advance([end],.23,[(2,1)] if i<5 else [(1,2)],cut=i>=5)
            self.assertEqual(values,[end])
        f=Continuity()
        for now in (.01,.12):f.advance([a],now)
        self.assertEqual(f.advance([end],.2)[0].text,a.text+" "+end.text)
