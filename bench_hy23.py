"""Optional, synthetic-only comparison. Never started by the game tool."""
from pathlib import Path
from time import perf_counter as clock,sleep
from statistics import median
import json, os, secrets, socket, subprocess
from local_mt import check,NoRedirect
import urllib.request as net
from bench_v23 import DEV,HOLD,PAIRS


def used():
    try:
        return int(subprocess.check_output(
            ['nvidia-smi','--query-gpu=memory.used','--format=csv,noheader,nounits'],
            creationflags=subprocess.CREATE_NO_WINDOW,text=True).splitlines()[0])
    except (OSError,ValueError,subprocess.CalledProcessError):
        return None


def run():
    folder=Path('.local/hy23').resolve()
    model=folder/'HY-MT1.5-1.8B-Q4_K_M.gguf'
    check()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    key=secrets.token_hex(24)
    endpoint='http://127.0.0.1:'+str(port)
    opener=net.build_opener(net.ProxyHandler({}),NoRedirect())
    headers={'Content-Type':'application/json','Authorization':'Bearer '+key}
    def call(path,body=None):
        data=json.dumps(body).encode() if body else None
        with opener.open(net.Request(endpoint+path,data,headers),timeout=15) as res:
            return json.load(res)
    before=used()
    t0=clock()
    server=subprocess.Popen([str(folder/'bin/llama-server.exe'),'-m',str(model),'--offline',
                             '--host','127.0.0.1','--port',str(port),
                             '--no-webui','--no-slots','--device','Vulkan0','-ngl','99',
                             '-c','1024','-np','1','-t','3','--jinja','--log-disable'],
                            env={**{k:v for k,v in os.environ.items() if not k.startswith("LLAMA_")},
                                 "LLAMA_API_KEY":key},
                            creationflags=subprocess.CREATE_NO_WINDOW,stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    rows=[]
    try:
        while clock()-t0<90:
            if server.poll() is not None: raise RuntimeError('Load failed',server.returncode)
            try:
                if call('/health')['status']=='ok': break
            except OSError:
                sleep(.15)
        else: raise TimeoutError()
        ready=round(clock()-t0,2)
        loaded=used()
        print('ready',ready,before,loaded,flush=True)
        for i,text in enumerate(DEV+HOLD+[b+' '+c for _,b,c in PAIRS]):
            msg='将以下文本翻译为简体中文，注意只需要输出翻译后的结果，不要额外解释：\n\n'+text
            start=clock()
            r=call('/v1/chat/completions',dict(messages=[dict(role='user',content=msg)],
                     seed=23,temperature=0,max_tokens=80,cache_prompt=True))
            row=dict(source=text,ms=round((clock()-start)*1000,1),
                     output=r['choices'][0]['message']['content'].strip(),
                     complete=r['choices'][0]['finish_reason']=='stop')
            if i<3 or i%20==0:print(i,row,flush=True)
            rows.append(row)
        data=dict(load_seconds=ready,used_mib=[before,loaded,used()],rows=rows)
        Path('reports/v23-hy.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        for chunk in [rows[:40],rows[40:60],rows[60:]]:
            print(median(r['ms'] for r in chunk),max(r['ms'] for r in chunk))
    finally:
        if server.poll() is None:
            server.terminate()
            server.wait(15)


if __name__=='__main__':
    run()
