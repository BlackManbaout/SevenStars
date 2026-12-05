import re, os

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
html = open(os.path.join(root, "backend", "templates", "index.html"), encoding="utf-8").read()
js = open(os.path.join(root, "backend", "static", "app.js"), encoding="utf-8").read()

html_ids = set(re.findall(r'id="([A-Za-z0-9_$-]+)"', html))
# 前端引用的 #id
js_ids = set(re.findall(r"\$\('#([A-Za-z0-9_$-]+)'\)", js))
# 动态 id 忽略
missing = sorted(i for i in js_ids if i not in html_ids)
print("HTML 元素 id 数:", len(html_ids))
print("JS 引用 id 数:", len(js_ids))
print("JS 引用但 HTML 缺失的 id:")
for i in missing:
    print("  MISSING#", i)
