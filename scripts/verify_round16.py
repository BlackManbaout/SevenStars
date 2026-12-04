import os
from PyInstaller.archive.readers import CArchiveReader
exe = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dist', 'SevenStarsBackend.exe')
r = CArchiveReader(exe)
def grab(name):
    for k in r.toc:
        if k.replace("\\", "/").endswith(name):
            return r.extract(k)
    return None
js = grab("static/app.js")
css = grab("static/style.css")
js_t = js.decode("utf-8", "ignore") if js else ""
css_t = css.decode("utf-8", "ignore") if css else ""
checks = {
    "app.js scrollIntoView auto": "behavior:'auto'" in js_t,
    "app.js bare-key guard _busy": "_busy" in js_t and "key==='b'" in js_t,
    "css contain": "contain:layout paint" in css_t,
    "css row-scrolling hover": ".row-scrolling .card:hover" in css_t,
    "css smooth removed": "scroll-behavior:smooth" not in css_t,
}
for k, v in checks.items():
    print(k, "->", v)
