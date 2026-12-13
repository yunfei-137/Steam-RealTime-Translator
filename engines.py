"""Local engines. No network, file logging, or persisted user inputs."""
from __future__ import annotations

import asyncio
import re
from zipfile import ZipFile
from dataclasses import dataclass

from model_file import ARCHIVE, verified


@dataclass(frozen=True)
class Reading:
    text: str
    box: tuple[int,int,int,int]


def combine(lines, scale):
    # The user selects one dialogue block, not a whole menu.
    lines = [line for line in lines if line.text.strip() and len(line.words)]
    if not lines:
        return None
    words = [word.bounding_rect for line in lines for word in line.words]
    box = (min(w.x for w in words), min(w.y for w in words),
           max(w.x+w.width for w in words), max(w.y+w.height for w in words))
    text = " ".join(" ".join(line.text.split()) for line in lines)
    text = re.sub(r"\[\s*([a-zA-Z0-9+ ]{1,16}?)\s*\]", r"[\1]", text)
    text = re.sub(r"\s+([.?!,;:])", r"\1", text)
    return Reading(text, tuple(round(n/scale) for n in box)) if re.search("[a-zA-Z]", text) else None


class Recognizer:
    def __init__(self):
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.globalization import Language
        self.engine = OcrEngine.try_create_from_language(Language("en-US"))
        if self.engine is None:
            raise RuntimeError("请在 Windows 语言设置中安装英语（美国）的基本键入和 OCR，再重开工具。")
        self.limit = OcrEngine.max_image_dimension

    async def read(self, image):
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import Buffer
        # Small subtitles benefit from enlarging the input, not the reported coordinates.
        scale = min(2 if image.height < 130 else 1, self.limit/max(image.size))
        if scale != 1:
            image = image.resize(tuple(max(1, round(n*scale)) for n in image.size))
        data = Buffer(image.width*image.height)
        data.length = data.capacity
        memoryview(data).cast("B")[:] = image.tobytes()
        with SoftwareBitmap(BitmapPixelFormat.GRAY8,*image.size) as bitmap:
            bitmap.copy_from_buffer(data)
            result = await self.engine.recognize_async(bitmap)
            return combine(result.lines, scale)

    def __call__(self, image):
        return asyncio.run(self.read(image))


TOKEN = re.compile(r"\[[^\]\n]{1,32}\]|\{[^{}\n]{1,50}\}|%(?:\d+\$)?[-+.\d]*[sdif]|"
                   r"<[^<>\n]{1,40}>|\d+(?:[.,:]\d+)*%?")

# The small OPUS model sometimes treats subjectless commands as fragments.
# Only supply an implicit subject for a narrow range of clear imperatives.
ORDER = re.compile(r"^(Look|Follow|Turn|Take|Save|Find|Leave|Check|Cross|Open|Close|"
                   r"Light|Enter|Stop|Move|Search|Return|Collect|Read|Go|Walk|Stay) "
                   r"(?:the|a|an|your|my|at|in|behind|to|through|towards?|by|left|right) ")
KEEP = re.compile(r"Keep (the [a-z]+(?<!s)) (lit|dry|open|closed|warm|safe|hidden|clean|alive)[.!]?")


def protected(text):
    """Use in-context surrogates. Never silently drop or rewrite a control token."""
    mapping = {}
    def replace(match):
        original = match.group()
        if (re.fullmatch(r"\[[A-Z]\]", original) and
                original[1] not in mapping and text.count(original[1]) == 1):
            key = original[1]
        else:
            key = str(73519 + len(mapping))
            while key in text or key in mapping:
                key = str(int(key)+1)
        mapping[key] = original
        return key
    return TOKEN.sub(replace, text), mapping


class Translator:
    def __init__(self):
        if not verified():
            raise RuntimeError("翻译模型缺失或损坏，请重新运行「安装依赖.cmd」。")
        import ctranslate2
        import sentencepiece
        with ZipFile(ARCHIVE) as z:
            self.tokenizer = sentencepiece.SentencePieceProcessor(
                model_proto=z.read(ARCHIVE.stem+"/sentencepiece.model"))
            files = {p.split("/")[-1]:z.read(p) for p in z.namelist()
                     if "/model/" in p and not p.endswith("/")}
            self.model = ctranslate2.Translator("model",files=files,device="cpu",
                                   compute_type="int8",intra_threads=4)

    def translate(self, text):
        pieces = self.tokenizer.encode(text, out_type=str)
        if len(pieces) > 240:
            raise RuntimeError("文字过多，请缩小框选范围。")
        result = self.model.translate_batch([pieces], beam_size=4, max_decoding_length=300,
                                            no_repeat_ngram_size=4)
        output = "".join(result[0].hypotheses[0]).replace("▁"," ").strip()
        if not output or "<unk>" in output:
            raise RuntimeError("未获得有效翻译，请重新框选。")
        return re.sub(r"\.$", "。", output)

    def __call__(self, text):
        if len(text) > 600:
            raise RuntimeError("文字过多，请缩小框选范围。")
        source, mapping = protected(text)
        if state := KEEP.fullmatch(source):
            result = self.translate(f"Make sure {state[1]} remains {state[2]}.")
        elif ORDER.match(source) and not re.search(r"[.?!].",source):
            candidate = self.translate("You must " + source[0].lower()+source[1:])
            result,n = re.subn(r"^你(?:必须|一定要|得|需要)\s*", "", candidate)
            if not n or not result:
                result = self.translate(source)
        else:
            result = self.translate(source)
        if mapping:
            if all(result.count(key)==1 for key in mapping):
                result = re.sub("|".join(map(re.escape, mapping)), lambda m:mapping[m[0]], result)
            if sorted(TOKEN.findall(text)) != sorted(TOKEN.findall(result)):
                # Some models spell out digits or drop keys. Translate the spans around them.
                parts = re.split("("+TOKEN.pattern+")", text)
                result = " ".join(self.translate(s) if i%2==0 and re.search("[a-zA-Z]",s)
                                  else s.strip() for i,s in enumerate(parts)).strip()
                if sorted(TOKEN.findall(text)) != sorted(TOKEN.findall(result)):
                    raise RuntimeError("按键或数值无法可靠保留，请缩小选区重试。")
        return result
