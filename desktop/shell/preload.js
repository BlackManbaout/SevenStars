const { contextBridge, ipcRenderer } = require('electron');

// preload 启动即上报版本，便于主进程日志判断加载的是否为新壳桥
ipcRenderer.send('shell:boot', { ver: 'b1', hasIgnore: true });

contextBridge.exposeInMainWorld('shellAPI', {
  isShell: true,
  bridgeVer: 'b1',
  hotkey: 'Ctrl+Alt+S',
  hide: () => ipcRenderer.send('shell:hide'),
  show: () => ipcRenderer.send('shell:show'),
  toggle: () => ipcRenderer.send('shell:toggle'),
  quit: () => ipcRenderer.send('shell:quit'),
  onHidden: (cb) => ipcRenderer.on('shell:hidden', () => cb && cb()),
  onShown: (cb) => ipcRenderer.on('shell:shown', () => cb && cb()),
  diag: (msg) => ipcRenderer.send('shell:diag', msg),
  // 穿透命中测试：ignore=true 时空白区域点击穿透到下层；forward 保留 mousemove 流入
  setIgnoreMouse: (ignore, opts) => ipcRenderer.invoke('shell:set-ignore-mouse', ignore, opts),
  // 当前光标在客户端坐标（用于挂载时首测命中）
  getCursorPos: () => ipcRenderer.invoke('shell:get-cursor-pos'),
  // 请求聚焦本窗（输入框/可编辑控件用）
  focusWindow: () => ipcRenderer.invoke('shell:focus'),
  // 浮层保持顶层 / 释放回到底层
  holdTop: () => ipcRenderer.invoke('shell:hold-top'),
  releaseTop: () => ipcRenderer.invoke('shell:release-top'),
  // 清理内嵌网页 HTTP/代码缓存（保留 Cookie 与登录态）
  clearCache: () => ipcRenderer.invoke('shell:clear-cache'),
  // 更换品牌图标后同步窗口 / 托盘图标
  setIcon: () => ipcRenderer.send('shell:set-icon'),
  // 外部网页子窗口自绘标题栏：最小化 / 最大化还原 / 关闭
  winMin: () => ipcRenderer.send('shell:win-min'),
  winMax: () => ipcRenderer.send('shell:win-max'),
  winClose: () => ipcRenderer.send('shell:win-close'),
  // 全局导航组合键：主进程转发按键，renderer 复用现有 keydown 分派
  onGlobalNav: (cb) => ipcRenderer.on('shell:global-nav', (_e, data) => cb && cb(data && data.key)),
  // 托盘菜单请求打开设置面板
  onOpenSettings: (cb) => ipcRenderer.on('shell:open-settings', () => cb && cb())
});
