# 七星启动器（SevenStars）

Windows 桌面「第二桌面」启动器：Electron 透明 overlay 壳窗 + Flask 后端（ctypes 原生层级 / 鼠标穿透），本地回环通信，整目录可拷贝迁移，不依赖写死的安装盘符或当前用户名。附带一个浏览器等效网页版薄服务。

> 仅支持 Windows。后端窗口层级与系统采集走 Windows ctypes 原生调用；Python 运行时仅依赖 Flask（及其传递依赖）与 Pillow。

## 目录结构

```
SevenStars/
├── desktop/                        # 桌面版：Electron 壳 + Flask 后端 + 打包脚本
│   ├── backend/                   #   【后端权威源码】Flask 应用
│   │   ├── app.py                 #   应用编排入口：路由聚合 / 保留的 data 绑定辅助
│   │   ├── paths / assets / datastore / documents / software_scan / shell_native / icon_extract / fs_scan / anim_assets / translation / web_utils / core_utils / security / diagnostics.py  # 基础层（单向依赖，不反向 import app）
│   │   ├── bp_<域>.py              #   按域拆分的 Flask Blueprint（23 个，notes…uploads）
│   │   ├── diagnostics.py          #   数据与路径体检
│   │   ├── 诊断报告.cmd
│   │   ├── templates/index.html
│   │   └── static/               #   app.js、style.css、katex/
│   ├── shell/                      #   【壳权威源码】Electron 主进程（打包进 app.asar）
│   │   ├── main.js                #   窗口 / 托盘 / 全局快捷键 / 后端拉起 / IPC
│   │   ├── preload.js
│   │   ├── package.json
│   │   └── icon.png
│   ├── py/
│   │   └── picker_daemon.py        # 文件选择守护进程源码
│   ├── scripts/                    # 打包 / 校验脚本（spec、asar、图标生成、校验）
│   ├── tools/                      # 审计 / 体检辅助脚本（不参与运行）
│   ├── start/启动器(推荐).bat       # 源码态启动入口（自动探测 Python、安装 Flask）
│   └── requirements.txt            # 后端 Python 依赖
├── web/                            # 网页版：等效浏览器前端（Flask 反向代理薄服务，共用同一后端）
│   ├── app.py                      # 首页托管 + /api/、/static/、/shell/ 反向代理
│   ├── templates/index.html        # 与桌面端同源同版的页面
│   ├── 启动网页版.cmd               # Windows 双击启动脚本
│   ├── requirements.txt            # 网页版依赖（仅 Flask）
│   └── README.md
├── README.md                       # 本说明
├── LICENSE                         # MIT
└── THIRD_PARTY_NOTICES.md           # 第三方开源项目与许可清单
```

## 源码态运行

### 1. 后端（Flask）

```powershell
# 安装依赖（Flask + Pillow；其传递依赖随装）
python -m pip install -r desktop\requirements.txt

# 直接运行后端源码（模板 / 静态资源相对 app.py 所在目录解析）
python desktop\backend\app.py
```

默认监听 `http://127.0.0.1:5000`，优先用 Microsoft Edge 自动打开（未安装 Edge 时回退系统默认浏览器）。

### 2. 壳（Electron，开发态）

```powershell
cd desktop\shell
npm install        # 安装 electron / electron-builder
npm start          # 等价 electron .
```

开发态壳通过环境变量 `SEVEN_STARS_PYTHON` 指定解释器；未指定时按 `python` → `py` → `%LOCALAPPDATA%\Programs\Python\Python3xx` 顺序探测，并自动定位 `desktop\backend\app.py`。

### 3. 一键入口

`desktop\start\启动器(推荐).bat`：自动探测 Python、缺 Flask 时自动安装、清理旧 Python 实例、拉起后端并打开浏览器。

### 4. 网页版（浏览器访问，共用同一后端）

```powershell
cd web
pip install -r requirements.txt
python app.py      # 默认 http://127.0.0.1:5050
```

