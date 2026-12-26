const { app, BrowserWindow, Tray, Menu, globalShortcut, ipcMain, nativeImage, screen, clipboard, Notification, shell } = require('electron');
const { spawn } = require('child_process');
const path = require('path');
const http = require('http');
const net = require('net');
const fs = require('fs');

const ROOT = path.join(__dirname, '..');
// 开发态后端源码目录：desktop/backend（打包态后端走 resources/core 内嵌 exe）
const BE_DIR = path.join(ROOT, 'backend');
const APP_PY = path.join(BE_DIR, 'app.py');
let PORT = Number(process.env.SEVEN_STARS_PORT) || 5000;
let BASE_URL = `http://127.0.0.1:${PORT}/`;
// 默认端口被外部进程占用时，依次顺延到这些空闲端口，避免被抢占后健康检查死循环
const PORT_FALLBACKS = [5050, 5051, 5052, 5053, 5054, 5055, 5056, 5057, 5058, 5059];
function refreshBaseUrl() { BASE_URL = `http://127.0.0.1:${PORT}/`; }
const HOTKEY = process.env.SEVEN_STARS_HOTKEY || 'CommandOrControl+Alt+S';
// 全局导航组合键前缀：不依赖壳窗口焦点即可触发卡片导航，回调只转发消息、不 focus、不抬层级。
// 可通过环境变量覆盖，如 SEVEN_STARS_NAV_PREFIX="Alt+"。
// 用 Ctrl+Shift+ 前缀：与显隐热键 Ctrl+Alt+S 修饰分开避免撞键，也避开 Alt+字母的菜单助记符占用。
const NAV_PREFIX = process.env.SEVEN_STARS_NAV_PREFIX || 'Ctrl+Shift+';

// 渲染策略由 env 驱动，便于隔离复测（命令行开关需在窗口/渲染进程启动前挂）：
//   默认（路径 A）：保留硬件加速，纯默认 GPU 合成，不挂任何合成/后端/DComp 定制开关（对齐 HAYA 线上透明宠物配置）。
//   STARS_SOFT=1：软件合成基线（disableHardwareAcceleration + disable-gpu-compositing），回退对照。
//   STARS_ENABLE_GPU=1：显式 GPU 后端复测（in-process-gpu / disable-gpu-sandbox / 可选 angle|gl 后端 / 可选 CPU 合成中间态）。
// 软件渲染下 transform/opacity/阴影过渡走 CPU 逐帧重绘，故前端配合手动滚动对齐、镀层纯 opacity 等降载。
if (process.platform === 'win32') {
  const soft = process.env.STARS_SOFT === '1';
  const gpuProbe = process.env.STARS_ENABLE_GPU === '1';
  if (soft) {
    app.disableHardwareAcceleration();
    app.commandLine.appendSwitch('disable-gpu-compositing');
  } else if (gpuProbe) {
    app.commandLine.appendSwitch('in-process-gpu');
    app.commandLine.appendSwitch('disable-gpu-sandbox');
    app.commandLine.appendSwitch('disable-direct-composition');
    if (process.env.STARS_GPU_SOFT_COMPOSITE === '1') {
      app.commandLine.appendSwitch('disable-gpu-compositing');
    }
    const be = (process.env.STARS_GPU_BACKEND || '').toLowerCase();
    const angleMap = { warp: 'warp', d3d11: 'd3d11', vulkan: 'vulkan' };
    const glMap = { desktop: 'desktop', swiftshader: 'swiftshader', osmesa: 'osmesa' };
    if (angleMap[be]) app.commandLine.appendSwitch('use-angle', angleMap[be]);
    if (glMap[be]) app.commandLine.appendSwitch('use-gl', glMap[be]);
  }
  // 后台/被遮挡窗口不节流，避免壁纸与星宿镀层被挂起降载（各分支都保留）。
  app.commandLine.appendSwitch('disable-backgrounding-occluded-windows');
  app.commandLine.appendSwitch('disable-renderer-backgrounding');
}

let backend = null;          // 仅当由本壳拉起时记录句柄，退出时回收
let loadRetryCount = 0;     // 页面加载失败重试计数（后端未就绪导致连接被拒时自动重载）
let unhealthyStreak = 0;    // 后端连续不健康次数，达到阈值再重启，避免误杀半挂实例
let win = null;
let tray = null;
let panelHeld = false;       // 浮层/面板打开期间保持顶层，不因失焦被压回底层
let bottomTimer = null;      // blur 防抖压底定时器：瞬时失焦先延后，重新聚焦即取消
let raiseAt = 0;             // 最近一次强抬时间戳：唤起后短时间内豁免压底复检
let bottomMostSoon = () => {}; // createWindow 内赋值：show 后立即 + 延迟复检压底

// ---------- 单实例锁 ----------
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (win) { if (win.isMinimized()) win.restore(); raiseNow(); }
  });
}

// ---------- 后端进程 ----------
function resolvePython() {
  if (process.env.SEVEN_STARS_PYTHON && fs.existsSync(process.env.SEVEN_STARS_PYTHON)) {
    return process.env.SEVEN_STARS_PYTHON;
  }
  const candidates = [
    'python',
    'py',
    path.join(process.env.LOCALAPPDATA || '', 'Programs', 'Python', 'Python313', 'python.exe'),
    path.join(process.env.LOCALAPPDATA || '', 'Programs', 'Python', 'Python312', 'python.exe')
  ];
  for (const c of candidates) {
    if (c === 'python' || c === 'py') return c;
    if (fs.existsSync(c)) return c;
  }
  return 'python';
}

