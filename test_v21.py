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

    def test_completed_long_reply_only_gets_sixty_extra_ms_in_empty_region(self):
        p=self.p
        long=line("We need to leave here before the sun goes down.")
        p.cache[long.text]="我们得在日落之前离开。"
        self.show(0,long)
        self.show(.1)
        p.pump(.35)
        self.assertEqual(len(p.outputs()),1)
        p.pump(.39)
        self.assertFalse(p.outputs())
        self.show(.5,self.a)
        self.show(.6)
        p.pump(.85)
        self.assertFalse(p.outputs())
        self.show(1,long)
        self.show(1.1)
        self.assertEqual(self.show(1.35,self.b),[self.b.text])

    def test_interrupted_wrapped_line_needs_confirmation(self):
        p=self.p
        whole=Reading("We should get on the road before the sun goes down.",(200,500,740,584))
        p.cache[whole.text]="我们得趁日落前上路。"
        self.show(0,whole)
        self.assertEqual(self.show(.14,Reading("before the sun goes down.",(250,550,690,584))),[whole.text])
        self.assertEqual(self.show(.27,whole),[whole.text])
        self.assertEqual(self.show(.42,self.b),[self.b.text])

    def test_first_line_only_keeps_same_width_for_one_read(self):
        p=self.p
        whole=Reading("I want you to stay here and wait for everyone to get back.",(200,500,740,620))
        first=Reading("I want you to stay here",(200,500,740,534))
        p.cache[whole.text]="我希望你留在这儿，等大家回来。"
        self.show(0,whole)
        self.assertEqual(self.show(.14,first),[whole.text])
        self.assertEqual(self.show(.27,whole),[whole.text])
        self.assertEqual(self.show(.4,first),[whole.text])
        self.assertNotIn(whole.text,self.show(.54,first))

    def test_terminal_period_arriving_late_does_not_erase_caption(self):
        p=self.p
        head="They should get out of this place before sunset"
        p.cache[head]="他们得在日落前离开这里"
        self.show(0,line(head))
        self.show(.14,line(head+"."))
        self.assertEqual(p.outputs()[0][2],"他们得在日落前离开这里。")
        self.show(.26,line(head))
        self.assertEqual(p.outputs()[0][2],"他们得在日落前离开这里。")
        p.translate.send.assert_not_called()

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

    def test_growing_sentence_is_not_a_series_of_short_replies(self):
        for now,text in enumerate(("We should","We should head","We should head back",
                                   "We should head back before dark.")):
            self.show(now*.16,line(text))
            self.p.pump(now*.16+.10)
        jobs=[s for call in self.p.translate.send.call_args_list for s in call.args[1]]
        self.assertEqual(jobs,["We should head back before dark."])

    def test_fast_final_line_without_period_still_dispatches(self):
        self.show(0,line("Someone in"))
        self.show(.12,line("Someone in the house"))
        self.show(.24,line("Someone in the house"))
        self.p.pump(.32)
        self.assertIn("Someone in the house",self.p.translate.send.call_args.args[1])

    def test_unfinished_auxiliary_does_not_take_the_next_sentence_slot(self):
        for prefix in ("We have","I didn't","She would"):
            self.p.reset()
            self.p.translate.send.reset_mock()
            self.show(0,line(prefix))
            self.show(.16,line(prefix))
            self.p.pump(.30)
            self.p.translate.send.assert_not_called()
            self.show(.32,line(prefix+" left."))
            self.assertEqual(self.p.translate.send.call_args.args[1],(prefix+" left.",))

    def test_preview_requires_clause_and_safe_boundary(self):
        from pipeline import preview_clause
        self.assertIsNone(preview_clause("The old man by the door and his dog"))
        self.assertIsNone(preview_clause("They need to leave this place before they can’t"))
        self.assertIsNone(preview_clause("We could make it to town if we hurry"))
        self.assertEqual(preview_clause("We can move the car when he gets here"),"We can move the car")

    def test_spoken_clauses_and_multi_sentence_reveals(self):
        from pipeline import preview_clause
        for head,tail in (("I’m going back to the house"," before it gets"),
                          ("Well, we've got to keep moving"," or they'll catch"),
                          ("I'll meet you by the gate"," when you get"),
                          ("We've got to find another way out of here",", and fast"),
                          ("We should turn around."," We can't stay"),
                          ("That's what I was afraid of."," We need another")):
            with self.subTest(head=head):
                self.assertEqual(preview_clause(head+tail),head)
        for line in ("We should head for the bridge if the", "I’d like you to",
                     "I know a man named Mr. Smith", "Well, I don't know, maybe",
                     "The old man by the door and his dog"):
            self.assertIsNone(preview_clause(line))

    def test_confirmed_growing_clause_survives_an_infinitive_continuation(self):
        p=self.p
        head="They didn't have the tools"
        p.cache[head]="他们没有工具。"
        self.show(0,line("They didn't"))
        self.show(.14,line(head))
        self.show(.38,line(head+" to"))
        self.show(.5,line(head+" to finish."))
        self.assertEqual([s for _,_,s in p.outputs()],["他们没有工具…"])
        self.show(.62,line(head+" to finish, or did they?"))
        self.assertFalse(p.outputs())

    def test_truncated_first_word_never_blocks_final_sentence(self):
        self.show(0,line("I thin"))
        self.p.pump(.12)
        self.p.translate.send.assert_not_called()
        for n,text in enumerate(("I think he was","I think he was here","I think he was here."),1):
            self.show(n*.15,line(text))
        jobs=[s for call in self.p.translate.send.call_args_list for s in call.args[1]]
        self.assertEqual(jobs,["I think he was here."])

    def test_previously_complete_line_does_not_carry_to_next(self):
        self.show(0,self.a)
        self.show(.15,line("We need a flashlight instead."))
        self.assertFalse(self.p.outputs())

    def test_verified_clause_stays_until_final_is_ready(self):
        p=self.p
        self.show(0,line("We should"))
        head="We should head back to the station"
        self.show(.15,line(head+" before"))
        p.pump(.24)
        key,sent=p.translate.send.call_args.args
        self.assertEqual(sent,(head,))
        self.show(.30,line(head+" before the rain"))
        p.translate.receive.return_value=[(key,["我们应该回车站"],None)]
        p.pump(.31)
        p.translate.receive.return_value=[]
        self.assertTrue(p.outputs()[0][2].endswith("…"))
        full=head+" before the rain starts."
        self.show(.42,line(full))
        self.assertEqual(p.outputs()[0][1].text,head)
        key,sent=p.translate.send.call_args.args
        self.assertEqual(sent,(full,))
        p.translate.receive.return_value=[(key,["我们应该趁下雨前回车站。"],None)]
        p.pump(.49)
        self.assertEqual(len(p.outputs()),1)
        self.assertEqual(p.outputs()[0][1].text,full)
        self.assertNotIn("…",p.outputs()[0][2])

    def test_clause_never_outlives_source(self):
        p=self.p
        self.show(0,line("We should"))
        self.show(.15,line("We should head back to the station before"))
        p.pump(.24)
        key,_=p.translate.send.call_args.args
        self.show(.30,line("We should not go back."))
        p.translate.receive.return_value=[(key,["旧"],None)]
        p.pump(.31)
        self.assertFalse(p.outputs())



