# -*- coding: utf-8 -*-
"""翻译域蓝图：自动识别语种 → 词典本地优先 → 混元/Google/MyMemory/DeepL 逐级回退。

翻译提供者与缓存经 translation 模块；用量日志回写经 bp_apilog；
日志走 Flask current_app.logger，不反向引用 app。
"""
from flask import Blueprint, request, jsonify, current_app

import translation
from bp_apilog import log_api_usage

translate_bp = Blueprint('translate', __name__)


@translate_bp.route('/api/translate', methods=['POST'])
def api_translate():
    body = request.get_json(force=True, silent=True) or {}
    text = (body.get('text') or '').strip()
    api_key = (body.get('apiKey') or '').strip()
    target_lang = (body.get('targetLang') or 'auto').strip()
    if not text: return jsonify(ok=False, message='文本为空')
    if len(text) > 5000: text = text[:5000]

    if target_lang == 'auto':
        zh_count = sum(1 for ch in text if '\u4e00' <= ch <= '\u9fa5')
        total = len(text.replace(' ', '')) or 1
        to_en = (zh_count / total) > 0.15
        target_lang = 'en' if to_en else 'zh-CN'
        if not to_en and len(text) <= 24 and text.replace(' ', '').isalpha():
            try:
                d = translation._dict_youdao(text)
                if d:
                    log_api_usage('dict', len(text), True)
                    return jsonify(ok=True, to=target_lang, source='dict', text=d)
            except Exception: pass

    ck = (text, target_lang)
    if ck in translation._TR_CACHE:
        return jsonify(ok=True, to=target_lang, source='cache', text=translation._TR_CACHE[ck])

    def _cache_put(out):
        if not out or not out.strip(): return
        if len(translation._TR_CACHE) >= translation._TR_CACHE_MAX: translation._TR_CACHE.pop(next(iter(translation._TR_CACHE)))
        translation._TR_CACHE[ck] = out.strip()

    if api_key:
        try:
            out = translation._tr_hunyuan(text, target_lang, api_key)
            if out:
                _cache_put(out)
                log_api_usage('hunyuan', len(text), True)
                return jsonify(ok=True, to=target_lang, source='hunyuan', text=out)
        except Exception as e: current_app.logger.warning(f"Hunyuan 失败: {e}")

    try:
        out = translation._tr_google(text, target_lang)
        if out and out.strip():
            _cache_put(out)
            log_api_usage('google', len(text), True)
            return jsonify(ok=True, to=target_lang, source='google', text=out.strip())
    except Exception as e: current_app.logger.warning(f"Google 失败: {e}")

    try:
        out = translation._tr_mymemory(text, target_lang)
        if out and out.strip():
            _cache_put(out)
            log_api_usage('mymemory', len(text), True)
            return jsonify(ok=True, to=target_lang, source='mymemory', text=out.strip())
    except Exception as e: current_app.logger.warning(f"MyMemory 失败: {e}")

    try:
        out = translation._tr_deepl(text, target_lang)
        if out and out.strip():
            _cache_put(out)
            log_api_usage('deepl', len(text), True)
            return jsonify(ok=True, to=target_lang, source='deepl', text=out.strip())
    except Exception as e: current_app.logger.warning(f"DeepL 失败: {e}")

    log_api_usage('all_failed', len(text), False)
    return jsonify(ok=False, message='所有翻译服务均不可用')