// 健康探测：不仅 TCP 连通，还要后端能正常返回 JSON 响应，避免半挂残留进程被误判就绪。
function backendHealthy() {
  return new Promise(resolve => {
    const req = http.get(BASE_URL + 'api/reminders/due', res => {
      let chunks = '';
      res.on('data', d => { chunks += d; });
      res.on('end', () => {
        try { JSON.parse(chunks); resolve(res.statusCode === 200); } catch (e) { resolve(false); }
      });
    });
    req.setTimeout(1200, () => { req.destroy(); resolve(false); });
    req.on('error', () => resolve(false));
  });
}

async function waitBackendReady(maxTries = 80) {
  for (let i = 0; i < maxTries; i++) {
    if (await backendHealthy()) return true;
    await new Promise(r => setTimeout(r, 250));
  }
  return false;
}

// 纯 TCP 探测指定端口是否在监听：用于区分“端口被半挂进程占用”和“端口已释放”。
function portListening(port = PORT) {
  return new Promise(resolve => {
    const s = net.connect(port, '127.0.0.1');
    s.setTimeout(500, () => { s.destroy(); resolve(false); });
    s.on('connect', () => { s.destroy(); resolve(true); });
    s.on('error', () => resolve(false));
  });
}

// 选一个空闲后端端口：优先默认/环境指定端口，被占用则顺延候选段；全部被占才回退默认值。
async function pickBackendPort(preferred) {
  const candidates = [preferred, ...PORT_FALLBACKS.filter(p => p !== preferred)];
  for (const p of candidates) {
    if (!(await portListening(p))) return p;
  }
  return preferred;
}

// 结束残留后端实例：上一壳遗留的孤儿、半挂进程、PID/环境错乱的旧实例。
// 打包态按映像名杀 SevenStarsBackend.exe（/T 连子进程）；开发态按命令行匹配跑 app.py 的 python。
// 壳自身是 Electron/启动器映像，不在匹配范围内，不会误杀。
function backendKillCommand() {
  return app.isPackaged
    ? "Get-CimInstance Win32_Process -Filter \"Name='SevenStarsBackend.exe'\" | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
    : "Get-CimInstance Win32_Process | Where-Object { ($_.Name -eq 'python.exe' -or $_.Name -eq 'py.exe') -and $_.CommandLine -like '*app.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }";
}
function killOldBackends() {
  return new Promise(resolve => {
    const ps = backendKillCommand();
    let done = false;
    const finish = () => { if (!done) { done = true; resolve(); } };
    try {
      const k = spawn('powershell', ['-NoProfile', '-Command', ps], { windowsHide: true, stdio: 'ignore' });
      k.on('error', finish);
      k.on('exit', () => setTimeout(finish, 300));
      setTimeout(finish, 3000); // 兜底：杀进程异常不阻塞启动
    } catch (e) { finish(); }
  });
}

// 等待旧后端彻底退出、5000 端口释放，避免新后端 bind 端口冲突或复用半挂残留。
async function waitPortReleased(maxTries = 16) {
  for (let i = 0; i < maxTries; i++) {
    if (!(await portListening())) return true;
    await new Promise(r => setTimeout(r, 200));
  }
  return true;
}

// 后端启动命令：打包态走内嵌后端 exe；开发态走本机 Python 跑源码
function backendLaunch() {
  if (app.isPackaged) {
    const exeDir = path.join(process.resourcesPath || path.join(ROOT, 'resources'), 'core');
    const exe = path.join(exeDir, 'SevenStarsBackend.exe');
    return { cmd: exe, args: [], cwd: exeDir };
  }
  return { cmd: resolvePython(), args: [APP_PY], cwd: BE_DIR };
}

// 便携根目录：打包态为主程序 exe 所在目录（整目录可拷贝迁移）；开发态为工程根
function portableRoot() {
  if (app.isPackaged) return path.dirname(process.execPath);
  return ROOT;
}

// 向后端发本地 HTTP 请求（fire-and-forget）；后端 ctypes 直写窗口穿透样式兜底。
// 启动瞬间后端可能尚未监听，失败后 300ms 重试一次，避免首击穿透状态丢失。
function backendPost(path, body, retries = 1) {
  return new Promise(resolve => {
    const attempt = (left) => {
      try {
        const url = new URL(BASE_URL + path);
        const data = body ? JSON.stringify(body) : null;
        const req = http.request({
          hostname: url.hostname, port: url.port, path: url.pathname,
          method: body ? 'POST' : 'GET',
          headers: data ? { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(data) } : {}
        }, res => { res.destroy(); resolve(true); });
        req.on('error', () => {
          if (left > 0) setTimeout(() => attempt(left - 1), 300); else resolve(false);
        });
        if (data) req.write(data);
        req.end();
      } catch (e) {
        if (left > 0) setTimeout(() => attempt(left - 1), 300); else resolve(false);
      }
    };
    attempt(retries);
  });
}

// GET 后端并解析 JSON（提醒到期轮询用）；失败 resolve(null)。
function backendGetJson(path) {
  return new Promise(resolve => {
    try {
      const url = new URL(BASE_URL + path);
      const req = http.request({ hostname: url.hostname, port: url.port, path: url.pathname, method: 'GET' }, res => {
        let chunks = '';
        res.on('data', d => { chunks += d; });
        res.on('end', () => { try { resolve(JSON.parse(chunks)); } catch (e) { resolve(null); } });
      });
      req.on('error', () => resolve(null));
      req.end();
    } catch (e) { resolve(null); }
  });
}

