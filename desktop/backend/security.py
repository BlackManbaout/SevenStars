# -*- coding: utf-8 -*-
"""本地后端安全边界：回环来源校验 + 富文本白名单清洗。

本模块不引入第三方依赖（不装 bleach），用标准库 ``html.parser`` 实现。
后端默认只监听 127.0.0.1，这里再补两层防御：

1. 来源校验：只接受回环地址；带 Origin 头时拒绝非回环跨源页面（如浏览器里
   别的站点发起的跨站请求）。本机壳、直连、网页版反代均来自回环，不受影响。
2. 富文本清洗：笔记等按 HTML 入库的内容，剥离 ``script / iframe / on* 事件 /
   javascript: 协议`` 等危险内容，只保留笔记排版常用的白名单标签与属性。
"""
import re
from html.parser import HTMLParser
from urllib.parse import urlparse

# ---- 回环地址 ----
_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "[::1]", "0:0:0:0:0:0:0:1"}

# ---- 富文本白名单 ----
_ALLOWED_TAGS = {
    "p", "br", "div", "span", "b", "strong", "i", "em", "u", "s", "strike",
    "sub", "sup", "ul", "ol", "li", "blockquote", "h1", "h2", "h3", "h4",
    "h5", "h6", "a", "img", "code", "pre", "table", "thead", "tbody", "tr",
    "td", "th", "hr", "font", "small", "mark",
}
_ALLOWED_ATTRS = {
    "a": {"href", "target", "rel", "title"},
    "img": {"src", "alt", "width", "height"},
    "font": {"color", "size"},
    "*": {"class", "id"},
}
_DANGER_TAGS = {"script", "style", "iframe", "object", "embed", "meta",
                "link", "form", "button", "input", "textarea", "noscript", "svg"}
_PROTO_BLOCK = re.compile(r"^\s*(javascript|vbscript|data)\s*:", re.I)
_URL_OK = re.compile(r"^(https?:|mailto:|#|/|\.\./?|static/|uploads/|music/|ico/)", re.I)


def is_loopback(addr):
    """判断远程地址是否属于本机回环。"""
    if not addr:
        return False
    return addr.strip().lower() in _LOOPBACK_HOSTS


def check_request(request):
    """校验请求来源。

    返回 ``(ok, status, message)``：ok 为 True 时放行；否则应直接返回错误响应。
    """
    addr = request.remote_addr
    if not is_loopback(addr):
        return False, 403, "仅允许本机回环访问"

    origin = request.headers.get("Origin", "").strip()
    if origin:
        try:
            netloc = urlparse(origin).netloc.lower()
            host = netloc.split(":")[0].strip("[]")
            if host and host not in _LOOPBACK_HOSTS:
                return False, 403, "拒绝非回环跨源请求"
        except ValueError:
            return False, 403, "Origin 解析失败"
    return True, 200, "ok"


def _safe_attr(tag, attr, value):
    """过滤单个属性：白名单 + 协议校验；不安全则返回 None。"""
    allowed = set(_ALLOWED_ATTRS.get(tag, set())) | _ALLOWED_ATTRS["*"]
    if attr.lower().startswith("on"):
        return None
    if attr not in allowed:
        return None
    if attr.lower() in ("href", "src"):
        v = (value or "").strip()
        if _PROTO_BLOCK.match(v):
            # data: 仅放行 data:image，其余 data: 协议一律拒绝
            if not v.lower().startswith("data:image/"):
                return None
        elif not _URL_OK.match(v):
            return None
    return attr, value


class _Sanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self._drop_depth = 0  # 处于危险标签内：丢弃其内容

    def handle_starttag(self, tag, attrs):
        if tag in _DANGER_TAGS:
            self._drop_depth += 1
            return
        if self._drop_depth > 0:
            return
        if tag not in _ALLOWED_TAGS:
            return
        safe = [_safe_attr(tag, a, v) for a, v in attrs]
        safe = [x for x in safe if x]
        attr_str = "".join(f' {a}="{_escape_attr(v)}"' for a, v in safe)
        if tag in ("br", "hr", "img"):
            self.out.append(f"<{tag}{attr_str}>")
        else:
            self.out.append(f"<{tag}{attr_str}>")

    def handle_startendtag(self, tag, attrs):
        # 自闭合标签（<br/>、<img/>）：不在危险标签内时直接重放
        if tag in _DANGER_TAGS or self._drop_depth > 0:
            return
        if tag not in _ALLOWED_TAGS:
            return
        safe = [_safe_attr(tag, a, v) for a, v in attrs]
        safe = [x for x in safe if x]
        attr_str = "".join(f' {a}="{_escape_attr(v)}"' for a, v in safe)
        self.out.append(f"<{tag}{attr_str}/>")

    def handle_endtag(self, tag):
        if tag in _DANGER_TAGS:
            self._drop_depth = max(0, self._drop_depth - 1)
            return
        if self._drop_depth > 0:
            return
        if tag in _ALLOWED_TAGS:
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if self._drop_depth == 0:
            self.out.append(data)

    def handle_entityref(self, name):
        if self._drop_depth == 0:
            self.out.append(f"&{name};")

    def handle_charref(self, name):
        if self._drop_depth == 0:
            self.out.append(f"&#{name};")


def _escape_attr(value):
    return (str(value).replace("&", "&amp;").replace('"', "&quot;")
            .replace("<", "&lt;").replace(">", "&gt;"))


def sanitize_html(text):
    """清洗富文本 HTML，返回白名单过滤后的安全字符串。

    非字符串输入会被安全地转成字符串；清洗失败时退化为纯文本转义，
    保证不会把原始危险 HTML 放回库中。
    """
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    try:
        p = _Sanitizer()
        p.feed(text)
        p.close()
        return "".join(p.out)
    except Exception:
        # 兜底：解析异常时只保留转义后的纯文本
        return (text.replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;"))
