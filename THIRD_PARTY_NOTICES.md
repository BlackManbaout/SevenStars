# 第三方开源项目清单 / Third-Party Notices

按「运行时依赖 / 打包工具链 / 自研 / 在线服务」分类。仓库与许可证经本地代码扫描 + 在线核对；标注「版本未标注」的为打包时未保留版本元数据。

## 一、运行时直接依赖（随包运行 / 加载）

### 前端

1. **KaTeX 0.16.11** — 网页数学公式（TeX）排版
   - 引用方式：本地打包于 `desktop/backend/static/katex`（`katex.min.js` / `katex.min.css` / 字体）
   - 许可证：MIT（软件本体）；字体文件 `KaTeX_*` 采用 SIL OFL 1.1
   - 仓库：<https://github.com/KaTeX/KaTeX>

2. **Cropper.js 1.6.1** — 头像 / 图标 / 封面图片裁剪
   - 引用方式：cdnjs CDN 引入（`cropper.min.js` / `cropper.min.css`），未本地打包
   - 许可证：MIT © Chen Fengyuan
   - 仓库：<https://github.com/fengyuanchen/cropperjs>
   - 备注：离线环境需联网加载；如需完全离线，可把 js / css 下载到本地 static。

### 桌面壳

3. **Electron 45.4.1** — 透明 overlay 桌面壳窗框架（内置 Chromium + Node 运行时）
   - 许可证：MIT
   - 仓库：<https://github.com/electron/electron>

### 后端 Python

4. **Flask 3.1.3** — Web 后端框架（直接依赖），BSD-3-Clause，<https://github.com/pallets/flask>
5. **Werkzeug 3.1.9** — WSGI 工具库（Flask 传递依赖），BSD-3-Clause，<https://github.com/pallets/werkzeug>
6. **Jinja2** — 模板引擎（Flask 传递依赖），BSD-3-Clause，<https://github.com/pallets/jinja>
7. **MarkupSafe 3.0.4** — 模板安全转义（Jinja2 传递依赖），BSD-3-Clause，<https://github.com/pallets/markupsafe>
8. **itsdangerous 2.2.0** — 数据签名（Flask 传递依赖），BSD-3-Clause，<https://github.com/pallets/itsdangerous>
9. **click 8.5.1** — 命令行组件（Flask 传递依赖），BSD-3-Clause，<https://github.com/pallets/click>
10. **Pillow (PIL)** — 图标 / 封面裁剪与图像处理，MIT-CMU（HPND / PIL License），<https://github.com/python-pillow/Pillow>

## 二、打包工具链（仅构建期使用，不进入最终产品运行时）

11. **electron-builder 26.0.12** — Electron 应用打包，MIT，<https://github.com/electron-userland/electron-builder>
12. **PyInstaller** — 后端 / 文件选择守护进程打包为 exe，GPLv2-or-later 并附特殊例外（允许用其打包并分发非自由 / 商业产品，生成的 exe 无需附带 PyInstaller 许可或署名；少数文件为 Apache-2.0），<https://github.com/pyinstaller/pyinstaller>

## 三、自研部分（未借鉴外部开源代码）

- 壳主进程 `desktop/shell/main.js` / `desktop/shell/preload.js`：窗口、托盘、全局热键、后端拉起、IPC；
- 后端 `desktop/backend/app.py` / `desktop/backend/diagnostics.py` / `desktop/py/picker_daemon.py`：路由、数据模型、ctypes 窗口层级与鼠标穿透、文件选择守护、备忘录 / 壁纸 / 书签 / 音乐等业务逻辑；
- 前端 `desktop/backend/static/app.js` / `style.css` / `desktop/backend/templates/index.html`：界面布局、交互、HTML5 原生拖拽排序；
- Python 侧仅使用标准库（urllib、ctypes、tkinter、hashlib、zipfile 等）。

## 四、第三方在线服务（仅接口 / 站点入口，不计入开源代码复用）

- 翻译：Google Translate (gtx)、DeepL 免费端点、MyMemory、有道、百度翻译、金山词霸；
- AI 对话：DeepSeek、ChatGLM、ChatGPT、Claude、Gemini、Perplexity、豆包、通义千问、Kimi、文心一言、SiliconFlow；
- 搜索：Google / Bing / 百度；
- 内置推荐站点：视频 / 音乐 / 学术 / 漫画 / 邮箱 / 抠图设计修图等网页入口。

## 五、扫描结论

- 未发现 jQuery、Vue、React、lodash、dayjs、moment、axios、Tailwind、Bootstrap、SortableJS、DOMPurify、ECharts、Three.js 等内联第三方库；
- 源码中未发现指向其他仓库的 fork、转载、抄录代码片段或外部版权头注释。

## 字体（Google Fonts，SIL Open Font License 1.1）
- Ma Shan Zheng（马善政毛笔楷书）— `desktop/backend/static/fonts/MaShanZheng-Regular.ttf`，许可见 `MaShanZheng-OFL.txt`
- Zhi Mang Xing（志莽行书）— `desktop/backend/static/fonts/ZhiMangXing-Regular.ttf`，许可见 `ZhiMangXing-OFL.txt`

## 前端库
- Cropper.js 1.6.1（MIT）— `desktop/backend/static/vendor/cropper/cropper.min.js` / `cropper.min.css`（v1.0.7 起改为本地内置，不再依赖 cdnjs）