薄服务只做「页面同源托管 + 接口 / 素材反向代理」，不复制后端业务逻辑；数据与素材全部来自本机正在运行的后端。详见下文「网页版操作说明」与 `web/README.md`。

## 网页版操作说明

网页版是桌面端的浏览器等效入口：页面与桌面端同源同版，布局与交互一致；真实数据、头像 / 封面 / 壁纸 / 音乐 / 图标等素材全部来自本机正在运行的七星后端，网页版本身只做同源托管与反向代理。

### 启动前提

1. 本机七星后端已启动，监听 `127.0.0.1:5000`（桌面端启动后即在后台运行；也可先按上文「后端（Flask）」单独起后端）。
2. 已安装 Python 3.10+，并安装网页版依赖：

   ```powershell
   cd web
   pip install -r requirements.txt
   ```

### 启动与访问

- Windows：双击 `web\启动网页版.cmd`；
- 或命令行：

  ```powershell
  cd web
  python app.py
  ```

  启动后在浏览器访问 <http://127.0.0.1:5050>。

### 可用功能

浏览器内可直接使用，页面与桌面端一致：

- **首屏布局**：壁纸 / 动态视频铺底、顶部栏（左上角心形品牌动画图标 66px + 「七星 / SEVEN STARS · Septem Stellae」品牌文字、玻璃搜索框、本地下拉、图标组、头像昵称）、左侧分类导航、底部横向应用卡片条、右侧悬浮挂件。
- **快捷轮盘（Tab）**：非输入状态下**按住 <kbd>Tab</kbd>** 唤出 GTA5 式八格径向菜单（网页版 / 工作站 / 整合包 / 设置 / 推荐网页 / 音乐库 / 备忘录 / 主界面）；打开瞬间即按鼠标当前方向预选扇区（无需先晃鼠标），滑动实时高亮，**松开 <kbd>Tab</kbd> 即进入当前高亮扇区对应页面**（没滑动直接点按 Tab 或停在中心盘则视为取消）；左键 / <kbd>Enter</kbd> 仍可进入，<kbd>Esc</kbd> 取消退出。扇区命中与绘制对齐（v22 修正：去掉原先 +22.5° 偏移，高亮不再比鼠标偏半格），关闭时按旧 rwSel 清残留 active 高亮。紫金配色与终焉时钟统一；遮罩不做背景模糊、扇区不做重滤镜与旋转装饰、鼠标移动按帧合并，按住 Tab 不会反复开关。顶栏 📝 笔记按钮已移除（含 Tab 角标），备忘录统一从轮盘「备忘录」扇区进入；完整说明见 🖊「快捷键说明」。
- **时钟已移除（v18）**：右上 `Time and Date`（25 / DECEMBER）与右侧 `Real'sWave`（00'xx / Dec.26）两块复刻钟、虚线圆环装饰、`◷ 显示时钟` 恢复按钮全部删除，模板 / CSS（含 Gobold/Porter 字体声明与响应式）/ JS（`initHofClock` 定时器、拖动、命中白名单与热区）/ README 条目一并清理。**纯玻璃质按钮（v18 Liquid Glass）**：`.dock-btn`（左侧分类）、`.app-dock-btn`、`.suspend-dock .suspend-item`、`.top-btn`、`.music-btn`、`.user-btn` 与居中搜索栏 `.search-bar-inner` 用清透玻璃（`.dock-btn/.top-btn/.user-btn/...` 的玻璃层在 `::after`，`z-index:-1`、`isolation:isolate`，按钮本体透明无边框；搜索栏直接作用在玻璃本体上）：`backdrop-filter: url(#lgGlass) blur(1.2px) saturate(195%) brightness(1.10)`——`#lgGlass` 是模板 `<body>` 后的 SVG 滤镜（feTurbulence `baseFrequency 0.020 0.026` + feGaussianBlur 1.6 + feDisplacementMap `scale 30`），只对背后的壁纸做透镜弯折（必须写在 backdrop-filter 里，写成 `filter: url()` 会让 Chromium 把整页卡片一起扭曲；用 `@supports (backdrop-filter: url())` 兜底退回纯 blur）；再加 135° 斜向镜面反光带 + 极薄白 tint + 非对称镜面内描边 + 底部内暗边 + 落影；悬停更亮、按下缩 .965，搜索栏聚焦时蓝色描边；选中态为蓝色玻璃。**右侧 4 个圆形按钮（AI 工作台 / 桌宠 / 便利贴 / 办公区 `.hub-btn`）恢复原样**：深色实心圆 `rgba(19,23,34,.82)` + 1px 描边 + 落影，不再套玻璃。**左上角品牌动画图标（v18）**：`.sun-icon` 42px → **66px**（与左侧栏按钮同大），「七星」文字间距 12px；左侧分类栏 `.side-dock` 下移 `top:112px → 150px` 给它让出空间；释放特效放大态 74px；「七星 / SEVEN STARS · Septem Stellae」文字随图标配大——主标 15→20px、副标 9.5→11.5px、行距 3px（释放特效 24/14px，窄屏 17/10.5px）。底部行标题「全部应用」与其左侧铅笔图标按钮：文字 12→16px、`.sc-title-btn` 24→32px（字号 13→17px、圆角 10px），间距 10px。右侧 Dock `.side-dock-right` 下移 `top:540px → 580px`。**「七星」墨黑毛笔楷书 + 墨黑小字（v22，v21 曾用金色志莽行书）**：`static/fonts/` 放入两款 SIL OFL 开源毛笔字体并在模板 `<head>` `preload`、`style.css` 顶部声明 `@font-face`——「马善政毛笔楷书」`MaShanZheng-Regular.ttf`（笔锋顿挫、有急停收笔）与「志莽行书」`ZhiMangXing-Regular.ttf`。`.brand-main` 用 `'MaShanZheng','ZhiMangXing',serif`、32px、字距 .06em、墨黑 `#0b0b10`，去掉金色渐变，改为三层白色柔光 `filter:drop-shadow(0 0 1px rgba(255,255,255,.92)) drop-shadow(0 0 7px rgba(255,255,255,.62)) drop-shadow(0 0 15px rgba(255,255,255,.32))` 保证深色壁纸上可读；释放特效态 36px，窄屏 26px。小字 `.brand-sub` 用志莽行书、14px、墨黑 `#0b0b10` + 白色柔光 `text-shadow`；释放特效态 16px，窄屏 12px。（早期版本曾复刻 Rainmeter 插件 `Jess in snow` 的时钟并加虚线圆环，v13–v17 的怀表/虚线/玻璃迭代均已随移除作废。）
- **应用**：分类过滤、封面卡片、应用启动与网页面板。
- **备忘录**：笔记列表、编辑器（逐行翻译、重点标注、上标 / 下标 / 分数 / 公式等工具条）。
- **音乐库**：曲目列表、播放控制、音量 / 倍速、分组 / 循环 / 轮播、收藏与喜爱。
- **推荐网页 / 书签**：站点列表、内嵌多标签面板（地址栏 / 前往 / 刷新 / 外部打开 / 关闭）。
- **个人资料 · 设置**：头像、昵称、签名、生日，以及壁纸 / 音乐 / 自启 / 挂件等偏好。
- 其余面板（软件管理、壁纸、文档、网盘 / VPN、提醒、剪贴板等）沿用桌面端自带逻辑，经同一后端接口与素材代理访问。

