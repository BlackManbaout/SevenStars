import os
from PyInstaller.archive.readers import CArchiveReader
exe = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dist', 'SevenStarsBackend.exe')
r = CArchiveReader(exe)
def grab(name):
    for k in r.toc:
        if k.replace("\\", "/").endswith(name):
            return r.extract(k)
    return None
app = grab("app")
txt = app.decode("utf-8") if app else ""
for kw in ["_TR_CACHE", "_cache_put", "_mm_lang", "source='cache'", "zh-CN|", "has_zh"]:
    print(kw, "->", kw in txt)
