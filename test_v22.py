"""v2.2 contract tests. All text and pixels are synthetic."""
from unittest import TestCase
from unittest.mock import Mock,patch
from engines import Reading, Translator, term
from pipeline import Pipeline
from regions import Scene


def row(s,y=510):
    return Reading(s,(180,y,640,y+32))


class Continuous(TestCase):
    def setUp(self):
        with patch("pipeline.Worker",side_effect=[Mock(),Mock()]):
            self.p=p=Pipeline()
        p.global_mode=True
        p.recognize.receive.return_value=[]
        p.translate.receive.return_value=[]
        p.cache.update({"Go now.":"快走。","I can help.":"我能帮忙。","Run!":"快跑！","Stay!":"留步！"})

    def frame(self,t,*lines):
        p=self.p
        p.observe(Scene(tuple(row(s,510+j*50) for j,s in enumerate(lines))),t)
        p.pump(t)
        return [z for _,_,z in p.outputs()]

    def test_scroll(self):
        self.assertEqual(self.frame(0,"Go now."),["快走。"])
        for t,s in [(.1,"I"),(.2,"I can"),(.32,"I can he")]:
            self.assertEqual(self.frame(t,"Go now. "+s),["快走。"])
        self.assertEqual(self.frame(.4,"Go now. I can help."),["快走。我能帮忙。"])
        self.assertEqual(self.frame(.5,"Go now. I can help. Run!"),["快走。我能帮忙。快跑！"])
        self.assertEqual(self.frame(.6,"I can help. Run!"),["我能帮忙。快跑！"])
        self.assertEqual(self.frame(.7,"Stay!"),["留步！"])
        self.p.translate.send.assert_not_called()

    def test_parallel_answer(self):
        self.assertCountEqual(self.frame(0,"Go now. I","Stay!"),["快走。","留步！"])
        self.assertCountEqual(self.frame(.2,"Go now. I can help.","Stay!"),["快走。我能帮忙。","留步！"])

    def test_inflight_survives_append_but_not_replacement(self):
        p=self.p
        self.frame(0,"Where are they?")
        key,_=p.translate.send.call_args.args
        self.frame(.1,"Where are they? We")
        p.translate.receive.return_value=[(key,["他们在哪？"],None)]
        self.assertEqual(self.frame(.2,"Where are they? We need"),["他们在哪？"])
        p.translate.receive.return_value=[]
        self.frame(.3,"Where are they? We need water.")
        key,_=p.translate.send.call_args.args
        p.translate.receive.return_value=[(key,["迟到"],None)]
        self.assertEqual(self.frame(.4,"Run!"),["快跑！"])

    def test_duplicate_and_reset(self):
        self.assertEqual(self.frame(0,"Run! Run!"),["快跑！快跑！"])
        self.p.reset()
        self.assertFalse(self.p.outputs())

    def test_scroll_between_rows(self):
        self.frame(0,"Go now.","Run!")
        self.assertCountEqual(self.frame(.12,"Run!","Stay!"),["快跑！","留步！"])
        self.assertEqual(self.frame(.24,"Run!","Run!"),["快跑！","快跑！"])

    def test_manual(self):
        p=self.p
        p.global_mode=False
        p.observe(row("Go now. I"),0)
        p.pump(0)
        self.assertEqual(p.dialogue.shown()[1],"快走。")

    def test_missing_or_late_question_never_clears_reply(self):
        self.p.cache["Can you help?"]="你能帮忙吗？"
        for j,text in enumerate(["Can you help?","Can you help","Can you help?","CAN YOU HELP? I"]):
            self.assertEqual(self.frame(j*.12,text),["你能帮忙吗？"])
        self.p.cache["He knows"]="他知道"
        self.frame(1,"He knows")
        self.assertEqual(self.frame(1.1,"He knows!"),["他知道！"])

    def test_split_while_inflight(self):
        p=self.p
        self.frame(0,"Go now. Is the road safe?")
        key,_=p.translate.send.call_args.args
        p.translate.receive.return_value=[(key,["路上安全吗？"],None)]
        self.assertEqual(self.frame(.1,"Go now.","Is the road safe?"),["快走。","路上安全吗？"])
        self.assertEqual(p.translate.send.call_count,1)

    def test_join_while_inflight(self):
        p=self.p
        self.frame(0,"Go now.","Is the road safe?")
        key,_=p.translate.send.call_args.args
        p.translate.receive.return_value=[(key,["路上安全吗？"],None)]
        self.assertEqual(self.frame(.1,"Go now. Is the road safe?"),["快走。路上安全吗？"])
        self.assertEqual(p.translate.send.call_count,1)

    def test_no_duplicate_when_two_rows_merge(self):
        self.frame(0,"Go now.","Run!")
        self.assertEqual(self.frame(.1,"Go now. Run!"),["快走。快跑！"])
        self.assertEqual(self.frame(.2,"Go now. Run!"),["快走。快跑！"])

    def test_swapped_name_cannot_inherit_ticket(self):
        p=self.p
        self.frame(0,"Go now. We need Ben.")
        key,_=p.translate.send.call_args.args
        p.translate.receive.return_value=[(key,["我们需要本。"],None)]
        self.assertEqual(self.frame(.1,"Go now.","We need Lee."),["快走。"])

    def test_sign(self):
        for i,s in enumerate(("TV ST","TV STO","TV STOR","TV ST")):
            self.assertEqual(self.frame(i*.2,s),[])
            self.p.pump(i*.2+.16)
        self.p.translate.send.assert_not_called()
        self.assertEqual(self.frame(1,"TV STORE"),["电视机店"])

    def test_genuine_key_not_a_sign(self):
        self.assertEqual(self.frame(0,"[E] Spark Plug","Run!"),["[E] 火花塞","快跑！"])

    def test_small_moving_fragments_and_clear_button(self):
        from PIL import Image
        p=self.p
        p.last=Image.new("L",(2560,1586))
        for j,s in enumerate(("CERY ST","qtTURE ST","ANVZ","cPRT","xbTT")):
            p.observe(Scene((Reading(s,(12+j*6,150,103+j*6,170)),row("Run!"))),j*.15)
            p.pump(j*.15+.09)
        p.translate.send.assert_not_called()
        self.assertEqual(self.frame(1,"Grocery Store"),["杂货店"])

    def test_drop_before_answer_does_not_flash(self):
        p=self.p
        self.frame(0,"What's going on?")
        key,_=p.translate.send.call_args.args
        self.frame(.1)
        p.translate.receive.return_value=[(key,["怎么了？"],None)]
        p.pump(.12)
        self.assertFalse(p.outputs())
        p.translate.receive.return_value=[]
        self.assertEqual(self.frame(.15,"What's going on?"),["怎么了？"])

    def test_dropped_boundary_during_reveal(self):
        self.frame(0,"Go now. I")
        self.assertEqual(self.frame(.1,"Go now I can"),["快走。"])
        self.assertEqual(self.frame(.2,"Go now. I can help."),["快走。我能帮忙。"])
        self.assertEqual(self.frame(.3,"Stay!"),["留步！"])

    def test_middle_stop_lost_during_third_sentence(self):
        self.frame(0,"Go now. I can help. R")
        self.assertEqual(self.frame(.1,"Go now. I can help Run!"),["快走。我能帮忙。快跑！"])
        self.assertEqual(self.frame(.2,"Go now I can help Run!"),["快走。我能帮忙。快跑！"])
        self.assertEqual(self.frame(.3,"Go now I can help Run! Stay!"),["快走。我能帮忙。快跑！留步！"])
        self.p.translate.send.assert_not_called()

    def test_missing_stop_does_not_reuse_changed_words(self):
        self.frame(0,"Go now. I can help. Run!")
        self.assertNotIn("我能帮忙。","".join(self.frame(.1,"Go now. I can help nobody.")))
        self.assertEqual(self.frame(.2,"Stay!"),["留步！"])

    def test_small_quote_is_recovered_from_pixels_not_history(self):
        from bench_v22 import canvas
        from engines import Recognizer
        ocr=Recognizer()
        old=(510,589,770,619)
        img=canvas(['"Help!"'],28,192)
        self.assertIn('"Help!"',[r.text for r in ocr((img,True,(old,))).blocks])
        self.assertFalse(ocr((canvas([]),True,(old,))).blocks)

    def test_quote_and_number_camera(self):
        from bench_wrap import render
        from engines import Recognizer
        ocr=Recognizer()
        self.assertEqual([b.text for b in ocr((render(["TV","STORE"]),True)).blocks],["TV STORE"])
        self.assertEqual([b.text for b in ocr((render(["Room 11"]),True)).blocks],["Room 11"])

    def test_late_digit_and_speaker_change(self):
        self.frame(0,"Room 11. Run!")
        self.assertEqual(self.frame(.13,"Room 12. Run!"),["12号房。快跑！"])
        self.assertEqual(self.frame(.28,"Stay!"),["留步！"])

    def test_early_switch_late_batch_does_not_restore_caption(self):
        self.frame(0,"Where did they go? There is a light.")
        p=self.p
        key,_=p.translate.send.call_args.args
        p.reset()
        p.translate.receive.return_value=[(key,["甲","乙"],None)]
        self.assertEqual(self.frame(.17,"Run!"),["快跑！"])