// Electron setIgnoreMouseEvents 未把 WS_EX_TRANSPARENT 落到句柄，由后端原生兜底。
function nativeSetIgnore(ignore) {
  backendPost(`shell/pointer?ignore=${ignore ? 1 : 0}`);
}

// 拉起后端进程（打包态走内嵌 exe，开发态走本机 Python）。
function spawnBackend() {
  const { cmd, args, cwd } = backendLaunch();
  backend = spawn(cmd, args, {
    cwd,
    windowsHide: true,          // 关键：不在前台弹出黑色控制台
    stdio: 'ignore',            // 不挂载控制台窗口
    detached: false,
    env: { ...process.env, PYTHONIOENCODING: 'utf-8', PYTHONUNBUFFERED: '1',
           SEVEN_STARS_ROOT: portableRoot(),
           SEVEN_STARS_PORT: String(PORT),
           SEVEN_STARS_SHELL_PID: String(process.pid) }
  });
  backend.on('error', err => shellDiag('[shell] backend spawn failed: ' + (err && err.message)));
  backend.on('exit', code => { shellDiag('[shell] backend exited: ' + code); });
}

async function startBackendIfNeeded() {
  // 已有健康后端（热实例）直接复用，避免冷重启拉长启动灰屏过渡期；
  // 仅在后端缺失 / 半挂 / 孤儿时才清场：结束残留、等端口释放后由本壳拉起全新实例。
  if (await backendHealthy()) { return; }
  await killOldBackends();
  await waitPortReleased();
  // 默认端口仍被外部进程占用时，顺延到空闲端口，避免后端 bind 不上、健康检查死循环
  PORT = await pickBackendPort(PORT);
  refreshBaseUrl();
  shellDiag(`backend port selected=${PORT}`);
  spawnBackend();
}

// 启动时确保桌面主程序快捷方式指向当前便携包；已存在也校正目标/工作目录/图标，
// 避免目录迁移后 lnk 残留旧失效路径。图标优先可写区当前品牌 ico，缺省回退 exe 内嵌图标。
function createDesktopShortcut() {
  if (!app.isPackaged) return;
  try {
    const exe = process.execPath;
    const root = path.dirname(exe);
    const lnk = path.join(app.getPath('desktop'), '七星启动器.lnk');
    const ico = path.join(portableRoot(), 'static', 'ico', 'icon.ico');
    const iconLoc = fs.existsSync(ico) ? `${ico},0` : `${exe},0`;
    const ps = [
      `$s=(New-Object -ComObject WScript.Shell).CreateShortcut('${lnk.replace(/'/g, "''")}')`,
      `$s.TargetPath='${exe.replace(/'/g, "''")}'`,
      `$s.WorkingDirectory='${root.replace(/'/g, "''")}'`,
      `$s.IconLocation='${iconLoc.replace(/'/g, "''")}'`,
      `$s.Description='七星启动器'`,
      `$s.Save()`
    ].join('; ');
    spawn('powershell', ['-NoProfile', '-Command', ps], { windowsHide: true, stdio: 'ignore' });
  } catch (e) { console.error('[shell] shortcut failed:', e); }
}