### 浏览器环境的降级边界

- **桌面壳专属能力不可用或降级**：全局快捷键、窗口置顶 / 压底 / 拖拽挂起、提权启动、原生文件选择守护、Nexus dock 联动等依赖 Electron 壳的动作，纯浏览器下没有对应能力。
- **写操作**：页面自带的新增 / 编辑 / 删除等动作走后端接口；其中需要原生对话框、提权或壳守护的个别步骤在浏览器下可能失败，其余以桌面端为准。
- **站点内嵌**：部分站点通过 `X-Frame-Options / CSP` 禁止被 iframe 嵌入；面板空白或加载失败时，点「外部打开 ↗」在系统默认浏览器中访问。
- **裁剪库**：头像 / 图标裁剪依赖 cdnjs 上的 cropperjs，需联网；离线不影响首屏浏览。
- **依赖本机后端**：数据与静态素材均来自本机 `127.0.0.1:5000`，脱离本机后端后无法独立取数；后端未启动时页面返回 502，提示先启动桌面端后端。

### 网页版环境变量（可选）

| 变量      | 说明                         | 默认值                   |
| --------- | ---------------------------- | ------------------------ |
| `BACKEND` | 七星后端地址                 | `http://127.0.0.1:5000`  |
| `PORT`    | 本网页版服务端口             | `5050`                   |

