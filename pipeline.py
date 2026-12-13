"""One live OCR request and one replaceable translation request. UI owns state."""
from collections import OrderedDict
from queue import Queue, Empty
from threading import Thread
from time import perf_counter

from engines import Recognizer, Translator


class Worker:
    def __init__(self, factory, name):
        self.inputs = Queue(maxsize=1)
        self.results = Queue()
        self.factory, self.name = factory, name
        self.ready = False
        self.thread = Thread(target=self.work,daemon=True,name=name)
        self.thread.start()

    def work(self):
        try:
            if self.factory is Recognizer:
                import winrt.runtime as rt
                rt.init_apartment(rt.ApartmentType.MULTI_THREADED)
            engine = self.factory()
        except Exception as exc:
            self.results.put((None,None,self.error(exc)))
            return
        self.ready = True
        while True:
            payload = self.inputs.get()
            if payload is None:
                return
            key, value = payload
            try:
                self.results.put((key,engine(value),None))
            except Exception as exc:
                self.results.put((key,None,self.error(exc)))

    def error(self, exc):
        if isinstance(exc, RuntimeError) and str(exc).startswith(
                ("翻译模型","请在 Windows","文字过多","未获得","按键或数值")):
            return str(exc)
        return f"{self.name}失败（{type(exc).__name__}），请检查安装或重新框选。"

    def discard(self):
        try:
            self.inputs.get_nowait()
        except Empty:
            pass

    def send(self, key, value):
        self.discard()
        self.inputs.put_nowait((key,value))

    def receive(self):
        while True:
            try:
                yield self.results.get_nowait()
            except Empty:
                return

    def close(self):
        self.discard()
        self.inputs.put_nowait(None)


class Dialogue:
    """A generation expires on source changes, pause, focus loss and reselection."""
    def __init__(self):
        self.serial = 0
        self.cache = OrderedDict()
        self.reset()

    def reset(self):
        self.serial += 1
        self.reading = self.output = self.requested = None
        self.since = None

    def read(self, value, now):
        if (value and value.text) != (self.reading and self.reading.text):
            self.reset()
            self.since = now
        self.reading = value

    def due(self, now):
        if self.reading and not self.output and self.requested is None and now-self.since >= .16:
            source = self.reading.text
            if source in self.cache:
                self.output = self.cache[source]
                self.cache.move_to_end(source)
            else:
                self.requested = now
                return self.serial,source

    def accept(self, serial, output):
        if serial != self.serial or self.requested is None:
            return False
        self.output = self.cache[self.reading.text] = output
        if len(self.cache)>128:
            self.cache.popitem(last=False)
        self.requested = None
        return True


class Pipeline:
    def __init__(self):
        self.recognize = Worker(Recognizer,"文字识别")
        self.translate = Worker(Translator,"本地翻译")
        self.dialogue = Dialogue()
        self.frames = self.ocr_count = self.translation_count = self.epoch = 0
        self.failed = None
        self.reset()

    @property
    def ready(self):
        return self.recognize.ready and self.translate.ready

    def reset(self):
        self.epoch += 1
        self.last = self.ocr_started = self.black_since = None
        self.dialogue.reset()
        self.recognize.discard()
        self.translate.discard()

    def frame(self, image, now):
        self.frames += 1
        if image.getextrema()[1] < 12:
            if self.black_since is None:
                self.reset()
                self.black_since = now
            if now-self.black_since > 3:
                raise RuntimeError("持续黑屏，请切换窗口模式或重新框选后继续。")
            return
        self.black_since = None
        if self.ocr_started is None:
            data = image.tobytes()
            if self.last != data:
                self.last = data
                self.ocr_started = now
                self.ocr_count += 1
                self.recognize.send(self.epoch,image)

    def pump(self, now=None):
        now = perf_counter() if now is None else now
        state = self.dialogue
        for key,value,error in self.recognize.receive():
            if key is None:
                self.failed = error
                raise RuntimeError(error)
            if key == self.epoch:
                self.ocr_started = None
                if error:
                    raise RuntimeError(error)
                state.read(value,now)
        for key,value,error in self.translate.receive():
            if key is None:
                self.failed = error
                raise RuntimeError(error)
            if key == state.serial:
                if error:
                    raise RuntimeError(error)
                state.accept(key,value)
        if self.ocr_started is not None:
            if now-self.ocr_started > 4:
                raise RuntimeError("识别超时，请缩小选区后继续。")
            return
        if state.requested is not None and now-state.requested>8:
            raise RuntimeError("翻译超时，请暂停后继续，仍无响应请重开工具。")
        request = state.due(now)
        if request:
            self.translation_count += 1
            self.translate.send(*request)

    def close(self):
        for worker in (self.recognize, self.translate):
            worker.close()
        for worker in (self.recognize, self.translate):
            worker.thread.join(timeout=.35)