class GameProbe(TestCase):
    def test_count_late_long_output_only_once_without_transcript(self):
        from check_game import Stream
        from pipeline import Track
        tr=Track({})
        tr.update(line("A long private sentence describing a very important event."),1.)
        app=Mock(viewport=(0,0,1600,900))
        app.pipe=Mock(epoch=3,returned=1,batch=None,discarded=0,translation_count=1)
        app.pipe.live.return_value={2:tr}
        app.layers.windows={2:True}
        tr.preliminary="半句…"
        probe=Stream()
        probe.sample(app)
        self.assertIsNone(probe.report(app.pipe)["long_rendered_count_median_p95_ms"])
        tr.output="完整译文"
        with patch("check_game.clock",return_value=1.12):
            probe.sample(app)
            probe.sample(app)
        result=probe.report(app.pipe)
        self.assertEqual(result["long_punctuated_versions"],1)
        self.assertEqual(result["long_rendered_count_median_p95_ms"],[1,120.,120.])
        self.assertNotIn("private",repr(result))

    def test_gaps_classified_without_transcript(self):
        from check_game import Gaps
        probe=Gaps()
        probe.observe(0,{"keep this private"},"live")
        probe.observe(.11,set(),"layout")
        probe.observe(.12,set(),"empty")
        probe.observe(.20,{"keep this private"},"live")
        probe.observe(.3,set(),"translate")
        probe.observe(.35,{"another private sentence"},"live")
        probe.observe(.4,set(),"empty")
        probe.suspend()
        probe.observe(.51,{"another private sentence"},"live")
        probe.observe(.6,set(),"empty")
        report=probe.report()
        self.assertEqual(report["started"],4)
        self.assertEqual(report["same_text_return"],1)
        self.assertEqual(report["other_text_return"],1)
        self.assertEqual(report["interrupted"],1)
        self.assertEqual(report["unfinished"],1)
        self.assertEqual(report["initial_state"],{"layout":1,"translate":1,"empty":2})
        self.assertNotIn("private",repr(report))


