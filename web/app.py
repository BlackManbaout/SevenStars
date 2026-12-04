# -*- coding: utf-8 -*-
"""
七星启动器 · 等效网页版 —— 本地 Flask 薄服务

职责：
  1. 同源提供网页前端页面（templates/index.html），规避浏览器跨域(CORS)限制；
  2. 把 /api/*、/static/* 与 /shell/* 请求反向代理到本地七星后端（默认 127.0.0.1:5000）；
  3. 不复制后端业务逻辑，真实数据一律来自本地后端。

运行：
  python app.py            # 默认网页版 http://127.0.0.1:5050
环境变量：
  BACKEND                  后端地址，默认 http://127.0.0.1:5000
  PORT                     本服务端口，默认 5050
"""
import os
import json
import urllib.request
import urllib.error
from urllib.parse import quote

from flask import Flask, request, Response, render_template, make_response

BACKEND = os.environ.get("BACKEND", "http://127.0.0.1:5000").rstrip("/")
PORT = int(os.environ.get("PORT", "5050"))

app = Flask(__name__, static_folder=None)
app.config["TEMPLATES_AUTO_RELOAD"] = True

# 需要透传给后端的前缀
PROXY_PREFIXES = ("/api/", "/static/", "/shell/")
# 转发时忽略的请求头（避免 Host/代理头干扰后端）
DROP_HEADERS = {"host", "content-length", "connection", "referer", "origin"}


@app.route("/")
def index():
    """网页版首页。"""
    resp = make_response(render_template("index.html"))
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    return resp


@app.route("/<path:anypath>", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
def proxy(anypath):
    """反向代理：仅放行后端接口与素材目录，其余 404。"""
    anypath = "/" + anypath
    if not anypath.startswith(PROXY_PREFIXES):
        return Response("Not Found", status=404)

    query = request.query_string.decode("utf-8") if request.query_string else ""
    encoded_path = quote(anypath, safe="/")
    url = f"{BACKEND}{encoded_path}" + (f"?{query}" if query else "")
    body = request.get_data() or None

    req = urllib.request.Request(url, data=body, method=request.method)
    for key, value in request.headers:
        if key.lower() in DROP_HEADERS:
            continue
        req.add_header(key, value)

    # 视频等大素材需要透传 Range / Content-Range，支持分段加载
    PASS_HEADERS = {"content-range", "content-length", "accept-ranges",
                    "content-disposition", "cache-control", "last-modified", "etag"}

    try:
        resp = urllib.request.urlopen(req, timeout=30)
        ctype = resp.headers.get("Content-Type", "application/json")
        headers = {k: v for k, v in resp.headers.items() if k.lower() in PASS_HEADERS}
        stream = iter(lambda: resp.read(64 * 1024), b"")
        return Response(stream, status=resp.status, content_type=ctype, headers=headers)
    except urllib.error.HTTPError as e:
        payload = e.read()
        ctype = e.headers.get("Content-Type", "application/json")
        return Response(payload, status=e.code, content_type=ctype)
    except Exception as e:  # 后端未启动 / 网络异常
        return Response(
            json.dumps({"ok": False, "error": f"后端连接失败：{e}"}),
            status=502,
            content_type="application/json",
        )


if __name__ == "__main__":
    print(f"七星网页版已启动：http://127.0.0.1:{PORT}  （后端 {BACKEND}）")
    app.run(host="127.0.0.1", port=PORT, debug=False, threaded=True)