## 运行时数据目录（首启自动生成，不入库）

> 下列目录与 `data.json` 都属于可写用户数据，已在 `.gitignore` 中排除，仓库内不携带；后端首次启动时自动创建空骨架，整目录可随便携根一起拷贝迁移。

源码态落在 `desktop/` 目录下；打包态落在便携根目录（环境变量 `SEVEN_STARS_ROOT` 可指定），目录不可写时兜底 `%APPDATA%\SevenStars`。

```
APP_ROOT/
├── data/
│   ├── data.json          # 全部配置：应用卡片、书签、笔记、头像/封面引用、品牌动画、软件分类等
│   └── api_log.json       # 接口日志
├── backup/                # 备份
└── static/
    ├── uploads/
    │   ├── wallpaper/          # 壁纸
    │   ├── wallpaper_h264/     # 视频壁纸转码
    │   ├── avatar/             # 当前头像
    │   ├── avatar_history/     # 头像历史
    │   ├── cover/              # 应用封面（含 apps/<app_id>/ 各应用封面历史）
    │   ├── audio/              # 音频
    │   └── screenshots/        # 截图
    ├── music/                  # 音乐库
    └── ico/
        ├── icon.png / icon.ico  # 当前生效图标产物（固定留在 ico 根）
        ├── icon/
        │   ├── files/           # 图标候选图片
        │   └── history/         # 图标历史留痕
        ├── anim/
        │   ├── files/           # 当前品牌动画正片 mp4/webm/gif
        │   ├── cover/           # 当前品牌动画封面帧
        │   └── history/
        │       ├── files/       # 历史正片副本（误删可还原）
        │       └── cover/       # 历史封面副本
        └── backup/              # 旧 .bak 备份归档
```

| 模块 | 素材目录 | 清单 / 引用存放位置 |
|---|---|---|
| 整合包 / 软件清单 | 无独立素材目录 | `data.json` 的 `apps`、`custom_software`、`software_categories`、`folders`；程序指向本机磁盘 / 注册表 |
| 头像 | `uploads/avatar/`、`uploads/avatar_history/` | `data.json` 的 `profile.avatar`、`asset_history.avatar` |
| 品牌动画 | `ico/anim/files/`、`ico/anim/cover/`、`ico/anim/history/files/`、`ico/anim/history/cover/` | `data.json` 的 `brand_anim` |
| 启动器图标 | `ico/icon.png`、`ico/icon.ico`、`ico/icon/files/`、`ico/icon/history/` | `data.json` 图标引用；缺省回退内置 `desktop/shell/icon.png` |

首启以上条目均为空骨架；本机软件、头像、动画、封面、音乐、壁纸需在使用者自己的机器上重新添加。

## 打包流程