class Boundaries(TestCase):
    def test_second_read(self):
        import asyncio
        from PIL import Image
        from engines import Recognizer
        src=Image.new("L",(800,720))
        rec=Recognizer()
        with patch.object(rec,"read",return_value=row('He said "Wait."')) as other:
            result=asyncio.run(rec.verify_quotes(src,row('He said 11Wait.11')))
            self.assertEqual(result.text,'He said "Wait."')
            asyncio.run(rec.verify_quotes(src,row('Room 11')))
            other.assert_awaited_once()

    def test_split(self):
        from text_rules import sentences
        for a in ("Mr. Lee is here.","Dr. Green is fine.","We need 3.5 liters.",
                  "He was in the U.S. Army.",'He said "Run!"',"Wait... wait.","Is it v2.1?","Really?!"):
            self.assertEqual(sentences(a+" Go now."),[a,"Go now."])
        self.assertEqual(sentences("I saw Dr."),["I saw Dr."])

    def test_semantics(self):
        for s in ("TV Store","TV STORE","tv-store","Tv store"):
            self.assertEqual(term(s),"电视机店")
        self.assertEqual(term("Room 11"),"11号房")
        self.assertNotIn("店",term("data store") or "")
        self.assertIsNone(term("They store their supplies."))

    def test_exit_as_place_and_as_action(self):
        self.assertEqual(term("Where is the exit?"),"出口在哪儿？")
        self.assertEqual(term("Where's the train station?"),"火车站在哪儿？")
        self.assertEqual(term("Where are the keys?"),"钥匙在哪儿？")
        self.assertEqual(term("Exit"),"退出")
        self.assertIsNone(term("Where is the girl who found my keys?"))

    def test_commands_and_quoted_speech(self):
        self.assertEqual(term("Store the water."),"把水存起来。")
        self.assertEqual(term("Store some fuel."),"储存一些燃料。")
        self.assertEqual(term('"Help!"'),"“救命！”")
        self.assertEqual(term("Wait..."),"等等……")
        self.assertEqual(term('He said "Wait."'),"他说：“等等。”")
        self.assertIsNone(term("Store their supplies outside."))
        self.assertIsNone(term("Don't store that water."))

    def test_number_guard(self):
        from text_rules import reconcile_quotes
        self.assertEqual(reconcile_quotes('He said 11Wait.11','He said "Wait."'),'He said "Wait."')
        for s in ("11:30","Room 11","11 apples","11%","[F11]","$11","Chapter 11","Version 1.11"):
            self.assertEqual(reconcile_quotes(s,s.replace("11",'"')),s)
        self.assertEqual(reconcile_quotes('11Wait.11','"Walk."'),'11Wait.11')