// ---------- 窗口（B 方案：透明穿透控件 overlay） ----------
function createWindow() {
  const disp = screen.getPrimaryDisplay();
  const wa = disp.workArea, bd = disp.bounds;
  // 任务栏分两种形态：
  //   常驻：Windows 把任务栏高度计入 workArea，wa.height 明显小于 bd.height，窗底无需额外留缝；
  //   自动隐藏：wa.height 与 bd.height 基本相等，隐藏任务栏沿屏幕最底边缘保留一条呼出热区。
  // 自动隐藏场景下把底部物理缝加大到热区可触达的宽度，避免铺满全屏的壳窗底边压住这条窄条、
  // 鼠标划到底也呼不出任务栏；常驻场景维持 3px 薄缝，不把应用卡片整行抬高。
  const autoHideTaskbar = wa ? wa.height >= bd.height - 1 : true;
  const SHELL_BOTTOM_SAFE = autoHideTaskbar ? 12 : 3;
  const baseHeight = Math.min(wa ? wa.height : bd.height, bd.height);
  const shellHeight = Math.max(baseHeight - SHELL_BOTTOM_SAFE, 400);
  win = new BrowserWindow({
    x: wa ? wa.x : bd.x,
    y: wa ? wa.y : bd.y,
    width: bd.width,
    height: shellHeight,
    frame: false,
    transparent: process.env.STARS_OPAQUE !== '1',
    backgroundColor: process.env.STARS_OPAQUE === '1' ? '#0a0e15' : '#00000000',
    hasShadow: false,
    resizable: false,
    movable: false,
    minimizable: false,
    maximizable: false,
    fullscreenable: false,
    alwaysOnTop: false,
    title: '七星启动器',
    // 工具窗：映射 WS_EX_TOOLWINDOW，不进任务栏/Alt-Tab，按低层工具窗参与 Z 序排序；
    // 不走 skipTaskbar 的重定父窗，不破坏 OLE 拖放添加壁纸/应用/音乐链路。
    type: 'toolbar',
    // 注意：暂不设 skipTaskbar:true。Windows 下 Electron 用重定父窗实现 skip-taskbar，
    // 会拆掉 OLE 拖放目标，破坏从资源管理器拖文件添加壁纸/应用/音乐的链路。
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      backgroundThrottling: false
    }
  });

  // 默认全穿透：空白区域点击/滚轮落到下层桌面与应用；forward:true 保留 mousemove
  // 流入渲染进程，由前端命中测试在进入控件时回调关闭穿透。
  win.setIgnoreMouseEvents(true, { forward: true });
  nativeSetIgnore(true);
  applyWindowIcon();
  // 外部窗口标题栏模式（环境变量 STARS_CHROME）：
  //   native   默认：系统原生标题栏，保底稳定；
  //   frameonly：无边框空窗，不注入任何脚本/样式，用于对照区分“无边框合成”与“注入脚本”哪个导致卡死；
  //   custom  ：无边框 + 轻量自绘标题栏（不改页面布局、不挂整文档监听、图标内嵌）。
  const chromeMode = process.env.STARS_CHROME || 'custom';
  win.webContents.setWindowOpenHandler(({ url }) => {
    const iconPath = brandImagePath();
    const frameless = chromeMode !== 'native';
    return {
      action: 'allow',
      overrideBrowserWindowOptions: {
        icon: iconPath || undefined,
        frame: !frameless,
        transparent: false,
        autoHideMenuBar: true,
        menuBarVisibility: false,
        webPreferences: {
          preload: path.join(__dirname, 'preload.js'),
          contextIsolation: true,
          nodeIntegration: false,
          backgroundThrottling: false
        }
      }
    };
  });
  win.webContents.on('did-create-window', (childWin) => {
    try {
      const p = brandImagePath();
      if (p) childWin.setIcon(nativeImage.createFromPath(p));
      childWin.setMenuBarVisibility(false);
      // 子网页窗口保持普通层级，不继承父壳置顶；就绪后前置，避免被已压底的壳盖住
      try { childWin.setAlwaysOnTop(false); } catch (_) {}
      childWin.once('ready-to-show', () => { try { childWin.focus(); } catch (_) {} });
      // 子窗口渲染报错 / 加载失败落盘，便于定位视频播放与按钮失效问题
      const cwc = childWin.webContents;
      cwc.on('did-fail-load', (_e, code, desc, url) => shellDiag(`child did-fail-load ${code} ${desc} ${url}`));
      cwc.on('console-message', (_e, level, msg) => shellDiag(`child[${level}] ${String(msg).slice(0, 240)}`));
      cwc.on('unresponsive', () => shellDiag('child unresponsive'));
      cwc.on('did-start-navigation', (_e, url) => shellDiag(`child nav ${url}`));
      shellDiag(`child created mode=${chromeMode} frame=${childWin.getFramePreference ? childWin.getFramePreference() : '?'} url=${cwc.getURL()}`);
      if (chromeMode === 'custom') injectExternalTitleBar(childWin);
    } catch (e) { shellDiag('child setup error: ' + (e && e.message)); }
  });
  backendPost('shell/register', { pid: process.pid });
  const _logFile0 = path.join(portableRoot(), 'debug.log');
  try { fs.appendFileSync(_logFile0, `[${new Date().toISOString()}] [shell] initial setIgnoreMouseEvents(true,{forward:true})\n`); } catch (e) {}

  win.loadURL(BASE_URL);
  // 渲染失败 / 前端控制台错误落盘，便于排查透明窗口空白与报错
  const logFile = path.join(portableRoot(), 'debug.log');
  const dumpLog = (line) => { try { fs.appendFileSync(logFile, `[${new Date().toISOString()}] ${line}\n`); } catch (e) {} };
  let pageLoaded = false;     // 主页是否真正加载完成（连接被拒的错误页不算）
  const isMainFrame = (v) => v !== false;
  win.webContents.on('did-start-navigation', (_e, _url, _inPlace, mainFrame) => {
    if (isMainFrame(mainFrame)) pageLoaded = false;
  });
  win.webContents.on('did-fail-load', (e, code, desc, _url, mainFrame) => {
    if (!isMainFrame(mainFrame)) return;
    pageLoaded = false;
    dumpLog(`did-fail-load ${code} ${desc}`);
    // 后端未就绪 / 连接被拒（-102）、网络丢失（-109）：延迟重载重试，避免停在灰屏
    if ((code === -102 || code === -109) && loadRetryCount < 12) {
      loadRetryCount++;
      setTimeout(() => { try { if (win && !win.isDestroyed()) win.loadURL(BASE_URL); } catch (_) {} }, 900);
    }
  });
  win.webContents.on('console-message', (e, level, msg) => dumpLog(`renderer[${level}] ${msg}`));
  if (process.env.SHELL_DEBUG === '1') win.webContents.openDevTools({ mode: 'detach' });

  const b = win.getBounds();
  dumpLog(`[shell] window created x=${b.x} y=${b.y} w=${b.width} h=${b.height} bd=${bd.width}x${bd.height} wa=${wa ? wa.width + 'x' + wa.height : 'na'} transparent=${win.isTransparent && win.isTransparent()}`);
  const bottomMost = () => { if (Date.now() - raiseAt < 1500) return; backendPost('shell/bottom'); };
  // show 后 Z 序稳定需要一帧：立即压底一次，300ms 后复检一次，避免被 show/focus 抬到普通层最前
  bottomMostSoon = () => { bottomMost(); setTimeout(bottomMost, 300); };
  // 窗口先隐藏，等后端健康、页面加载成功且渲染进程确实画出首帧后再显示：
  // 透明窗口在未完成首帧合成时被 showInactive 抬出，DWM 偶发残留整块灰屏/白屏（启动偶现灰屏根因）。
  // 兜底只在「页面已加载成功」的前提下强制显示；未加载成功则继续重载恢复，绝不把错误页/空页显示出来。
  const waitFirstPaint = () => new Promise(resolve => {
    let done = false;
    const fin = () => { if (!done) { done = true; resolve(); } };
    try {
      win.webContents.executeJavaScript(
        'new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(1))))', true
      ).then(fin).catch(fin);
    } catch (e) { fin(); }
    setTimeout(fin, 800);
  });
  let shownOnce = false;
  const showWindow = async (force) => {
    if (shownOnce || !win || win.isDestroyed() || !pageLoaded) return;
    if (!force && !(await backendHealthy())) { setTimeout(() => showWindow(false), 400); return; }
    if (shownOnce || !win || win.isDestroyed() || !pageLoaded) return;
    if (!force) await waitFirstPaint();
    if (shownOnce || !win || win.isDestroyed() || !pageLoaded) return;
    shownOnce = true;
    dumpLog('[shell] show -> showInactive force=' + !!force + ' loaded=' + pageLoaded);
    try { win.setBackgroundColor('#00000000'); } catch (e) {}
    win.showInactive();
    nativeSetIgnore(true);
    bottomMostSoon();
    // 透明窗首帧被 DWM 合成成灰底时：轻推不透明度 + 前端重绘一帧，强制重新合成，消除残留灰屏
    setTimeout(() => {
      try {
        if (!win || win.isDestroyed()) return;
        win.setOpacity(0.99); win.setOpacity(1);
        win.webContents.executeJavaScript('requestAnimationFrame(()=>{document.documentElement.style.opacity="0.999";requestAnimationFrame(()=>{document.documentElement.style.opacity="";});})').catch(()=>{});
      } catch (e) {}
    }, 60);
  };
  win.webContents.on('did-finish-load', () => {
    let ok = false;
    try { ok = String(win.webContents.getURL() || '').startsWith(BASE_URL); } catch (e) {}
    if (ok) { pageLoaded = true; showWindow(false); }
  });
  // 兜底看门狗：已加载但 8s 还没显示 → 强制显示；未加载（被拒/白页/崩溃）→ 重载恢复，始终不暴露灰屏
  const showWatchdog = setInterval(() => {
    if (shownOnce || !win || win.isDestroyed()) { clearInterval(showWatchdog); return; }
    if (pageLoaded) { showWindow(true); return; }
    if (loadRetryCount < 12) {
      loadRetryCount++;
      dumpLog('[shell] watchdog reload #' + loadRetryCount + ' (pageLoaded=false)');
      try { win.loadURL(BASE_URL); } catch (e) {}
    }
  }, 4000);
  setTimeout(() => { clearInterval(showWatchdog); }, 60000);
  win.on('hide', () => {
    // 窗口隐藏后允许 Chromium 后台节流，停住动画/定时器解码以省内存与 CPU；显示时再恢复
    try { win.webContents.setBackgroundThrottling(true); } catch (e) {}
    try { win.webContents.send('shell:hidden'); } catch (e) {}
  });
  win.on('show', () => {
    try { win.webContents.setBackgroundThrottling(false); } catch (e) {}
    try { win.webContents.send('shell:shown'); } catch (e) {} bottomMostSoon();
  });
  // 失焦后恢复置底 + 不激活位：仅在用户主动点壳控件的短暂窗口内允许获键盘焦点。
  // 面板驻留(panelHeld)时也允许失焦让位：用户切到外部软件后，壳压回底层，左栏/顶栏/条目
  // 按钮不再浮在别的窗口之上；重新聚焦回壳由 focus 回调重新置顶。blur 防抖 180ms 保留：
  // 面板内一闪失焦先延后，期间重新聚焦即取消，避免抬起/切换的失焦把窗口压回、置回不可激活位丢键盘。
  const scheduleBottom = () => {
    if (bottomTimer) clearTimeout(bottomTimer);
    bottomTimer = setTimeout(() => { bottomTimer = null; backendPost('shell/bottom'); }, 180);
  };
  win.on('blur', scheduleBottom);
  // 获焦后回置顶（面板驻留）或 50ms 回压底层（普通态）：点控件短暂获键盘焦点的窗口期内，
  // 不让壳停在普通层前部盖住下层 WE/Dock。面板驻留期间重新聚焦回壳即重新 TOPMOST；普通态压底用
  // NOACTIVATE flags，不踢键盘焦点。唤起后 1.5s 内仍由 bottomMost 内的 raiseAt 门控豁免。
  win.on('focus', () => {
    if (bottomTimer) { clearTimeout(bottomTimer); bottomTimer = null; }
    if (panelHeld) { raiseAt = Date.now(); backendPost('shell/top'); return; }
    setTimeout(() => { if (!panelHeld) bottomMost(); }, 50);
  });
  win.on('close', () => { shellDiag('window close event'); });
  win.on('closed', () => { shellDiag('window closed event'); win = null; });
}