> 打包产物输出到 `desktop/dist/`；部署时把 `SevenStarsBackend.exe` 与其 `_internal\` 目录、`picker_daemon.exe` 放入运行目录 `resources\core\`，`app.asar` 放入运行目录 `resources\`。

### 打包方式：脚本 / 配置驱动，不手工改 exe

三条产物线全部由命令行打包器 + 配置文件产出，无需手工编辑 PE 资源：

| 产物 | 打包器 | 配置 / 脚本 | 触发命令 |
|---|---|---|---|
| 后端 `SevenStarsBackend.exe` | PyInstaller | `desktop/scripts/backend-pkg.spec` | `python -m PyInstaller desktop\scripts\backend-pkg.spec` |
| `picker_daemon.exe` | PyInstaller | `desktop/scripts/picker.spec` | `python -m PyInstaller desktop\scripts\picker.spec` |
| 壳 `app.asar` | Node 打包脚本 | `desktop/scripts/asar-pack.js` | `node desktop\scripts\asar-pack.js` |
| 壳 `七星启动器.exe`（便携 / 目录） | electron-builder | `desktop/shell/package.json` 的 `build` 字段 | `npm run build:dir` / `build:portable` |

打包有先后依赖：**先出后端 onedir 与 `picker_daemon.exe`，再打壳**；electron-builder 的 `extraResources` 会把 `desktop/dist/SevenStarsBackend` 目录与 `picker_daemon.exe` 自动塞进运行包 `core/`。

### 后端主包

```powershell
python -m PyInstaller desktop\scripts\backend-pkg.spec --noconfirm `
  --distpath desktop\dist --workpath desktop\build_tmp
```

### 文件选择守护进程

```powershell
python -m PyInstaller desktop\scripts\picker.spec --noconfirm `
  --distpath desktop\dist --workpath desktop\build_tmp
