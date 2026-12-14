"""Window/keyboard boundaries simulated. Menu/OCR/translation use real local engines."""
import unittest
from unittest.mock import Mock,patch
from pathlib import Path
from tempfile import TemporaryDirectory
from bench_v12 import menu,PAGES
from engines import Translator,Recognizer,Reading
from regions import Scene
from pipeline import Pipeline


class LocalQuality(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tr=Translator()

    def test_settings(self):
        src=['SFX Volume','Music Volume','Dialogue Volume','English','Controller','Subtitles: Off']
        self.assertEqual(self.tr(src),['音效音量','音乐音量','对白音量','英语','手柄','字幕：关'])
        self.assertEqual(self.tr("MUSIC VOLUME: 80%"),"音乐音量：80%")
        self.assertEqual(self.tr("Resolution: 1920 x 1080"),"分辨率：1920 x 1080")
        self.assertEqual(self.tr("50%"),"50%")
        self.assertNotEqual(self.tr("The volume is too high."),"音量")
        self.assertIn("Lee",self.tr("Lee: I can't go."))

    def test_preserve_value_slots(self):
        ocr=Recognizer()
        for idx,rows in enumerate(PAGES):
            scene=ocr((menu(idx),True))
            values=[r.text for r in scene.blocks]
            for i,(label,value) in enumerate(rows):
                if value not in values:
                    with self.subTest(page=idx,label=label):
                        self.assertTrue(any(l<=866 and r>=874 and t<65+i*80<b
                                            for l,t,r,b in scene.obstacles),value)

    def test_fast_menu(self):
        with patch("pipeline.Worker") as worker:
            worker.return_value.receive.return_value=[]
            p=Pipeline()
        p.global_mode=True
        p.observe(Scene((Reading("Music Volume",(41,100,164,134)),)),1)
        p.pump(1.01)
        self.assertEqual(p.outputs()[0][-1],"音乐音量")

    def test_keep_visible_during_fragmentation(self):
        with patch("pipeline.Worker") as worker:
            worker.return_value.receive.return_value=[]
            p=Pipeline()
        p.global_mode=True
        p.cache["We must leave now."]="我们现在必须离开。"
        p.observe(Scene((Reading("We must leave now.",(50,30,315,67)),)),0)
        p.pump(.15)
        p.observe(Scene((Reading("We must leave",(50,30,235,67)),)),.25)
        p.pump(.26)
        self.assertTrue(p.outputs())
        p.observe(Scene((Reading("We must leave now.",(50,30,315,67)),)),.35)
        p.pump(.36)
        self.assertTrue(p.outputs())
        p.observe(Scene((Reading("We must not leave now.",(50,30,338,67)),)),.45)
        self.assertFalse(p.outputs())


class Modes(unittest.TestCase):
    def test_fit(self):
        from window_mode import fit
        self.assertEqual(fit((2560,1600),(0,0,2560,1600)),(0,0,2560,1600))
        self.assertEqual(fit((1280,720),(-1920,0,0,1200)),(-1920,60,1920,1080))

    def test_recover(self):
        from window_mode import Borderless
        with TemporaryDirectory() as folder:
            api=Mock()
            api.matches.return_value=True
            api.snapshot.return_value=dict(hwnd=2,pid=5,born=8,frame=0xc00000,
                placement=[0,1,0,0,0,0,15,34,1311,780],size=[1280,720])
            api.screen.return_value=(0,0,1920,1080)
            path=Path(folder)/'live.json'
            b=Borderless(path,api)
            b.enable(2,5)
            self.assertTrue(path.exists())
            self.assertEqual(api.apply.call_args.args[-1],(0,0,1920,1080))
            recovered=Borderless(path,api)
            self.assertFalse(recovered.restore(3,5))
            api.restore.assert_not_called()
            self.assertTrue(recovered.restore(2,5))
            self.assertFalse(path.exists())
            api.restore.assert_called_once()

    def test_keyboard_ten_cycles(self):
        from input_mode import LayoutGuard
        api=Mock()
        api.valid.return_value=True
        api.english.return_value=0x409
        guard=LayoutGuard(api)
        for i in range(10):
            api.current.return_value=0x804
            guard.tick(2,5,True,True)
            api.current.return_value=0x409
            guard.tick(2,5,True,True)
            guard.tick(2,5,False,True)
        self.assertEqual(api.request.call_count,20)
        self.assertEqual([call.args[-1] for call in api.request.call_args_list],[0x409,0x804]*10)
        api.current.return_value=0x804
        guard.tick(2,5,True,False)
        self.assertEqual(api.request.call_count,20)


    def test_window_mode_resumes_only_active_global_session(self):
        from main import App
        for running,mode,check,resume in [
                (True,"global",None,True),(False,"global",None,False),
                (True,"manual",None,False),(True,"global","test",False)]:
            with self.subTest(running=running,mode=mode,check=check):
                app=Mock(selector=None,running=running,check_mode=check,target=41,process=5)
                app.mode.get.return_value=mode
                app.valid.return_value=True
                app.border.matches.return_value=True
                app.border.restore.return_value=True
                App.switch_window(app)
                app.pause.assert_called_once()
                app.border.restore.assert_called_once_with(41,5)
                self.assertIsNone(app.region)
                self.assertEqual(app.toggle.called,resume)

    def test_declined_change_rolls_back(self):
        from window_mode import Borderless
        with TemporaryDirectory() as folder:
            api=Mock()
            api.matches.return_value=True
            api.snapshot.return_value=dict(hwnd=41,pid=5,size=[1480,860])
            api.apply.side_effect=RuntimeError("declined")
            api.screen.return_value=(0,0,1920,1080)
            b=Borderless(Path(folder)/"state.json",api)
            with self.assertRaisesRegex(RuntimeError,"declined"):
                b.enable(41,5)
            api.restore.assert_called_once()
            self.assertFalse(b.path.exists())
            self.assertFalse(b.owned)

    def test_user_language_override(self):
        from input_mode import LayoutGuard
        api=Mock()
        api.valid.return_value=True
        api.english.return_value=0x409
        api.current.return_value=0x804
        guard=LayoutGuard(api)
        guard.tick(99,21,True,True)
        api.current.return_value=0x409
        guard.tick(99,21,True,True)
        api.current.return_value=0x411
        guard.tick(99,21,True,True)
        guard.release()
        api.request.assert_called_once_with(99,0x409)

    def test_no_english(self):
        from input_mode import LayoutGuard
        api=Mock()
        api.valid.return_value=True
        api.english.return_value=None
        guard=LayoutGuard(api)
        guard.tick(99,21,True,True)
        self.assertIn("手动",guard.message)
        api.request.assert_not_called()

    def test_shortcuts(self):
        from interface import bindings
        for preset in ("Ctrl+F8","Ctrl+F5","Alt+F5","Alt+F8"):
            keys=bindings(preset)
            self.assertEqual(len(set(k for _,_,k in keys)),3)
            self.assertFalse(any(mod & 4 for _,mod,k in keys))
            self.assertTrue(all(0x74<=k<=0x79 for _,mod,k in keys))
        self.assertEqual(bindings("关闭"),[])

    def test_shortcut_collision_cleanup(self):
        from interface import Hotkey
        with patch("interface.d.user") as api:
            api.RegisterHotKey.side_effect=[True,False,True]
            api.GetMessageW.return_value=0
            hotkey=Hotkey("Ctrl+F8")
            hotkey.thread.join(2)
            self.assertEqual(hotkey.events.get_nowait(),("busy","test"))
            self.assertEqual([x.args[1] for x in api.UnregisterHotKey.call_args_list],[1,3])

    def test_in_game_snapshot_without_focus(self):
        from main import App
        from PIL import Image
        app=App.__new__(App)
        app.root=Mock()
        app.check_button=Mock()
        app.freeze="pending"
        app.badge=None
        app.badge_until=0
        app.freeze_until=10
        app.pipe=Mock(last=Image.new("L",(100,100)),black_since=None,
                      ocr_started=None,batch=None)
        app.pipe.live.return_value={}
        app.inspect_live(2,(0,0,100,100))
        self.assertEqual(app.snapshot_until,62)
        self.assertIsNot(app.snapshot[0],app.pipe.last)
        app.root.lift.assert_not_called()
        app.clear_snapshot()
        self.assertIsNone(app.snapshot)

    def test_held_out_terms(self):
        from engines import term
        self.assertEqual(term("Display Mode Windowed"),"显示模式：窗口化")
        self.assertEqual(term("Master Volume 65%"),"主音量：65%")
        self.assertEqual(term("Effects Volume: 45%"),"音效音量：45%")
        self.assertEqual(term("VOICE VOLUME : 100%"),"语音音量：100%")
        self.assertEqual(term("Controller Vibration: Enabled"),"手柄振动：已启用")
        self.assertEqual(term("Screen Resolution: 2560 × 1600"),"屏幕分辨率：2560 × 1600")
        self.assertIsNone(term("Lee: I heard the music."))
        self.assertIsNone(term("Can you turn the music volume down?"))
