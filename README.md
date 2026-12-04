# 七星启动器（SevenStars）

Windows 桌面「第二桌面」启动器：Electron 透明 overlay 壳窗 + Flask 后端（ctypes 原生层级 / 鼠标穿透），本地回环通信，整目录可拷贝迁移，不依赖写死的安装盘符或当前用户名。附带一个浏览器等效网页版薄服务。

> 仅支持 Windows。后端窗口层级与系统采集走 Windows ctypes 原生调用；Python 运行时仅依赖 Flask（及其传递依赖）与 Pillow。

## 目录结构

```
SevenStars/
├── backend/                      # 【后端权威源码】Flask 应用
│   ├── app.py                    #   路由 / 数据模型 / 路径解析 / ctypes 层级
│   ├── diagnostics.py             #   数据与路径体检
│   ├── 诊断报告.cmd
│   ├── templates/index.html
│   └── static/                   #   app.js、style.css、katex/
├── shell/                        # 【壳权威源码】Electron 主进程（打包进 app.asar）
│   ├── main.js                   #   窗口 / 托盘 / 全局快捷键 / 后端拉起 / IPC
│   ├── preload.js
│   ├── package.json
│   └── icon.png
├── py/
│   └── picker_daemon.py          # 文件选择守护进程源码
├── tools/                        # 审计 / 体检辅助脚本（不参与运行）
├── start/启动器(推荐).bat         # 源码态启动入口（自动探测 Python、安装 Flask）
├── scripts/                      # 打包 / 校验脚本（spec、asar、图标生成、校验）
├── web/                          # 等效网页版薄服务（Flask 反向代理，共用同一后端）
├── requirements.txt              # 后端 Python 依赖
├── LICENSE                       # MIT
└── THIRD_PARTY_NOTICES.md         # 第三方开源项目与许可清单
```

## 源码态运行

### 1. 后端（Flask）

```powershell
# 安装依赖（Flask + Pillow；其传递依赖随装）
python -m pip install -r requirements.txt

# 直接运行后端源码（模板 / 静态资源相对 app.py 所在目录解析）
python backend\app.py
```

默认监听 `http://127.0.0.1:5000`，优先用 Microsoft Edge 自动打开（未安装 Edge 时回退系统默认浏览器）。

### 2. 壳（Electron，开发态）

```powershell
cd shell
npm install        # 安装 electron / electron-builder
npm start          # 等价 electron .
```

开发态壳通过环境变量 `SEVEN_STARS_PYTHON` 指定解释器；未指定时按 `python` → `py` → `%LOCALAPPDATA%\Programs\Python\Python3xx` 顺序探测。

### 3. 一键入口

`start\启动器(推荐).bat`：自动探测 Python、缺 Flask 时自动安装、清理旧 Python 实例、拉起后端并打开浏览器。

### 4. 网页版（浏览器访问，共用同一后端）

```powershell
cd web
pip install -r requirements.txt
python app.py      # 默认 http://127.0.0.1:5050
```

薄服务只做「页面同源托管 + 接口 / 素材反向代理」，不复制后端业务逻辑；数据与素材全部来自本机正在运行的后端。详见 `web/README.md`。

## 运行时数据目录（首启自动生成，不入库）

> 下列目录与 `data.json` 都属于可写用户数据，已在 `.gitignore` 中排除，仓库内不携带；后端首次启动时自动创建空骨架，整目录可随便携根一起拷贝迁移。

源码态落在源码根目录；打包态落在便携根目录（环境变量 `SEVEN_STARS_ROOT` 可指定），目录不可写时兜底 `%APPDATA%\SevenStars`。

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
| 启动器图标 | `ico/icon.png`、`ico/icon.ico`、`ico/icon/files/`、`ico/icon/history/` | `data.json` 图标引用；缺省回退内置 `shell/icon.png` |

首启以上条目均为空骨架；本机软件、头像、动画、封面、音乐、壁纸需在使用者自己的机器上重新添加。

## 打包流程

> 打包产物输出到 `dist/`；部署时把 `SevenStarsBackend.exe` 与其 `_internal\` 目录、`picker_daemon.exe` 放入运行目录 `resources\core\`，`app.asar` 放入运行目录 `resources\`。

### 打包方式：脚本 / 配置驱动，不手工改 exe

三条产物线全部由命令行打包器 + 配置文件产出，无需手工编辑 PE 资源：

| 产物 | 打包器 | 配置 / 脚本 | 触发命令 |
|---|---|---|---|
| 后端 `SevenStarsBackend.exe` | PyInstaller | `scripts/backend-pkg.spec` | `python -m PyInstaller scripts\backend-pkg.spec` |
| `picker_daemon.exe` | PyInstaller | `scripts/picker.spec` | `python -m PyInstaller scripts\picker.spec` |
| 壳 `app.asar` | Node 打包脚本 | `scripts/asar-pack.js` | `node scripts\asar-pack.js` |
| 壳 `七星启动器.exe`（便携 / 目录） | electron-builder | `shell/package.json` 的 `build` 字段 | `npm run build:dir` / `build:portable` |

打包有先后依赖：**先出后端 onedir 与 `picker_daemon.exe`，再打壳**；electron-builder 的 `extraResources` 会把 `dist/SevenStarsBackend` 目录与 `picker_daemon.exe` 自动塞进运行包 `core/`。

### 后端主包

```powershell
python -m PyInstaller scripts\backend-pkg.spec --noconfirm `
  --distpath dist --workpath build_tmp
```

### 文件选择守护进程

```powershell
python -m PyInstaller scripts\picker.spec --noconfirm `
  --distpath dist --workpath build_tmp
```

### 壳 app.asar

将 `shell/` 下的 `main.js`、`preload.js`、`package.json`、`icon.png`（排除 `*.bak-*` 备份）打包为 `dist/app.asar`：

```powershell
node scripts\asar-pack.js
```

### 部署前停进程

覆盖产物前先结束：`SevenStarsBackend`、`七星启动器`、`picker_daemon`。运行中的进程会占用 exe 与 `_internal\`，无法直接覆盖。

### 打包前置条件与注意事项

- **工具链需在位**：后端打包依赖 PyInstaller 与后端依赖（Flask、Pillow）；壳打包依赖 `node_modules` 中的 electron、electron-builder，以及 7zip / nsis / electron 等本地缓存。首次构建需联网下载，缓存齐全后可离线出包。
- **打包顺序**：后端 onedir → `picker_daemon.exe` → 壳 asar / exe；壳的 `extraResources` 以前两步产物为输入，顺序颠倒会导致运行包缺后端。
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
- `tools/` 下为数据审计与路由体检脚本，不参与产品运行。

## 许可

源码以 **MIT** 许可发布，见 [`LICENSE`](./LICENSE)；第三方组件与字体的许可证见 [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md)。
