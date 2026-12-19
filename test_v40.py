import unittest
from unittest.mock import Mock,patch
from PIL import Image
from engines import Reading,term
from pipeline import Pipeline,Track
from regions import Scene
from interface import arrange,intersects
from game_ink import broken

class GameTests(unittest.TestCase):
    def setUp(self):
        with patch('pipeline.Worker',side_effect=[Mock(),Mock()]):
            self.p=Pipeline()
        self.p.global_mode=self.p.walking=True
        self.p.last=Image.new('L',(2560,1565))

    def test_multisentence(self):
        t=Track({})
        read=lambda s:Reading('Wait here. '+s,(100,400,550,450))
        t.update(read('It is dangerous.'),0)
        for child in t.parts:child.output='测试。'
        t.compose()
        for n in range(4):
            t.update(read('It is dan erous.'),n*.1)
            self.assertEqual(t.shown()[1],'测试。测试。')
        t.update(read('It is not dangerous.'),1)
        self.assertIn('not',t.reading.text)

    def test_choice_column_and_retirement(self):
        p=self.p
        group=(Reading('Stay here!',(1132,1098,1428,1148)),
               Reading("We will make it!",(1036,1169,1524,1217)),
               Reading('Thank you.',(1176,1241,1385,1282)))
        p.observe(Scene(group),1)
        self.assertEqual(len(p.choice_ids),3)
        for t in p.tracks.values():t.output='谢谢。'
        plans=arrange(p.outputs(),p.reserved(),p.last.size,26,78)
        self.assertEqual(len(plans),3)
        self.assertEqual(len(set(x for img,x,y in plans.values())),1)
        for img,x,y in plans.values():
            self.assertGreater(x,1638)
            self.assertFalse(any(intersects((x,y,x+img.width,y+img.height),r) for r in p.reserved()))
        p.observe(Scene((Reading('We will make it!',(598,1344,1280,1384)),)),1.1)
        self.assertEqual(len(p.tracks),1)
        self.assertFalse(p.choice_ids)

    def test_split(self):
        p=self.p
        p.observe(Scene((Reading('How are you doing?',(1071,1122,1483,1175)),
                         Reading('Things',(988,1189,1110,1239)),
                         Reading('ary, huh?',(1391,1185,1562,1247)),
                         Reading('You do -6',(985,1267,1148,1304)))),0)
        self.assertEqual([t.reading.text for t in p.tracks.values()],['How are you doing?'])
        self.assertTrue(any(x<1000 and r>1560 and y<1200<b for x,y,r,b in p.reserved()))

    def test_terms(self):
        self.assertEqual(term('Look At Alley'),'查看小巷')
        self.assertEqual(term('CLICK TO CONTINUE'),'点击继续')
        self.assertFalse(broken("We'll find them."))
        self.assertTrue(broken("They ar e lost."))

    def test_nested_suffix(self):
        from pipeline import unique_sources
        full=Reading("Our last chance is gone. It's gone.",(597,1345,1988,1436))
        tail=Reading("one. It's gone",(1501,1397,1815,1436))
        far=Reading(tail.text,(100,500,414,539))
        self.assertEqual(unique_sources([full,tail,far]),[full,far])

    def test_four_choices_and_partial_translation(self):
        p=self.p
        rows=tuple(Reading(s,(1130,1080+72*i,1430,1125+72*i)) for i,s in
                   enumerate(["Run away!","Take cover!","Stay here!","Wait for me."]))
        p.observe(Scene(rows),1)
        self.assertEqual(len(p.choice_ids),4)
        next(iter(p.tracks.values())).output='快跑！'
        plans=arrange(p.outputs(),p.reserved(),p.last.size,26,78)
        self.assertEqual(len(plans),1)
        self.assertGreater(next(iter(plans.values()))[1],1638)
        p.observe(Scene(()),1.1)
        self.assertEqual(p.outputs(),[])
