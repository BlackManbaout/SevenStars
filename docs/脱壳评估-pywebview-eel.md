# 脱壳可行性评估：PyWebView / Eel 替代 Electron 壳

> 评估对象：`desktop/shell/main.js`（Electron 主进程）承载的桌面挂件形态。
> 结论基于当前源码与 PyWebView 官方 API/Changelog、Eel 定位；未做 PoC 实测，能力差距以官方文档为准。

## 1. 结论先行

- **后端 Flask 业务完全不依赖壳**：页面、接口、数据、素材归档都在 `backend/app.py`，脱离 Electron 后照常运行。壳只负责「桌面容器 + 原生能力桥」。
- 当前形态是**透明穿透挂件**：空白区域鼠标穿透到下层桌面/壁纸，控件区域可交互；可压到桌面层之上普通应用之下，也可在打开面板时置顶；支持全局热键显隐、托盘常驻、外部网页独立子窗。这套形态**普通浏览器无法承载**。
- **PyWebView（WebView2/WinForms）可作为轻量替代的起点**，但内置能力只覆盖「无边框窗 + 双向 JS 桥 + 多窗」；透明、鼠标穿透、Z 序锚定、托盘、全局热键、子窗标题栏都要靠自行补 Win32 调用或第三方库，其中**透明穿透在 Windows 上是最大不确定项**。
- **Eel 不适合本形态**：它本质是起本地 HTTP 服务 + 打开系统浏览器窗口，窗口无边框、穿透、置顶锚定、托盘、热键等原生控制基本缺失，只能当普通网页应用。
- 若目标是「去掉 239.5MB 的 Electron 运行时、保留挂件形态」，**Tauri 能力对齐度最高**（原生 Win32 + WebView2，托盘/热键/多窗/透明均有官方能力），但需引入 Rust 工具链；Python 系里 PyWebView 是唯一可试的轻量路线，代价是要自己补齐原生层。

## 2. 壳职责拆解与各方案能力对照

| 壳职责（main.js 现状） | 纯浏览器 | Eel | PyWebView | Electron（现状） |
|---|---|---|---|---|
| 渲染 Flask 页面 | ✅ | ✅ | ✅ | ✅ |
| 拉起/巡检/回收后端、端口顺延 | ❌ 需另写启动器 | ⚠️ 需自己起进程 | ⚠️ 需自己起进程/守护 | ✅ 主进程托管 |
| 无边框窗口 | ❌ | ❌ | ✅ `frameless` | ✅ `frame:false` |
| 透明背景窗 | ❌ | ❌ | ⚠️ Windows 不支持 `transparent`；EdgeChromium 透明窗可响应鼠标事件，但**透明态鼠标/键盘事件受限** | ✅ `transparent` |
| 鼠标穿透（空白区点击落到下层，`forward` 命中测试） | ❌ | ❌ | ❌ 无原生 API，需自拿 HWND 调 `WS_EX_TRANSPARENT` | ✅ `setIgnoreMouseEvents(forward)` + 后端 ctypes 兜底 |
| Z 序锚定 Progman 之上 / 压底 / 置顶 | ❌ | ❌ | ⚠️ 仅 `on_top` 常驻置顶；压底/锚定 Progman 需自调 Win32 | ✅ 后端 `shell_native` ctypes 实现 |
| 工具窗（不进任务栏/Alt-Tab）、不可激活位 | ❌ | ❌ | ⚠️ `focus=False` 可不可聚焦；工具窗样式需自调 Win32 | ✅ `type:'toolbar'` + exstyle |
| 全局热键（`Ctrl+Alt+S` 显隐、`Ctrl+Shift+` 导航） | ❌ | ❌ | ❌ 无内置，需接 `keyboard`/`global-hotkeys` 类库 | ✅ `globalShortcut` |
| 系统托盘 + 菜单 | ❌ | ❌ | ❌ 无内置，需 `pystray` 配合 | ✅ `Tray` |
| 外部网页独立子窗 + 自绘标题栏 | ⚠️ 弹窗/标签 | ❌ 弱 | ✅ 支持多窗；标题栏注入能力弱于 Electron | ✅ `did-create-window` + JS 注入 |
| 剪贴板轮询落库 | ⚠️ Clipboard API 需权限/焦点 | ⚠️ 同左 | ⚠️ 需原生侧轮询 | ✅ 主进程 `clipboard.readText` |
| 原生通知 + 点击唤起 | ⚠️ Web Notification 需授权常驻 | ⚠️ 同左 | ⚠️ 需另接通知库 | ✅ `Notification` |
| 单实例锁 | ❌ | ❌ | ⚠️ 需自行实现 | ✅ `requestSingleInstanceLock` |

