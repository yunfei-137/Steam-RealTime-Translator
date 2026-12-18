"""Prepare a pinned, isolated v3.0 control from local Git. No remote or checkout."""
from pathlib import Path
import subprocess
import shutil
from model_file import ARCHIVE, verified

ROOT=Path(__file__).resolve().parent
CONTROL=ROOT/".local"/"v30-control"
REV="5d6a661957e91f52407374954104fe1ecd47f5eb"

def git(*args):
    return subprocess.check_output(["git","-c","safe.directory="+ROOT.as_posix(),*args],cwd=ROOT)

def prepare():
    files=git("ls-tree","--name-only","-z",REV).decode().split("\0")
    CONTROL.mkdir(parents=True,exist_ok=True)
    if not verified():
        raise RuntimeError("请先安装依赖。")
    model=CONTROL/"models"/ARCHIVE.name
    model.parent.mkdir(exist_ok=True)
    if not model.exists():
        shutil.copyfile(ARCHIVE,model)
    if not verified(model):
        raise RuntimeError("对照目录模型校验失败。")
    for name in files:
        if not name.endswith((".py",".json")) or name.startswith(("test","bench","verify","demo","audit","soak")):
            continue
        data=git("show",REV+":"+name)
        dest=CONTROL/name
        if not dest.exists():
            dest.write_bytes(data)
        if dest.read_bytes()!=data:
            raise RuntimeError("对照文件与原版不同，已停止。")
    print("v3.0",REV,"verified")

if __name__=="__main__":
    prepare()
