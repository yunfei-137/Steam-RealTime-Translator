"""Regression cases for window safety, fragment repair, layout and session telemetry."""
import os
from time import perf_counter,sleep
from pathlib import Path
import unittest
from unittest.mock import patch,Mock
from PIL import Image
from engines import Reading,Recognizer,Translator
from pipeline import Pipeline
import desktop as d
from interface import arrange, intersects

# Optional local attachments. No machine-specific file names in the repository.
SAMPLES=[Path(os.environ.get(f"YINGCI_SAMPLE_{i}",f".local/sample-{i}.png"))
         for i in (1,2)]


class WindowTests(unittest.TestCase):
    def test_clip_visible_client(self):
        screens=[(0,0,2560,1600)]
        self.assertEqual(d.visible_area((1,38,2561,1638),screens),(1,38,2560,1600))
        self.assertEqual(d.visible_area((-20,-10,700,600),screens),(0,0,700,600))
        self.assertIsNone(d.visible_area((-200,-200,-20,-20),screens))
        self.assertEqual(d.visible_area((-900,60,120,900),[(-1280,0,0,1024)]+screens),
                         (-900,60,120,900))
        # A gap in the virtual desktop must never be treated as a visible region.
        self.assertEqual(d.visible_area((-900,60,120,900),[(-1280,0,-100,1024)]+screens),
                         (-900,60,-100,900))

    def test_invalid_choices(self):
        self.assertFalse(d.selectable("DWM Notification Window",True,(0,0,0,0)))
        self.assertFalse(d.selectable("Other",False,(0,0,0,0)))
        self.assertTrue(d.selectable("Telltale Games",True,(0,0,0,0)))

    def test_session(self):
        with patch("pipeline.Worker"):
            p=Pipeline()
            p.ocr_count=p.frames=p.translation_count=10
            p.new_session()
            self.assertEqual((p.ocr_count,p.frames,p.translation_count),(0,0,0))


class Recognition(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ocr=Recognizer()
        cls.tr=Translator()

    def sample(self,i):
        if not SAMPLES[i].exists():
            self.skipTest("Original local attachment unavailable")
        with Image.open(SAMPLES[i]) as im:
            scene=self.ocr((im.convert("L"),True))
            blocks=sorted((b for b in scene.blocks if b.box[1]>1040),key=lambda b:b.box[1])
            return im.size,blocks

    def test_dialogue(self):
        size,blocks=self.sample(0)
        self.assertEqual([b.text for b in blocks],["Good, want to go have a look around outside?"])
        zh=self.tr(blocks[0].text)
        self.assertIn("外",zh)
        self.assertIn("看",zh)

    def test_choices(self):
        size,blocks=self.sample(1)
        texts=[b.text for b in blocks]
        self.assertEqual(texts,["We need to clear the streets so we can get out there.",
                                "What's everyone like in there?","Go back inside","Exit"])
        translations=self.tr(texts)
        self.assertNotIn("喜欢",translations[1])
        self.assertIn("回",translations[2])
        self.assertNotIn("离开那里",translations[0])
        self.assertEqual(translations[3],"退出")

    def test_unseen_commands(self):
        self.assertIn("栅栏",self.tr("A Peek over the fence (E)"))
        self.assertIn("(E)",self.tr("A Peek over the fence (E)"))
        self.assertIn("喜欢",self.tr("What does she like?"))
        self.assertNotIn("喜欢",self.tr("What's she like?"))
        self.assertIn("回",self.tr("Go back outside"))
        self.assertRegex(self.tr("Do not go back inside."),r"不|别|禁止")

    def test_other_dialogue(self):
        from PIL import ImageDraw,ImageFont
        frame=Image.new("L",(1480,760),32)
        draw=ImageDraw.Draw(frame)
        face=ImageFont.truetype("segoeuib.ttf",32)
        expected=["Can we get to the hospital before dark?", "Leave the keys here.", "Open the map"]
        for word,point,color in zip(expected,[(330,510),(95,120),(1000,120)],[155,230,170]):
            draw.text(point,word,fill=color,font=face)
        self.assertCountEqual([r.text for r in self.ocr((frame,True)).blocks],expected)



    def test_column(self):
        size,blocks=self.sample(1)
        items=list(zip(range(4),blocks,["我们得先把街上清理干净，才能出去。","里面的人都怎么样？","回到里面去","退出"]))
        boxes=[b.box for b in blocks]
        plans=arrange(items,boxes,size,26,78)
        self.assertEqual(len(plans),4)
        self.assertEqual(len(set(x for img,x,y in plans.values())),1)
        for i,b in enumerate(blocks):
            img,x,y=plans[i]
            self.assertLess(abs(y+img.height/2-(b.box[1]+b.box[3])/2),2)
            rect=x,y,x+img.width,y+img.height
            self.assertFalse(any(intersects(rect,a) for a in boxes))
            boxes.append(rect)


class Diagnostics(unittest.TestCase):
    def test_retention(self):
        from diagnostics import Timeline
        t=Timeline()
        t.change("covered",1)
        t.change("live",60)
        t.prune(62)
        self.assertEqual(len(t.events),1)
        self.assertIn("遮挡",t.last_error)

    def test_selection_stale_pid(self):
        from main import App
        with patch.object(d.user,"IsWindow",return_value=1),patch.object(d,"pid",return_value=31):
            self.assertFalse(App.valid(Mock(target=8,process=40)))


class FullReplay(unittest.TestCase):
    @unittest.skipUnless(all(p.exists() for p in SAMPLES),"Local attachments unavailable")
    def test_real_workers_and_layout(self):
        """Whole unmodified attachments including panel, real worker inboxes."""
        p=Pipeline()
        p.global_mode=True
        self.addCleanup(p.close)
        def wait(predicate):
            stop=perf_counter()+15
            while not predicate():
                p.pump()
                self.assertLess(perf_counter(),stop)
                sleep(.01)
        wait(lambda:p.ready)
        for sample,count in zip(SAMPLES,(1,4)):
            p.new_session()
            with Image.open(sample) as src:
                frame=src.convert("L")
            with patch.object(p.translate,"send",wraps=p.translate.send) as send:
                p.frame(frame,perf_counter())
                wait(lambda:len([s for _,s,_ in p.outputs() if s.box[1]>1040])==count)
                sent=[text for call in send.call_args_list for text in call.args[1]]
            plans=arrange(p.outputs(),p.reserved(),frame.size,26,78)
            entries=[(i,s,zh) for i,s,zh in p.outputs() if s.box[1]>1040]
            self.assertEqual(len(entries),count)
            for i,s,zh in entries:
                self.assertIn(s.text,sent)
                self.assertRegex(zh,"[一-鿿]")
                self.assertIn(i,plans)
            if count==1:
                self.assertIn("want to go have a look",entries[0][1].text)
            else:
                self.assertEqual(len({plans[i][1] for i,_,_ in entries}),1)
                self.assertFalse(any("喜欢" in zh for _,_,zh in entries))
            p.reset()
            self.assertEqual(p.outputs(),[])
