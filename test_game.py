"""Offline regression checks; no desktop capture or global input."""
from threading import Event, Thread
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont
import desktop as d
from interface import layout
from pipeline import Dialogue, Pipeline
from engines import Reading, Translator, Recognizer, TOKEN


def line(source):
    return Reading(source,(5,10,245,35))


class FlowTests(unittest.TestCase):
    def test_late_response(self):
        flow=Dialogue()
        flow.read(line("First"),0)
        id1,_=flow.due(.2)
        release=Event()
        accepted=[]
        def slow():
            release.wait(1)
            accepted.append(flow.accept(id1,"旧句"))
        thread=Thread(target=slow)
        thread.start()
        flow.read(line("Second"),.25)
        id2,_=flow.due(.45)
        self.assertTrue(flow.accept(id2,"新句"))
        release.set()
        thread.join()
        self.assertEqual(accepted,[False])
        self.assertEqual(flow.output,"新句")

    def test_typing_and_cache(self):
        flow=Dialogue()
        for i,text in enumerate(["T","Th","The","The river"]):
            flow.read(line(text),i/10)
            self.assertIsNone(flow.due(i/10+.095))
        ticket,_=flow.due(.5)
        flow.read(line("The river"),.55)
        self.assertIsNone(flow.due(.6))
        self.assertTrue(flow.accept(ticket,"小河"))
        flow.read(None,.7)
        self.assertIsNone(flow.output)
        flow.read(line("The river"),.8)
        self.assertIsNone(flow.due(1))
        self.assertEqual(flow.output,"小河")

    def test_pause_discards_work(self):
        flow=Dialogue()
        flow.read(line("Hello"),0)
        ticket,_=flow.due(.2)
        flow.reset()
        self.assertFalse(flow.accept(ticket,"迟到"))
        self.assertIsNone(flow.output)

    def test_black_and_timeout(self):
        with patch("pipeline.Worker") as mock:
            worker=mock.return_value
            worker.receive.return_value=[]
            pipe=Pipeline()
            black=Image.new("L",(80,80))
            pipe.frame(black,0)
            self.assertEqual(pipe.ocr_count,0)
            with self.assertRaisesRegex(RuntimeError,"黑屏"):
                pipe.frame(black,3.1)
            pipe.reset()
            pipe.dialogue.read(line("Pending"),4)
            pipe.pump(4.2)
            with self.assertRaisesRegex(RuntimeError,"翻译超时"):
                pipe.pump(13)

    def test_model_not_found(self):
        with patch("engines.verified",return_value=False):
            with self.assertRaisesRegex(RuntimeError,"安装依赖"):
                Translator()

    def test_placement(self):
        def place(box, spare=None):
            return layout("湖边有一座村庄。",box,(760,400),spare,24,70)
        img,x,y=place((24,38,220,75))
        self.assertGreater(y,75)
        img,x,y=place((24,350,220,385))
        self.assertLess(y+img.height,350)
        self.assertEqual(place((12,10,300,392),(310,32,720,148))[1:],(310,32))
        with self.assertRaisesRegex(RuntimeError,"备用区"):
            place((12,10,300,392))
        self.assertLessEqual(d.panel("这是需要折行的中文。" * 4,24,80,190).width,190)

    def test_placeholder_fallback(self):
        translator=Translator.__new__(Translator)
        translator.translate=lambda text:"缺少占位符"
        result=translator("Find {name} and 4 more.")
        self.assertEqual(TOKEN.findall(result),["{name}","4"])


class LocalEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.translate=Translator()

    def test_placeholder_types(self):
        for s in ("Press [Space] to continue.","You have {count} coins.",
                  "Find 17 flowers and 2 mushrooms.","Exit in %d seconds."):
            with self.subTest(s=s):
                out=self.translate(s)
                self.assertRegex(out,"[一-鿿]")
                self.assertCountEqual(TOKEN.findall(s),TOKEN.findall(out))

    def test_multiline_and_blank(self):
        ocr=Recognizer()
        im=Image.new("L",(850,160),20)
        self.assertIsNone(ocr(im))
        ImageDraw.Draw(im).multiline_text((18,18),"A storm is coming.\nWe should leave now.",
                      font=ImageFont.truetype("segoeui.ttf",30),fill=255)
        read=ocr(im)
        self.assertEqual(read.text,"A storm is coming. We should leave now.")
        self.assertGreater(read.box[3]-read.box[1],40)
        self.assertRegex(self.translate(read.text),"暴风雨|风暴")


if __name__=="__main__":
    unittest.main()
