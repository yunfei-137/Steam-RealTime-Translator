"""Fetch the official model only when explicitly running setup."""
import hashlib
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT / "models" / "translate-en_zh-1_9.argosmodel"
URL = "https://argos-net.com/v1/translate-en_zh-1_9.argosmodel"
SHA = "433e7c4f034d87fbe2353161e05f18646d7999452f801a4e1f0378522b9850ab"


def verified(path=ARCHIVE):
    if not path.is_file() or path.stat().st_size != 70743021:
        return False
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == SHA


def install():
    if verified():
        return
    ARCHIVE.parent.mkdir(exist_ok=True)
    temp = ARCHIVE.with_name("en_zh.part")
    print("Argos 英译中离线模型，约 71 MB，用于本地翻译。\n" + URL, flush=True)
    if not verified(temp):
        if temp.exists() and temp.stat().st_size >= 70743021:
            temp.unlink()
        subprocess.run(["curl.exe","-fL","--proto","=https","--connect-timeout","20",
                        "-C","-","-o",str(temp),URL],check=True)
    if not verified(temp):
        raise RuntimeError("模型校验失败，请重新运行安装。")
    temp.replace(ARCHIVE)


if __name__ == "__main__":
    install()
    print("模型校验通过。")
