# -*- coding: utf-8 -*-
"""翻译提供者层：各翻译源请求、语言码归一与内存缓存。

只依赖标准库；不接触 Flask 上下文与数据层。路由层（app.py）通过本模块
调用各提供者并把结果写回缓存，日志/落库由路由层负责。
"""
import json
import time
import urllib.request
import urllib.parse

SILICONFLOW_API_URL = "https://api.siliconflow.cn/v1/chat/completions"
SILICONFLOW_MODEL = "tencent/Hunyuan-MT-7B"
LANG_NAMES = {'zh-CN': '中文', 'en': '英文', 'ja': '日文', 'ko': '韩文', 'ru': '俄文', 'fr': '法文', 'de': '德文'}

# 翻译结果内存缓存：逐行批量翻译时重复短句直接命中，减少外网请求与失败概率
_TR_CACHE = {}
_TR_CACHE_MAX = 500

_DEEPL_LANG = {'zh': 'ZH', 'en': 'EN', 'ja': 'JA', 'ko': 'KO', 'ru': 'RU',
                'fr': 'FR', 'de': 'DE', 'es': 'ES'}


def _mm_lang(code):
    """归一到 MyMemory/Google 使用的短语言码。"""
    c = (code or '').split('-')[0].lower()
    return 'zh-CN' if c == 'zh' else c


def _http_json(url, data=None, headers=None, timeout=10, retries=1):
    h = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    if headers: h.update(headers)
    body = None
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        h["Content-Type"] = "application/json"
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=body, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            last_err = e
            if attempt < retries:
                time.sleep(0.4)
    raise last_err


def _dict_youdao(word):
    url = ("https://dict.youdao.com/suggest?num=3&ver=3.0&doctype=json&cache=false&le=en&q=" + urllib.parse.quote(word))
    try: data = _http_json(url, timeout=5)
    except Exception: return ""
    entries = ((data.get("data") or {}).get("entries") or [])
    return "\n".join([(e.get("explain") or "").strip() for e in entries[:3] if e.get("explain")])


def _tr_hunyuan(text, target_lang, api_key):
    if not api_key: raise RuntimeError("未配置 SILICONFLOW_API_KEY")
    lang_name = LANG_NAMES.get(target_lang, '中文')
    prompt = f"把下面的文本翻译成{lang_name}，只输出译文，不要额外解释。\n\n{text}"
    data = {"model": SILICONFLOW_MODEL, "messages": [{"role": "user", "content": prompt}], "temperature": 0.1, "max_tokens": 4000, "stream": False}
    headers = {"Authorization": "Bearer " + api_key}
    resp = _http_json(SILICONFLOW_API_URL, data=data, headers=headers, timeout=25)
    choices = resp.get("choices") or []
    if not choices: raise RuntimeError("SiliconFlow 返回为空")
    return (((choices[0] or {}).get("message") or {}).get("content") or "").strip()


def _tr_google(text, target_lang):
    url = ("https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=" + urllib.parse.quote(target_lang) + "&dt=t&q=" + urllib.parse.quote(text))
    data = _http_json(url, timeout=2)
    return "".join(seg[0] for seg in (data[0] or []) if seg and seg[0])


def _deepl_lang(code):
    c = (code or '').split('-')[0].lower()
    return _DEEPL_LANG.get(c, 'EN' if c == 'en' else 'ZH')


def _tr_deepl(text, target_lang):
    """DeepL 匿名 oneshot 兜底源；匿名额度对部分方向会回原文，回原文按失败处理，不冒充译文。"""
    data = {"text": [text], "target_lang": _deepl_lang(target_lang)}
    resp = _http_json("https://oneshot-free.www.deepl.com/v1/translate",
                      data=data, timeout=6)
    tr = resp.get("translations") or []
    if not tr:
        return ""
    out = (tr[0].get("text") or "").strip()
    if not out or out.strip().lower() == text.strip().lower():
        return ""
    return out


def _tr_mymemory(text, target_lang):
    to = _mm_lang(target_lang)
    has_zh = any('\u4e00' <= ch <= '\u9fa5' for ch in text)
    # 按原文是否含中文判定源语言，避免 langpair 方向写死导致译反
    if has_zh:
        pair = f"zh-CN|{to}"
    else:
        src = 'en' if to.startswith('zh') else 'auto'
        pair = f"{src}|{to}"
    url = ("https://api.mymemory.translated.net/get?q=" + urllib.parse.quote(text) + "&langpair=" + urllib.parse.quote(pair))
    data = _http_json(url, timeout=6)
    txt = (data.get("responseData") or {}).get("translatedText", "")
    up = txt.upper()
    if "INVALID SOURCE" in up or "LANGPAIR" in up or "EXAMPLE:" in up:
        return ""
    return txt
