import unittest
from PIL import Image,ImageDraw,ImageFont
from pipeline import Pipeline
from engines import Recognizer,Reading
from unittest.mock import patch


class Regression(unittest.TestCase):
    def test_four_blocks(self):
        image=Image.new("L",(1280,720),25)
        draw=ImageDraw.Draw(image)
        for pos,s in [((48,45),'Find the missing train.'),((910,120),'Open map'),
                      ((154,341),'We should go.'),((154,492),'Wait here.')]:
            draw.text(pos,s,fill=255,font=ImageFont.truetype('segoeui.ttf',32))
        ocr=Recognizer()
        result=ocr((image,True)) if hasattr(ocr,"regions") else ocr(image)
        self.assertEqual(len(getattr(result,"blocks",[result])),4)

    def test_dropout(self):
        with patch("pipeline.Worker") as worker:
            worker.return_value.receive.return_value=[]
            p=Pipeline()
            r=Reading("We should go.",(100,100,300,140))
            p.dialogue.read(r,-1)
            i,_=p.dialogue.due(-.8)
            p.dialogue.accept(i,"我们该走了。")
            observe=getattr(p,"observe",p.dialogue.read)
            for now,result in [(.12,None),(.24,r),(.36,r)]:
                observe(result,now)
                p.pump(now)
                self.assertEqual(p.dialogue.output,"我们该走了。")
            self.assertEqual(p.translation_count,0)
            p.observe(None,.5)
            p.pump(.9)
            self.assertFalse(p.dialogue.output)