```

### 壳 app.asar

将 `desktop/shell/` 下的 `main.js`、`preload.js`、`package.json`、`icon.png`（排除 `*.bak-*` 备份）打包为 `desktop/dist/app.asar`：

```powershell
node desktop\scripts\asar-pack.js
```

### 部署前停进程

覆盖产物前先结束：`SevenStarsBackend`、`七星启动器`、`picker_daemon`。运行中的进程会占用 exe 与 `_internal\`，无法直接覆盖。

### 打包前置条件与注意事项

- **工具链需在位**：后端打包依赖 PyInstaller 与后端依赖（Flask、Pillow）；壳打包依赖 `node_modules` 中的 electron、electron-builder，以及 7zip / nsis / electron 等本地缓存。首次构建需联网下载，缓存齐全后可离线出包。
- **打包顺序**：后端 onedir → `picker_daemon.exe` → 壳 asar / exe；壳的 `extraResources` 以前两步产物为输入，顺序颠倒会导致运行包缺后端。
- **picker 需用完整 Python 打包**：`picker_daemon.exe` 依赖 tkinter 文件选择对话框，必须用自带完整 Tcl/Tk（`_tkinter.pyd`、`tk86t.dll`、`tcl/` 脚本库）的 CPython 解释器打包；精简 / 嵌入式 Python 缺这些组件，打出的守护进程会在启动时报 `No module named 'tkinter'` 并退出。后端不依赖 tkinter，可用任意装好 Flask / Pillow 的解释器。
- **网络超时不代表脚本失效**：electron-builder 偶发在取发布元数据阶段联网超时；只要本地依赖与缓存已就位，不影响离线出包。
- **图标在编译期写入**：exe 图标由 PyInstaller spec 的 `icon` 与 electron-builder 的 `win.icon` 在打包时嵌入 PE 资源段；更换图标需重新走打包，不支持运行时回写 exe。
- **用户数据不打入包**：壁纸、头像、封面、音乐、品牌动画、运行日志均落在便携可写根目录（`.gitignore` 已排除），产物包内只带空骨架。
- **总装脚本**：当前各产物为分步命令 + spec / 配置驱动；如需一键出包，可将「后端 → picker → 壳 → 组装成品目录 → 压缩 zip」串为一个脚本，顺序与上述依赖一致。

## 环境变量（均有默认值，无需设置即可运行）

| 变量 | 作用 | 默认 |
|------|------|------|
| `SEVEN_STARS_PORT` | 后端监听端口 / 壳回连端口（两端一致） | `5000` |
| `SEVEN_STARS_HOST` | 后端监听地址，默认仅本机回环 | `127.0.0.1` |
| `SEVEN_STARS_OPEN_BROWSER` | `1` 时打包态启动后自动打开浏览器（网页版 `--web` 等价） | 关 |
| `SEVEN_STARS_ROOT` | 可写数据根目录（数据 / 备份 / 上传素材 / 音乐 / 日志）；只读介质兜底 `%APPDATA%\SevenStars` | 便携根目录 |
| `SEVEN_STARS_PYTHON` | 开发态指定 Python 解释器绝对路径 | 自动探测 |
| `SEVEN_STARS_HOTKEY` | 壳窗显隐全局快捷键 | `CommandOrControl+Alt+S` |
| `SEVEN_STARS_NAV_PREFIX` | 全局导航组合键前缀 | `Ctrl+Shift+` |
| `STARS_ENABLE_GPU` | `1` 时启用 GPU 合成；默认软件渲染 | 软件渲染 |
| `STARS_OPAQUE` | `1` 时窗口不透明（调试用） | 透明 |
| `SHELL_DEBUG` | `1` 时打开渲染进程 DevTools | 关 |
| `STARS_LEGACY_ROOTS` | 分号分隔的历史包根目录，用于兼容旧 data.json 残留绝对路径 | 空 |

## 可移植性说明

- **路径解析**：打包态按 `sys.executable` / `sys._MEIPASS` / `process.resourcesPath` / `process.execPath` 定位资源；源码态按 `__file__` / `__dirname` 定位。无写死的安装盘符、安装目录或当前用户名。
- **用户目录**：一律通过 `USERPROFILE`、`LOCALAPPDATA`、`APPDATA`、`ProgramData`、`PUBLIC`、`TEMP` 等环境变量获取。
- **数据与素材不打入包**：上传壁纸 / 头像 / 封面 / 音乐 / 运行日志落在便携根目录，随目录一起迁移（已在 `.gitignore` 中排除，不入库）。
- **端口冲突**：默认 5000；被占用时设置 `SEVEN_STARS_PORT` 换端口，壳与后端自动对齐。

## 本地工具 / 数据说明

- 应用卡片、整合包软件清单、Wallpaper Engine 放行规则属于本机功能数据；骨架在新机器上可独立启动，这些条目需按本机软件重新指向。
- `desktop/tools/` 下为数据审计与路由体检脚本，不参与产品运行。

## 开发自检与纯净包组装

### 本地自检（提交 / 出包前）

```powershell
python desktop\scripts\ci_check.py
```

依次执行后端语法编译、双模板一致性校验、`tests/` 下的 unittest 回归；任一失败即非零退出。

### 已落地的清理与加固

- 依赖口径对齐并固定：后端 `Flask==3.1.3` / `Werkzeug==3.1.9`，网页版 Flask 区间与后端一致。
- KaTeX 字体仅保留 woff2（剔除 ttf / woff），现代 Chromium / Edge 均可正常渲染。
- 两份 `index.html` 逐行对齐，并由 `check_templates.py` 防止再次漂移。
- 新增 `desktop/backend/security.py`：回环来源校验（拒绝非回环地址与非回环跨源 Origin）、笔记富文本白名单清洗（剥离 `script / iframe / on* 事件 / javascript: 与非图片 data: 协议`）。
- `.gitignore` 补齐开发期备份与本地环境文件排除规则。

### 组装干净运行包

```powershell
python desktop\scripts\assemble_clean.py --src "<现有运行包根>" --dst "dist-clean"
```

脚本只搬运已编译产物，剔除备份目录 / `*.bak*` / 用户素材 / 多余语言包 / 日志，并重建空素材骨架；**不会改动源运行包**。

### 已知边界（后续迭代项）

- 后端已按基础层 + 23 个按域 Blueprint 完成模块化拆分（app.py 6545 → 2551 行，路由恒定 129 条，依赖单向无环）；剩余绑 `data` dict / datastore 门面 / Win32 壳态的中高耦合簇（icon、software、wallpapers、uploads 去重、office/netdisk 扫描等）仍留 app，待门面收拢后再拆。`static/app.js` 仍是大体量前端单文件。
- 安全加固已随本轮重新构建进入后端 `SevenStarsBackend.exe`、`picker_daemon.exe` 与 `app.asar`；Electron 壳 `七星启动器.exe` 沿用旧包二进制，未重新走 electron-builder 打包。产物目前仅通过后端 `--diag` 冒烟，完整 GUI 启动回归尚待在解压后的干净包内实测。
- `tests/` 覆盖安全模块（sanitize / 回环校验）与边界加固（`test_robustness.py`：收藏 URL 协议白名单、非字符串字段）；窗口层级、注册表定位等强 Windows 耦合逻辑尚未补自动化测试。

## v1.0.7 说明（2026-12-26）

- **UI**：左上角「七星」改为黑色毛笔楷书 *Ma Shan Zheng*（32px、墨黑 `#0b0b10` + 白色柔光），小字改用行书 *Zhi Mang Xing* 墨黑；两款字体本地内置（SIL OFL），并保留白色柔光提升深色壁纸可读性。Tab 快捷轮盘改为「按住 Tab 唤出 → 滑动高亮 → 松开 Tab 进入」，Esc 取消且松开不误触。
- **边界加固**：收藏仅接受 `http/https`（拒绝 `javascript:` / `data:` / `file:` 等）；笔记、文件夹、提醒、剪贴板接口对非法 JSON / 非字符串字段返回 400 或强转，不再 500；恶意富文本继续白名单清洗。
- **离线与首屏**：Cropper.js 由 cdnjs 外链改为内置 `static/vendor/cropper/`，页面零外部请求，断网/代理环境不卡加载。
- **实测（本机，Werkzeug 后端）**：61 项功能 / 边界 / 性能测试全通过，17 项单元测试通过；所有 GET 接口中位耗时 1.6–126 ms（最慢 `/api/docs` 126 ms），16 并发 96 请求全部 200（p95 364 ms，约 90 req/s）；真实页面首次加载 DOMContentLoaded ≈ 0.53 s、可交互 ≈ 0.71 s，二次加载 ≈ 0.43 s，均低于 1 s，无需性能改造。

