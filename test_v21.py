"""Reproducers for quick dialogue and independent UI. No game access."""
from unittest import TestCase
from unittest.mock import patch, Mock
from engines import Reading, Translator, term, TOKEN
from pipeline import Pipeline
from regions import Scene


def line(text,y=560,x=390):
    return Reading(text,(x,y,x+430,y+30))


class Tracks(TestCase):
    def setUp(self):
        with patch("pipeline.Worker",side_effect=[Mock(),Mock()]):
            self.p=p=Pipeline()
        p.global_mode=True
        p.recognize.receive.return_value=[]
        p.translate.receive.return_value=[]
        self.a=line("We need a spark plug.")
        self.b=line("Get back inside.",528)
        p.cache.update({self.a.text:"我们需要火花塞。",self.b.text:"回屋去。"})

    def show(self,t,*blocks):
        self.p.observe(Scene(blocks),t)
        self.p.pump(t)
        return [r.text for _,r,_ in self.p.outputs()]

    def test_replaced_row(self):
        self.assertEqual(self.show(0,self.a),[self.a.text])
        for t in (.12,.24,.36):
            self.assertEqual(self.show(t,self.b),[self.b.text])

    def test_two_real_lines_stay_separate(self):
        self.show(0,self.a)
        self.assertCountEqual(self.show(.12,self.b,self.a),[self.a.text,self.b.text])
        self.assertCountEqual(self.show(.24,self.a,self.b),[self.a.text,self.b.text])

    def test_shift_does_not_consume_neighbour(self):
        c=line("Elsewhere",300,50)
        self.p.cache[c.text]="别处"
        self.show(0,c,self.a)
        self.assertCountEqual(self.show(.12,c,self.b),[c.text,self.b.text])

    def test_recovered_miss(self):
        self.show(0,self.a)
        self.assertEqual(self.show(.12),[self.a.text])
        self.assertEqual(self.show(.24,self.a),[self.a.text])
        self.show(.36)
        self.p.pump(.8)
        self.assertFalse(self.p.outputs())
        self.assertEqual(self.show(.9,self.a),[self.a.text])

    def test_superseded_late_batch(self):
        p=self.p
        self.show(0,line("We're leaving now."))
        key,_=p.translate.send.call_args.args
        self.show(.10,self.a)
        self.show(.20,self.b)
        p.translate.receive.return_value=[(key,["迟到的旧句"],None)]
        p.pump(.22)
        self.assertEqual([s for _,_,s in p.outputs()],["回屋去。"])
        self.assertNotIn("We're leaving now.",p.cache)

    def test_important_words_do_not_wait(self):
        for left,right in (("I would follow Lee.","I would follow Ben."),
                           ("We should turn left.","We should turn right."),
                           ("You should keep 11 keys.","You should keep 10 keys."),
                           ("We need to leave.","We need not leave.")):
            self.p.reset()
            self.p.cache[left]="旧译"
            self.show(0,line(left))
            self.assertFalse(self.show(.12,line(right)))

    def test_item_shortcut(self):
        self.show(0,line("[E] Spark Plug"))
        self.assertEqual(self.p.outputs()[0][2],"[E] 火花塞")
        self.p.translate.send.assert_not_called()

    def test_punctuation_short_reply(self):
        self.show(0,line("Go!"))
        self.assertTrue(self.p.translate.send.called or self.p.outputs())


class LayersInMotion(TestCase):
    def test_swap_without_mid_update_collision(self):
        from PIL import Image
        from bench_v21 import VirtualOverlay
        from interface import Layers
        img=Image.new("RGBA",(160,40))
        items=[(1,line("A"),"甲"),(2,line("B"),"乙")]
        v=VirtualOverlay
        v.overlaps=0
        layers=Layers()
        self.addCleanup(layers.close)
        with patch("interface.d.Overlay",v),patch("interface.arrange") as arrange:
            arrange.return_value={1:(img,100,10),2:(img,100,80)}
            layers.update(items,(),(1280,720),(0,0),25,78)
            arrange.return_value={2:(img,100,10),1:(img,100,80)}
            layers.update(items,(),(1280,720),(0,0),26,78)
            self.assertEqual(v.overlaps,0)
            self.assertEqual(len(v.live),2)


class Vocabulary(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tr=Translator()

    def test_items_batch_and_single(self):
        for s in ("Spark Plug","SPARK PLUG","Sparkplug","Spark Plugs","spark-plug","[E] Spark Plug",
                  "Look at the spark plug","Take a spark plug.","We need a spark plug."):
            for value in (self.tr(s),self.tr([s])[0]):
                self.assertIn("火花塞",value or "",s)
                self.assertCountEqual(TOKEN.findall(s),TOKEN.findall(value))
        for s in ("fire hydrant","FIRE HYDRANTS","Fire Hydrant"):
            self.assertIn("消防栓",self.tr(s))
        self.assertIn("扳手",self.tr(["Use a wrench."])[0])

    def test_no_substring_substitution(self):
        for s in ("Plug in the cable.","unplug","Plug","sparks","a battery of tests","spark plughole"):
            self.assertIsNone(term(s))
        self.assertIn("不",self.tr("I don't trust him."))

    def test_dialogue_and_keys(self):
        got=self.tr("Don't take the wrench.")
        self.assertRegex(got,"不|别")
        self.assertIn("扳手",got)
        self.assertIn("手电",self.tr("Pick up the flashlight"))
        self.assertIn("钥匙",self.tr("Find the car keys."))
        self.assertIn("[Q]",self.tr("[Q] Fire Hydrant"))
        self.assertEqual(self.tr("SPARK PLUG (E)"),"火花塞 (E)")

    def test_ocr_brackets_need_context(self):
        from vocabulary import fix_key
        self.assertEqual(fix_key("[El FUSE BOX"),"[E] FUSE BOX")
        self.assertEqual(fix_key("[El Paso"),"[El Paso")
        self.assertEqual(fix_key("[F] Spark Plug"),"[F] Spark Plug")

    def test_english_echo_gets_one_retry(self):
        tr=Translator.__new__(Translator)
        tr.words={}
        tr.infer=Mock(return_value=["I will stay"])
        self.assertEqual(tr(["I will stay"]),[None])
        self.assertEqual(tr.infer.call_count,2)
        self.assertEqual(self.tr("Steam"),"Steam")

    def test_speaker_and_battery_context(self):
        self.assertEqual(self.tr("Lee: How are you?").split("：")[0],"Lee")
        self.assertIn("没电",self.tr("Your car battery is dead."))
        self.assertNotIn("没电",self.tr("The tree is dead."))

    def test_new_grammar_is_not_a_partial_match(self):
        self.assertIsNone(term("Take the wrench to the garage"))
        self.assertIsNone(term("I don't need the car keys anymore."))
        self.assertIn("不需要",self.tr("I don't need the car keys."))
        self.assertIn("3",self.tr("Collect 3 spark plugs."))
        self.assertIn("火花塞",self.tr("I found the spark plug."))
        self.assertIn("备胎",self.tr("She left the spare tire by the well."))

    def test_grammatical_continuation(self):
        from bench_v21 import frame
        from engines import Recognizer
        ocr=Recognizer()
        for idx,subject in [(7,"Don't leave me here."),(23,"She is safe now.")]:
            result=ocr((frame(idx,False),True))
            self.assertEqual([r.text for r in result.blocks if r.box[1]>400],[subject])
            if idx==23:
                self.assertEqual(len(result.blocks),5)
