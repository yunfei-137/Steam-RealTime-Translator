"""Optional local-only translation backend. No downloader and no external HTTP routes."""
import atexit
from quality32 import RISK, counts
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor,TimeoutError as Deadline
from time import perf_counter as clock,sleep
import urllib.request as net
from zipfile import ZipFile

FOLDER=Path(__file__).resolve().parent/'.local'/'hy23'
MODEL=FOLDER/'HY-MT1.5-1.8B-Q4_K_M.gguf'
ARCHIVE=FOLDER/'llama-b13358-bin-win-vulkan-x64.zip'
EXE=FOLDER/'bin'/'llama-server.exe'
MODEL_SHA='4383ac0c3c8e476de98ff979c2a3f069f8c4fb385e7860cf2d28da896cc477c7'
BIN_SHA='08af870f7cb0737cbf145788b9729a9685e4712ef1579928b710ee9ca75af2b8'


def check():
    for path,sha in ((MODEL,MODEL_SHA),(ARCHIVE,BIN_SHA)):
        with path.open("rb") as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=sha:
                raise ValueError("Unverified file")
    with ZipFile(ARCHIVE) as z:
        installed=set(EXE.parent.glob("*.dll"))
        required={EXE.parent/n for n in z.namelist() if n.lower().endswith(".dll")}
        if required!=installed:
            raise ValueError("Missing or unexpected libraries")
        for f in [EXE,*installed]:
            if f.read_bytes()!=z.read(f.name):
                raise ValueError("Unverified binary")