// 周期复检压底：混合/透视下点击透明壁纸后，Windows 偶发把壳自动带到普通层前部，
// 浮到下层 WE/任务栏 Dock 之上；非面板态低频复检一次压回底层（对齐 DeskX 周期 pin）。
// 豁免：窗口已销毁/隐藏、面板打开期间、唤起后 1.5s 内。
setInterval(() => {
  if (!win || win.isDestroyed() || !win.isVisible()) return;
  if (panelHeld) return;
  if (Date.now() - raiseAt < 1500) return;
  backendPost('shell/bottom');
}, 2500);

// 后端健康巡检：后端退出 / 不可用时自动重新拉起，避免壳停在灰屏。
// 连续 2 次不健康（约 6s）即重启，过滤瞬时抖动；重启后等待健康探测自然恢复。
setInterval(async () => {
  if (!win || win.isDestroyed()) return;
  if (await backendHealthy()) { unhealthyStreak = 0; return; }
  unhealthyStreak++;
  if (unhealthyStreak < 2) return;
  unhealthyStreak = 0;
  shellDiag('backend unhealthy streak -> kill old + restart');
  await killOldBackends();
  await waitPortReleased();
  spawnBackend();
}, 3000);

// 剪贴板监听：复制内容变化即落库到后端历史（去重、上限由后端裁剪）。
let lastClipText = '';
setInterval(() => {
  try {
    const t = (clipboard.readText() || '').trim();
    if (!t || t === lastClipText) return;
    lastClipText = t;
    backendPost('api/clipboard', { text: t });
  } catch (e) {}
}, 1500);