## 3. PyWebView 路线的具体差距与补齐手段

### 3.1 可直接复用的部分
- 后端 Flask、128 条路由、`shell_native.py` 已抽离的 Win32 窗口层级函数（句柄查找、穿透位、Z 序、置顶/压底、焦点归还、看门狗）。
- 现有 HTTP 桥：壳通过 `127.0.0.1:5000/shell/*` 与后端通信；换宿主后这套接口可保留，新宿主只需在窗口事件里调对应 `/shell/*`。
- 双向桥：PyWebView 的 `js_api` 可替代 Electron preload 暴露的 `shellAPI`（min/max/close、set-ignore-mouse、hold-top、global-nav、diag）。

### 3.2 必须自补的原生能力
1. **鼠标穿透 + 命中测试**：PyWebView 无 `setIgnoreMouseEvents(forward)`。需拿到 WebView2 窗体 HWND，沿用 `shell_native._apply_pointer_through` 翻转 `WS_EX_TRANSPARENT`；「进入控件区恢复可交互」的命中测试目前由前端 `elementFromPoint` 回调壳，新宿主要在 `js_api` 里暴露等价的穿透切换入口。
2. **Z 序与工具窗**：`_place_above_progman` / `_apply_bottom` / `_apply_top` / exstyle 固化可直接复用；PyWebView 窗口创建后取 HWND 交这套函数即可。
3. **托盘**：PyWebView 无内置托盘，接 `pystray`（Changelog 标注有 pystray 兼容性），菜单动作回调到窗口显隐/退出。
4. **全局热键**：接 `keyboard` 或 `global-hotkeys` 库注册显隐/导航组合键，回调经 `js_api` 转发渲染进程。
5. **后端守护**：PyWebView 主循环里起一个后端进程 + 健康巡检线程，替代 `main.js` 的 `spawnBackend`/`waitBackendReady`/不健康重启；退出时回收后端。
6. **单实例锁**：用命名 Mutex 或端口占用判断自行实现。

### 3.3 最大不确定项：Windows 透明窗
- 官方 API 标注 `transparent`「Not supported on Windows」；Changelog 仅提到 EdgeChromium「透明窗可响应鼠标事件」，同时注明透明态鼠标/键盘事件支持有限。
- 本挂件依赖**整窗透明 + 局部穿透 + 局部可交互**，若 WebView2 透明合成或穿透命中不达预期，需要回退方案（如不透明背景的边框化挂件，放弃桌面混合观感）。**这一项必须先做最小 PoC 验证，再决定是否整条路线推进。**

## 4. Eel 为什么不推荐

- Eel 的窗口是系统浏览器（默认 Chrome）打开的应用窗口，没有无边框、透明、穿透、置顶锚定、托盘、全局热键等窗口原生控制能力。
- 它适合「本地起服务 + 浏览器里跑一个普通界面」的工具型应用，不实现桌面挂件/桌面混合层。

## 5. 备选：Tauri（备查，本轮不展开）

- Rust + 系统 WebView2，官方提供透明窗、托盘、全局快捷键、多窗、无边框、单实例等能力，与 Electron 职责一一对应；壳体积可从约 239MB 降到个位数 MB。
- 代价：引入 Rust 工具链；现有 `main.js` 的窗口/IPC/托盘/热键逻辑要迁移到 Rust 侧 + JS bridge；WebView2 透明穿透与 Z 序同样需在 Windows 上实测。

## 6. 建议推进顺序

1. **先做 PyWebView 透明穿透 PoC**：一个无边框 WebView2 窗加载本地页面，验证透明背景、`WS_EX_TRANSPARENT` 翻转、取 HWND 调 `shell_native` 层级函数是否成立。通过再继续。
2. PoC 通过后，再迁托盘（pystray）、全局热键、后端守护、单实例锁与 `js_api` 桥。
3. 后端路由与 `shell_native` 保持现状不动；壳侧另起一个 `desktop/host_pywebview.py` 入口，与 Electron 壳并存，便于对照回退。
4. 若透明穿透 PoC 不成立，评估转 Tauri，或保留 Electron 壳。

## 7. 当前状态备注

- `shell_native.py` 已从 `app.py` 抽出，窗口层级/穿透逻辑与壳解耦，正是为脱壳预留的可复用层。
- 本轮未改动运行形态，Electron 壳仍为默认宿主；本评估不构成已实施的替代方案。