class LayersInMotion(TestCase):
    def test_capture_deadline_is_not_pushed_back_by_idle_timer(self):
        from main import App
        app=App.__new__(App)
        app.running=app.tracking=True
        app.pipe=Mock(ocr_started=None,batch=None)
        app.shot=app.freeze=None
        app.next_frame=0
        self.assertEqual(app.poll_interval(),1)
        app.running=False
        self.assertEqual(app.poll_interval(),32)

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

    def test_repetition_cannot_poison_the_batch(self):
        tr=Translator.__new__(Translator)
        tr.words={}
        tr.tokenizer=Mock()
        tr.tokenizer.encode.return_value=["test"]
        tr.model=Mock()
        tr.model.translate_batch.side_effect=[
            [Mock(hypotheses=[list("反复"*20)]),Mock(hypotheses=[["另一个区域"]])],
            [Mock(hypotheses=[["重试成功"]])]]
        self.assertEqual(tr(["We are waiting here.","Another region."]),["重试成功。","另一个区域。"])
        self.assertEqual(tr.model.translate_batch.call_count,2)
        self.assertEqual(len(tr.model.translate_batch.call_args.args[0]),1)

    def test_length_guard_retries_nonrepeating_text_intact(self):
        tr=Translator.__new__(Translator)
        tr.tokenizer=Mock()
        tr.tokenizer.encode.return_value=["test"]
        tr.model=Mock()
        tokens=[chr(0x4e00+i) for i in range(40)]
        tr.model.translate_batch.side_effect=[
            [Mock(hypotheses=[tokens])],[Mock(hypotheses=[tokens+["结尾"]])]]
        self.assertEqual(tr.infer(["A long label."]),["".join(tokens)+"结尾"])

    def test_short_continuation_does_not_gain_a_second_layer(self):
        from bench_dialogue import CASES,frames
        from engines import Recognizer
        sample=frames(2,CASES[2][0])[5]
        blocks=Recognizer()((sample,True)).blocks
        self.assertEqual(len(blocks),1)
        self.assertTrue(blocks[0].text.endswith("we can"))

    def test_speaker_and_battery_context(self):
        self.assertEqual(self.tr("Lee: How are you?").split("：")[0],"Lee")
        self.assertIn("没电",self.tr("Your car battery is dead."))
        self.assertNotIn("没电",self.tr("The tree is dead."))

    def test_wrapped_subjects_and_independent_answers(self):
        from bench_wrap import LINES,render
        from engines import Recognizer
        ocr=Recognizer()
        for i in (1,3,4,9):
            self.assertEqual([v.text for v in ocr((render(LINES[i]),True)).blocks],[" ".join(LINES[i])])
        self.assertEqual(len(ocr((render(LINES[8]),True)).blocks),2)

    def test_no_space_in_split_contractions_or_punctuation(self):
        from bench_wrap import render
        from engines import Recognizer
        ocr=Recognizer()
        f=render(["It ' s not safe here ."])
        self.assertEqual(ocr((f,True)).blocks[0].text,"It's not safe here.")
        self.assertEqual(ocr(f).text,"It's not safe here.")
        self.assertEqual(ocr((render(["Are you sure ? !"]),True)).blocks[0].text,"Are you sure?!")

    def test_punctuation_respects_source_and_keeps_numbers(self):
        for raw,model,want in (("If we run, we can make it!","快跑 我们就来得及!","快跑，我们就来得及！"),
                               ("Where is he?","他在哪。","他在哪？"),
                               ("We have 3.5 hours.","我们有3.5个小时","我们有3.5个小时。"),
                               ("Wait...","等等","等等……")):
            meta=(raw,raw,{},"",False)
            self.assertEqual(self.tr.finish(model,meta),want)

    def test_context_limits_rewording(self):
        self.assertIn("whether",self.tr.prepare("She needs to know if it works.")[0])
        self.assertNotIn("whether",self.tr.prepare("We will know if he calls.")[0])
        self.assertIn("returns with",self.tr.prepare("Wait until he gets back with the team.")[0])
        self.assertNotIn("returns with",self.tr.prepare("He gets back with his ex.")[0])

    def test_working_device_not_employment(self):
        from vocabulary import with_terms
        self.assertEqual(with_terms("a working generator","一个工作发电机"),"一台能用的发电机")
        self.assertEqual(with_terms("a working radio","一个工作收音机"),"一台能用的收音机")
        self.assertEqual(with_terms("a working group","一个工作组"),"一个工作组")
        self.assertEqual(with_terms("a working radio","一台正常的收音机"),"一台正常的收音机")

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