// 提醒到期轮询：主进程弹原生系统通知，点击唤起壳窗；后端标记 notified 防重复。
setInterval(async () => {
  try {
    const r = await backendGetJson('api/reminders/due');
    if (!r || !r.ok || !(r.due || []).length) return;
    for (const it of r.due) {
      try {
        const n = new Notification({ title: '⏰ ' + (it.title || '提醒'), body: it.note || '' });
        n.on('click', () => { if (win) raiseNow(); });
        n.show();
      } catch (e) {}
      backendPost('api/reminders/' + it.id, { notified: true });
    }
  } catch (e) {}
}, 30000);

// ---------- 托盘 / 窗口图标 ----------
// 可写区运行时更换的图标优先；缺省回退打包内置 icon.png。
function brandImagePath() {
  const writable = path.join(portableRoot(), 'static', 'ico', 'icon.png');
  if (fs.existsSync(writable)) return writable;
  const builtin = path.join(__dirname, 'icon.png');
  if (fs.existsSync(builtin)) return builtin;
  return '';
}

function trayIcon() {
  const p = brandImagePath();
  if (p) return nativeImage.createFromPath(p).resize({ width: 16, height: 16 });
  return nativeImage.createEmpty();
}

// 同步窗口任务栏图标与托盘图标到当前品牌图标（含已弹出的外部网页子窗口）。
function applyWindowIcon() {
  const p = brandImagePath();
  BrowserWindow.getAllWindows().forEach(w => {
    if (!w || w.isDestroyed()) return;
    if (p) { try { w.setIcon(nativeImage.createFromPath(p)); } catch (e) {} }
  });
  if (tray) { try { tray.setImage(trayIcon()); } catch (e) {} }
}

// 全局导航热键：OS 级注册，壳未聚焦也能收到；回调只向 renderer 转发按键，不抢前台、不前移 Z 序。
// 门控与场景分派全部复用 renderer 现有 keydown 处理，主进程不重写导航动作。
function registerGlobalNav() {
  if (!win) return;
  const navMap = [
    ['A', 'a'], ['D', 'd'], ['W', 'w'], ['S', 's'], ['Return', 'enter'], ['H', 'toggle-icons'], ['Q', 'clear-selection'], ['B', 'back-main']
  ];
  for (const [accelKey, action] of navMap) {
    const accel = NAV_PREFIX + accelKey;
    const ok = globalShortcut.register(accel, () => {
      if (!win) return;
      shellDiag('global-nav ' + accel + ' -> ' + action);
      try { win.webContents.send('shell:global-nav', { key: action }); } catch (e) {}
    });
    shellDiag('global-nav register ' + accel + ' ok=' + ok);
  }
}

function raiseNow() {
  if (!win) return;
  raiseAt = Date.now();
  win.show();
  backendPost('shell/top');
}

function toggleWindow() {
  if (!win) return;
  if (win.isVisible()) { win.hide(); }
  else { raiseNow(); }
}

function buildTray() {
  tray = new Tray(trayIcon());
  tray.setToolTip('七星启动器');
  const menu = Menu.buildFromTemplate([
    { label: '显示 / 隐藏', click: toggleWindow },
    { label: '⚙️ 设置面板', click: () => { if (win) { raiseNow(); try { win.webContents.send('shell:open-settings'); } catch (e) {} } } },
    { label: '📂 打开数据目录', click: () => { shell.openPath(portableRoot()); } },
    { type: 'separator' },
    { label: '退出七星启动器', click: () => { reapBackend(); app.exit(0); } }
  ]);
  tray.setContextMenu(menu);
  tray.on('click', toggleWindow);
}

// ---------- IPC：前端请求显隐 ----------
ipcMain.on('shell:hide', () => { if (win) win.hide(); });
ipcMain.on('shell:show', () => { if (win) raiseNow(); });
ipcMain.on('shell:toggle', toggleWindow);
ipcMain.on('shell:quit', (e) => { shellDiag('shell:quit IPC -> reap + app.exit'); reapBackend(); app.exit(0); });
ipcMain.on('shell:set-icon', () => { applyWindowIcon(); });

