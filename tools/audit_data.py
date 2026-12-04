import json, os

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
p = os.path.join(root, "data", "data.json")
d = json.load(open(p, encoding="utf-8"))
print("顶层键:", list(d.keys()))
for k, v in d.items():
    if isinstance(v, list):
        print(f"  {k}: {len(v)} 条")
    elif isinstance(v, dict):
        print(f"  {k}: dict {list(v.keys())}")
    else:
        print(f"  {k}: {type(v).__name__} = {v}")

# 字段完整性抽查
def miss(items, fields, label):
    bad = []
    for it in items:
        lack = [f for f in fields if f not in it]
        if lack: bad.append((str(it.get('id','?'))[:8], lack))
    print(f"[{label}] 缺字段条目:", bad if bad else "无")

if 'wallpapers' in d: miss(d['wallpapers'], ['id','name','url'], '壁纸')
if 'notes' in d: miss(d['notes'], ['id','name','content'], '备忘录')
if 'bookmarks' in d: miss(d['bookmarks'], ['id','name','url'], '收藏')
if 'apps' in d: miss(d['apps'], ['id','name'], '应用中心')
if 'wallpaper_groups' in d: miss(d['wallpaper_groups'], ['id','name'], '壁纸分组')

# 壁纸 url 是否本地可达/远端
wp = d.get('wallpapers', [])
local = [w for w in wp if str(w.get('url','')).startswith('/static/')]
remote = [w for w in wp if str(w.get('url','')).startswith('http')]
print(f"壁纸: 本地 {len(local)}, 远端 {len(remote)}, 其他 {len(wp)-len(local)-len(remote)}")
for w in wp:
    u = w.get('url','')
    if u.startswith('/static/'):
        fp = os.path.join(root, u.lstrip('/').replace('/', os.sep))
        if not os.path.exists(fp):
            print("  缺失本地文件:", w['id'][:8], u)