### 2026-12-26 更新（同版本重新发布）

- **启动防灰屏**：透明壳窗口等页面真正加载成功、完成首帧绘制后再显示；8 秒兜底看门狗在页面未加载时触发重载恢复而非强行显示，显示后轻推一次不透明度并重绘一帧触发 DWM 重新合成，修复偶现启动灰屏。
- **截断名称看全名**：办公区、壁纸列表、应用内文件浏览器（壁纸 / 图标 / 历史头像等子界面）与历史头像列表等被省略号截断的名称，鼠标停留约 0.35 s 后在下方弹出宽度自适应的完整名称小框，移开即消失，且不再弹出重复的系统提示框。
- **挂起面板按钮样式**：右侧挂起后的面板按钮（设置、笔记、浏览器、AI 面板等）统一改为纯黑实心填充 + 1px 品牌蓝边框（`#3b82f6`）；鼠标悬停时边框加亮为 `#60a5fa`，并伴随 6% 放大、左上轻移与蓝色光晕的轻微弹出效果。
- **素材扩展名规范化**：重命名 / 导入统一先剥掉名称里自带的全部媒体扩展名（`.mp4.mp4` → `.mp4`），扩展名只按原文件补一次；同名确认不再误生成 `_1.mp4`；启动时自动清理历史遗留的重复扩展名文件并同步更新数据引用（本次已修复 `EVA 超限.mp4.mp4`、`绘梨衣 白王.mp4.mp4` 两处）。

## 许可

源码以 **MIT** 许可发布，见 [`LICENSE`](./LICENSE)；第三方组件与字体的许可证见 [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md)。