// ---------- IPC：外部网页子窗口自绘标题栏控制 ----------
ipcMain.on('shell:win-min', (e) => {
  const w = BrowserWindow.fromWebContents(e.sender);
  shellDiag(`win-min w=${!!w} destroyed=${w ? w.isDestroyed() : 'na'}`);
  if (w && !w.isDestroyed()) w.minimize();
});
ipcMain.on('shell:win-max', (e) => {
  const w = BrowserWindow.fromWebContents(e.sender);
  if (!w || w.isDestroyed()) { shellDiag('win-max no-window'); return; }
  if (w.isMaximized()) w.unmaximize(); else w.maximize();
});
ipcMain.on('shell:win-close', (e) => {
  const w = BrowserWindow.fromWebContents(e.sender);
  shellDiag(`win-close w=${!!w} destroyed=${w ? w.isDestroyed() : 'na'}`);
  if (w && !w.isDestroyed()) w.close();
});

// 外部网页子窗口：无边框后注入一条轻量自绘标题栏（图标/标题/窗口按钮 + 拖拽）。
// 轻量约束：不改 body 布局、不隐藏滚动条、不挂整文档 MutationObserver；图标内嵌 base64，避免 HTTPS 页面混合内容拦截。
const CHILD_TITLEBAR_H = 52;
function injectExternalTitleBar(childWin) {
  if (!childWin || childWin.isDestroyed()) return;
  const wc = childWin.webContents;
  let iconData = '';
  try {
    const p = brandImagePath();
    if (p && fs.existsSync(p)) {
      const b = fs.readFileSync(p);
      iconData = 'data:image/png;base64,' + b.toString('base64');
    }
  } catch (e) { iconData = ''; }
  const js = `(() => {
    if (window.__stTitleBarInjected) return;
    if (!document.body) return; // body 未就绪：不锁标记，等 dom-ready/导航后重挂
    try {
      if (window.shellAPI && window.shellAPI.diag) window.shellAPI.diag('tb api=' + (typeof window.shellAPI) + ' winMin=' + (typeof (window.shellAPI && window.shellAPI.winMin)));
      const BAR_H = ${CHILD_TITLEBAR_H};
      const BRAND = ${JSON.stringify(iconData)};
      const style = document.createElement('style');
      style.textContent =
        '#__st-tb{position:fixed;top:0;left:0;right:0;height:'+BAR_H+'px;z-index:2147483646;display:flex;align-items:center;gap:12px;padding:0 12px 0 16px;background:rgba(16,20,28,.96);color:#f2f5f9;-webkit-app-region:drag;user-select:none;box-shadow:0 1px 0 rgba(255,255,255,.08);}' +
        '#__st-tb .tb-icon{width:32px;height:32px;border-radius:50%;object-fit:cover;flex:0 0 auto;background:#222;}' +
        '#__st-tb .tb-title{flex:1 1 auto;font-size:14px;font-weight:600;letter-spacing:.02em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}' +
        '#__st-tb .tb-btns{display:flex;align-items:center;gap:6px;-webkit-app-region:no-drag;}' +
        '#__st-tb .tb-btn{width:40px;height:40px;border:none;border-radius:10px;background:transparent;color:#f2f5f9;font-size:18px;display:grid;place-items:center;cursor:pointer;}' +
        '#__st-tb .tb-btn:hover{background:rgba(255,255,255,.12);}' +
        '#__st-tb .tb-btn.close:hover{background:rgba(239,68,68,.85);}' +
        '::-webkit-scrollbar{width:0 !important;height:0 !important;display:none !important;}' +
        '::-webkit-scrollbar-thumb{background:transparent !important;}' +
        '::-webkit-scrollbar-track{background:transparent !important;}';
      document.head.appendChild(style);
      const bar = document.createElement('div');
      bar.id = '__st-tb';
      bar.innerHTML =
        '<img class="tb-icon" alt="">' +
        '<span class="tb-title"></span>' +
        '<span class="tb-btns">' +
        '<button class="tb-btn" data-act="min" title="最小化">─</button>' +
        '<button class="tb-btn" data-act="max" title="最大化/还原">□</button>' +
        '<button class="tb-btn close" data-act="close" title="关闭">✕</button>' +
        '</span>';
      document.body.appendChild(bar);
      const icon = bar.querySelector('.tb-icon');
      const title = bar.querySelector('.tb-title');
      title.textContent = document.title || '';
      if (BRAND) icon.src = BRAND;
      bar.querySelector('.tb-btns').addEventListener('click', (e) => {
        const btn = e.target.closest('.tb-btn');
        if (!btn) return;
        const act = btn.dataset.act;
        const api = window.shellAPI || {};
        try { if (api.diag) api.diag('tb click ' + act + ' winMin=' + (typeof api.winMin)); } catch (err) {}
        if (act === 'min') { api.winMin && api.winMin(); }
        else if (act === 'max') { api.winMax && api.winMax(); }
        else if (act === 'close') { api.winClose && api.winClose(); }
      });
      window.__stTitleBarInjected = true; // 挂载成功后才置位
    } catch (e) { try { if (window.shellAPI && window.shellAPI.diag) window.shellAPI.diag('tb inject err ' + e); } catch (_) {} }
  })();`;
  const mount = () => { if (!childWin.isDestroyed()) wc.executeJavaScript(js).catch(() => {}); };
  wc.on('dom-ready', mount);
  wc.on('did-navigate', mount);
  mount();
}

