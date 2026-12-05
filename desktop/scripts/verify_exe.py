import sys, io, os
from PyInstaller.archive.readers import CArchiveReader
exe = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dist', 'SevenStarsBackend.exe')
r = CArchiveReader(exe)
toc = r.toc
def grab(name):
    for k in toc:
        if k.replace("\\","/").endswith(name):
            return r.extract(k)
    return None
js = grab("static/app.js")
html = grab("templates/index.html")
def has(b, s):
    return b is not None and s.encode("utf-8") in b
print("app.js backToMain:", has(js, "function backToMain"))
print("app.js clearSelection diag:", has(js, "clearSelection cards="))
print("app.js back-main branch:", has(js, "back-main"))
print("index.html B entry:", has(html, "Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>B</kbd>"))
print("index.html Q entry:", has(html, "退出选中模式"))