class NoRedirect(net.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


class LocalMT:
    def __init__(self):
        self.server=None
        self.stopping=False
        self.guard=threading.Lock()
        self.status="标准离线"
        self.hits=self.errors=0
        self.fallbacks=0
        self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix="本机对白")
        self.pending=None
        self.used=0
        self.late=0
        self.retry_at=0
        self.timeouts=0

    def label(self):
        if self.status=="混元对白" and clock()<self.retry_at:
            return "增强繁忙，标准翻译中，稍后自动重试"
        return self.status

    def call(self,path,data=None,timeout=.45):
        req=net.Request(self.endpoint+path,json.dumps(data).encode() if data else None,self.headers)
        try:
            with self.opener.open(req,timeout=timeout) as res:
                return json.load(res)
        except OSError as exc:
            if isinstance(getattr(exc,"reason",None),TimeoutError):
                raise TimeoutError() from exc
            raise

    def generate(self,text,timeout=.45):
        prompt="将以下文本翻译为简体中文，注意只需要输出翻译后的结果，不要额外解释：\n\n"+text
        result=self.call("/v1/chat/completions",dict(messages=[dict(role="user",content=prompt)],
            seed=23,temperature=0,max_tokens=80,cache_prompt=True),timeout)
        answer=result["choices"][0]
        if answer["finish_reason"]!="stop":
            raise ValueError("Incomplete output")
        return answer["message"]["content"].strip()

    def start(self):
        self.status="增强加载中"
        try:
            check()
            with socket.socket() as sock:
                sock.bind(("127.0.0.1",0))
                port=sock.getsockname()[1]
            key=secrets.token_hex(24)
            self.headers={"Content-Type":"application/json","Authorization":"Bearer "+key}
            self.endpoint="http://127.0.0.1:"+str(port)
            self.opener=net.build_opener(net.ProxyHandler({}),NoRedirect())
            with self.guard:
                if self.stopping:
                    return
                args=[str(EXE),"-m",str(MODEL),"--offline","--host","127.0.0.1","--port",str(port),
                      "--no-webui","--no-slots","--device","Vulkan0","-ngl","99","-c","1024",
                      "-np","1","-t","3","--jinja","--log-disable"]
                env={k:v for k,v in os.environ.items() if not k.startswith("LLAMA_")}
                env["LLAMA_API_KEY"]=key
                self.server=subprocess.Popen(args,env=env,creationflags=subprocess.CREATE_NO_WINDOW,
                    cwd=EXE.parent,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            until=clock()+35
            while clock()<until and self.server.poll() is None:
                try:
                    if self.call("/health",timeout=.6)["status"]=="ok":
                        break
                except OSError:
                    sleep(.12)
            else:
                raise TimeoutError()
            # Compile several input shapes outside the first live request.
            for sample in ("Welcome home.","Please come closer.","Will it work tomorrow?",
                           "Don't forget your coat.","The dog went to sleep under the table.",
                           "If the rain doesn't stop soon, we'll have to change our plans."):
                if not self.generate(sample,timeout=8):
                    raise RuntimeError("Warm-up failed")
            self.status="混元对白"
        except Exception:
            self.stop()
            self.status="增强不可用，已回退"

    def stop(self):
        with self.guard:
            self.stopping=True
            if self.server and self.server.poll() is None:
                try:
                    self.server.terminate()
                    self.server.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    self.server.kill()
                    self.server.wait(timeout=2)

    def begin(self,text):
        # Never accumulate stale turns behind a slow GPU. Only synthetic or
        # opted-in local input can enter this worker.
        if self.status!="混元对白" or not eligible(text):
            return None
        if clock()<self.retry_at:
            return None
        if self.pending is not None and not self.pending.done():
            self.late+=1
            return None
        counts["dispatched"]+=1
        start=clock()
        self.pending=self.executor.submit(self.translate,text)
        self.pending.started=start
        return self.pending

    def choose(self,future,standard,source=""):
        if future is None:
            return standard
        try:
            # Budget measured from dispatch. Never delay routine lines.
            remaining=max(0,future.started+.125-clock()) if standard and suspect(source,standard) else 0
            result=future.result(timeout=(remaining if RISK else min(.075,remaining)) if standard else .15)
        except Deadline:
            self.late+=1
            return standard
        except Exception:
            # An optional worker failure must not cancel the standard result.
            self.fallbacks+=1
            return standard
        if result:
            self.used+=1
        return result or standard

    def translate(self,text):
        if self.status!="混元对白" or not eligible(text):
            return None
        try:
            if self.server.poll() is not None:
                raise OSError()
            from quality24 import clean
            start=clock()
            raw=self.generate(text)
            self.timeouts=0
            self.retry_at=0
            counts["inference_ms"]+=round((clock()-start)*1000)
            counts["complete"]+=1
            zh=clean(text,raw)
            if not zh:
                if not re.search("[一-鿿]",raw) or re.match(r"^(?:翻译结果|原文|译文)[:：]",raw):
                    raise ValueError("missing translation")
                # One bad candidate should not count as a server failure.
                counts["enhanced_invalid"]+=1
                self.fallbacks+=1
                return None
            if (not re.search("[一-鿿]",zh) or len(zh)>max(24,len(text)*1.6)
                    or (re.search(r"\b(?:a|an|one)\b",text,re.I) and re.search("一副|一双|一对",zh)
                        and not re.search(r"\b(pair|set|glasses|shoes|gloves)\b",text,re.I))
                    or ("," not in text and len(text.split())<=4 and "，" in zh)
                    or re.search(r"\n|<[^>]+>|翻译为|译文[：:]|(\S{2,6})\1\1",zh)
                    or (re.search("美元|欧元|日元",zh) and not re.search("dollar|euro|yen",text,re.I))):
                raise ValueError()
            self.hits+=1
            self.errors=0
            return zh
        except TimeoutError:
            # GPU contention is transient. Back off without blocking the CPU lane.
            self.timeouts+=1
            self.fallbacks+=1
            counts["backend_timeout"]+=1
            self.retry_at=clock()+min(16,2**min(4,self.timeouts))
            return None
        except (OSError,HTTPException,ValueError,KeyError,TypeError,IndexError,AttributeError) as exc:
            counts["backend_"+type(exc).__name__]+=1
            self.errors+=1
            self.fallbacks+=1
            if self.errors>=3:
                self.status="增强异常，已回退"
                self.stop()
            return None


def dialogue_risk(text):
    """Full, short conversational clauses. Do not route numeric UI labels."""
    return (RISK and 3<=len(text.split())<=13 and text.endswith((".","?","!"))
            and re.fullmatch(r"[A-Za-z ,’'\-]+[.?!]",text) is not None
            and re.match(r"^(?:i|he|she|they|we|you|a|the|it|this|that|keep|give|did|do|is|are|can|what|why)\b",text,re.I) is not None)


def eligible(text):
    if dialogue_risk(text):
        return True
    if RISK and re.fullmatch(r"[A-Za-z][a-z’']*(?: [a-zA-Z’']+){0,2}[.?!]",text):
        return True
    return (3<=len(text.split())<=36 and len(text)<=210 and
            not re.search(r"[\[\]{}<>\d%$#:]",text) and not text.isupper() and
            text.endswith((".","!","?")) and
            bool(re.search(r"\b(?:am|is|are|was|were|be|been|my|your|our|his|their|its|"
                           r"up|off|out|down|back|not|never)\b|['’](?:s|re|m|t)\b",text,re.I)))


def suspect(source,standard):
    # Very terse renderings, added clauses and ambiguous possessives merit
    # an independent reading. No per-sentence answers.
    words=source.split()
    if RISK and len(words)<=2:
        return True
    han=len(re.findall("[一-鿿]",standard))
    personal_progressive=re.match(r"^(?:I|We|You|They|He|She) (?:am|is|are|was|were) \w+ing\b",source,re.I)
    return (not personal_progressive and (dialogue_risk(source) or han<=len(words) or ("，" in standard and "," not in source)
            or bool(re.search(r"\b(?:my|your|our|his|their|its)\s+\w+",source,re.I))
            or bool(re.search(r"\b(?:is|was|are|were|be|been|'s)\s+(?:\w+ing\s+|out\b|off\b|up\b|down\b)",source,re.I))))


backend=LocalMT()
atexit.register(backend.stop)
