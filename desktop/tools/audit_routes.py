import re, os

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
app_py = open(os.path.join(root, "backend", "app.py"), encoding="utf-8").read()
app_js = open(os.path.join(root, "backend", "static", "app.js"), encoding="utf-8").read()

# 后端路由: 路径 + methods
backend = {}
for m in re.finditer(r"@app\.route\('([^']+)'(?:,\s*methods=\[([^\]]*)\])?\)", app_py):
    path, methods = m.group(1), m.group(2) or "GET"
    meths = set(x.strip().strip("'\"") for x in methods.split(",")) if methods else {"GET"}
    backend.setdefault(path, set()).update(meths)

def norm(p):
    p = re.sub(r"/<[^>]+>", "/<X>", p)
    return p.rstrip("/") or "/"

backend_norm = {norm(k): v for k, v in backend.items()}

# 前端调用: api('/api/...' 与 fetch('/api/...'
calls = set()
for m in re.finditer(r"(?:api|fetch)\(\s*['\"](/api/[^'\"]+)['\"]", app_js):
    u = m.group(1)
    u = u.split("?")[0]
    u = re.sub(r"/'?\s*\+\s*[^,)]+", "/<X>", u)  # 拼接 id
    u = re.sub(r"/[A-Za-z0-9_]+/\+", "/<X>/", u)
    u = re.sub(r"/<X>$", "/<X>", u)
    calls.add(u.rstrip("/"))

def match(path):
    n = norm(path)
    if n in backend_norm: return n
    # 含 <X> 的前端路径按段匹配
    segs = n.split("/")
    for bp, meths in backend_norm.items():
        bsegs = bp.split("/")
        if len(segs) != len(bsegs): continue
        if all(s == b or b == "<X>" or s == "<X>" for s, b in zip(segs, bsegs)):
            return bp
    return None

missing = []
for c in sorted(calls):
    if not match(c):
        missing.append(c)

print("=== 后端路由数:", len(backend))
print("=== 前端调用路径数(归一):", len(calls))
print("=== 前端调用但后端缺失:")
for c in missing: print("  MISSING", c)

# 后端有但前端未直接调用(可能为内部/预留)
print("=== 后端端点(路径:methods) ===")
for k in sorted(backend):
    print(" ", k, sorted(backend[k]))