// ---------- IPC：诊断落盘 ----------
function shellDiag(line) {
  try {
    const f = path.join(portableRoot(), 'debug.log');
    fs.appendFileSync(f, `[${new Date().toISOString()}] [diag] ${line}\n`);
  } catch (e) {}
}
ipcMain.on('shell:boot', (_e, info) => shellDiag(`preload boot ${JSON.stringify(info || {})}`));
ipcMain.on('shell:diag', (_e, msg) => shellDiag(typeof msg === 'string' ? msg : JSON.stringify(msg)));

// ---------- IPC：穿透命中测试（B 方案 overlay） ----------
// 渲染进程请求切换鼠标穿透；按 sender 反查本窗，只放行 documented 的 forward 标志。
ipcMain.handle('shell:set-ignore-mouse', (event, ignore, opts) => {
  const w = BrowserWindow.fromWebContents(event.sender);
  if (!w || w.isDestroyed()) { shellDiag(`set-ignore-mouse no-window ignore=${ignore}`); return false; }
  const safeOpts = opts && typeof opts === 'object' && opts.forward ? { forward: true } : undefined;
  w.setIgnoreMouseEvents(!!ignore, safeOpts);
  nativeSetIgnore(!!ignore);
  shellDiag(`setIgnoreMouseEvents ignore=${!!ignore} forward=${!!(safeOpts && safeOpts.forward)} native=on`);
  return true;
});

// 返回 OS 光标在渲染进程客户端坐标（elementFromPoint 坐标系），供挂载时做首测命中。
ipcMain.handle('shell:get-cursor-pos', (event) => {
  const w = BrowserWindow.fromWebContents(event.sender);
  if (!w || w.isDestroyed()) return null;
  try {
    const cur = screen.getCursorScreenPoint();
    const b = w.getContentBounds();
    return { x: cur.x - b.x, y: cur.y - b.y };
  } catch { return null; }
});

// 壳内交互：不再主动 win.focus() 抢前台。点击不抬层级，壳保持压在底层，避免盖住下层 Dock；
// 打开面板/唤起仍由 hold-top / raiseNow 走 TOPMOST。
ipcMain.handle('shell:focus', () => {
  if (!win) return false;
  shellDiag('shell:focus passive (no focus, no raise)');
  return true;
});

// 浮层保持顶层：打开面板/网页/AI 时置位并临时置顶，关闭后释放并回到底层。
ipcMain.handle('shell:hold-top', () => { panelHeld = true; backendPost('shell/top'); return true; });
ipcMain.handle('shell:release-top', () => { panelHeld = false; backendPost('shell/bottom', { restoreFg: 1 }); return true; });

// 清理内嵌网页 HTTP / 代码缓存：不删 Cookie 与站点存储，保留登录态
ipcMain.handle('shell:clear-cache', async () => {
  if (!win || win.isDestroyed()) return false;
  try {
    const ses = win.webContents.session;
    await ses.clearCache();
    try { await ses.clearCodeCache(); } catch (e) {}
    return true;
  } catch (e) { return false; }
});

// ---------- 生命周期 ----------
app.whenReady().then(async () => {
  // 去掉 Electron 默认应用菜单（File/Edit/View/Window），壳为无边框界面，弹出的外部网页窗口也不显示菜单栏。
  try { Menu.setApplicationMenu(null); } catch (e) {}
  await startBackendIfNeeded();
  if (!(await waitBackendReady())) {
    // 首次等待超时：清场重拉一次后端，避免开窗即 -102 失败页 / 灰屏
    shellDiag('backend first wait timeout -> force restart once');
    await killOldBackends();
    await waitPortReleased();
    spawnBackend();
    await waitBackendReady();
  }
  createDesktopShortcut();
  createWindow();
  buildTray();
  registerGlobalNav();
  const reg = globalShortcut.register(HOTKEY, toggleWindow);
  if (reg) { console.log('[shell] hotkey registered:', HOTKEY); }
  else { console.warn('[shell] hotkey register FAILED:', HOTKEY); }

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

// 崩溃 / 卡死 / 未捕获异常落盘，便于定位启动后退出原因
app.on('render-process-gone', (_e, _w, details) => shellDiag(`render-process-gone reason=${details && details.reason} exitCode=${details && details.exitCode}`));
app.on('gpu-process-crashed', (_e, killed) => shellDiag(`gpu-process-crashed killed=${killed}`));
app.on('child-process-gone', (_e, details) => shellDiag(`child-process-gone ${JSON.stringify(details || {})}`));
process.on('uncaughtException', err => shellDiag('uncaughtException ' + (err && err.stack || err)));
process.on('unhandledRejection', reason => shellDiag('unhandledRejection ' + (reason && (reason.stack || reason.message) || reason)));

app.on('will-quit', () => { shellDiag('will-quit event'); globalShortcut.unregisterAll(); });

app.on('window-all-closed', () => {
  shellDiag('window-all-closed -> app.quit');
  if (process.platform !== 'darwin') app.quit();
});

// 回收后端：先按子进程句柄关闭本壳拉起的后端；句柄可能已失效或后端是启动时复用的健康实例，
// 再按映像名兜底终结残留/半挂后端本体，避免下次启动被复用而触发误杀重启。
function reapBackend() {
  shellDiag('reap backend');
  if (backend) {
    try { backend.kill(); } catch (e) { /* ignore */ }
    backend = null;
  }
  try {
    spawn('powershell', ['-NoProfile', '-Command', backendKillCommand()], { windowsHide: true, stdio: 'ignore' });
  } catch (e) { /* ignore */ }
}

app.on('before-quit', () => {
  shellDiag('before-quit event -> reap backend');
  reapBackend();
});
