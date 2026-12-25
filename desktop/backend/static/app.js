// ==================== 全局变量 ====================
let DATA=null, selection={row:'apps',index:0}, wallIndex=0, wallTimer=null, _selCardEl=null;
let activeAppId=null, tempCoverUrl='', cropper=null, currentUploadCallback=null, searchTimeout=null, renameCtx=null;
// 弹窗层级栈：openModal 时自增置顶，保证后打开的二级弹窗（改名/命名/提示）始终叠在父弹窗之上
let _modalZTop=4000;
let iconCropper=null, iconCropCallback=null, iconCropSource='';
let animCropper=null, animCurItem=null;
let DUP_URLS=new Set();
let activeNoteId=null, noteDirty=false, translating=false;
let noteDraft=null; // 挂起时暂存的未保存草稿 {id,name,content,anchors}
let currentAnchorId=null;
let currentAnchorObj=null;
let anchorNotes={};
let anchorDraft='';
let currentCategory='all', aiCurrent=null;
let noteSearchQuery = '';

// Webview 多标签
let wvList = [];
let activeWvId = null;
let lastOpenWvAt = 0;
// 挂起网页超时回收：面板隐藏后 iframe 仍驻留解码；超时后置 about:blank 释放缓冲，wvList 保留 url，重新打开自动重载
let wvSuspendedAt = 0;
let wvUnloaded = false;
const WV_UNLOAD_AFTER = 10 * 60 * 1000;
// 面板/拖拽底部避让系统任务栏的安全边距(px)：避免壳窗与面板覆盖屏幕最底边的任务栏呼出热区
const WV_BOTTOM_SAFE = 56;

// 每个标签挂独立 iframe：切换只显隐、不重载，保留表单/滚动/播放状态，互不挤占
function wvStage(){ return $('#wvFrameStage'); }
function ensureWvFrame(wv){
  if(!wv) return null;
  if(wv.frame && wv.frame.isConnected) return wv.frame;
  const fr = document.createElement('iframe');
  fr.className = 'wv-frame';
  fr.dataset.wvId = wv.id;
  fr.setAttribute('allow', 'autoplay; clipboard-read; clipboard-write; microphone; camera; fullscreen');
  fr.setAttribute('allowfullscreen', '');
  fr.setAttribute('referrerpolicy', 'no-referrer');
  fr.src = embedUrl(wv.url);
  wv.frame = fr;
  const stage = wvStage();
  if(stage) stage.appendChild(fr);
  return fr;
}
function showWvFrame(id){
  const stage = wvStage(); if(!stage) return;
  stage.querySelectorAll('iframe.wv-frame').forEach(fr=>{
    fr.classList.toggle('active', fr.dataset.wvId === id);
  });
}
function detachWvFrame(wv){
  if(wv && wv.frame){ try{ wv.frame.remove(); }catch(_){} wv.frame = null; }
}
// 回收/重载后 frame 停在 about:blank 时，按 url 重新装载
function reloadIfBlank(fr, url){
  if(fr && fr.src && !/about:blank/i.test(fr.src)) return;
  if(fr) fr.src = embedUrl(url);
}

let SOFTWARE = [];
let SOFT_CATS = [];
let SOFT_HIDDEN = [];
let softwareCat = 'all';
let mineTab = 'all';
let webCat = 'all';
let wallTab = 'all';
let openApps = [];
let activeAppDockId = null;
let activeHubId = null;
// 右键挂起的七星自开面板（modal / 网页 / AI / 备忘录）：隐藏并在右栏留恢复条目，单击恢复、✕ 彻底关闭
let suspendedPanels = [];
let pendingHub = null;
let healthTimer = null;

const $=s=>document.querySelector(s), $$=s=>Array.from(document.querySelectorAll(s));
const on = (sel, event, fn) => { const el = typeof sel === 'string' ? $(sel) : sel; if (el) el.addEventListener(event, fn); };

// 当前焦点是否落在可文本输入控件（文本框 / 多行框 / 富文本编辑区）。
// 复选框、单选、滑块、日期、文件、只读、按钮、下拉等不计入——它们的按键不承载输入内容，Esc/方向键可照常走全局动作。
function focusedTextEntry(){
  const ae = document.activeElement;
  if(!ae || !ae.tagName) return false;
  if(ae.isContentEditable) return true;
  const tag = ae.tagName;
  if(tag === 'TEXTAREA') return !ae.readOnly;
  if(tag === 'INPUT'){
    if(ae.readOnly || ae.disabled) return false;
    const t=(ae.type||'text').toLowerCase();
    return ['text','search','url','password','number','email','tel',''].includes(t);
  }
  return false;
}

// 当前焦点是否停在按钮 / 链接等可点击控件上（鼠标点击或 Tab 聚焦都会）。
// 这类控件自带 Enter / 空格的原生激活行为：全局快捷键必须避让，否则同一次按键会既触发控件又触发快捷键。
function focusedClickControl(){
  const ae = document.activeElement;
  if(!ae || !ae.closest) return null;
  return ae.closest('button, a[href], summary, [role="button"]');
}

// 唤起外部窗口前，先把壳从 TOPMOST 解除、压回锚底层，避免置顶壳盖住资源管理器
async function _releaseTopForExternal(){
  try{ if(window.shellAPI&&window.shellAPI.releaseTop) window.shellAPI.releaseTop(); }catch(e){}
  try{ await api('/shell/bottom?restoreFg=0'); }catch(e){}
}
// 按具体文件 / 目录路径打开所在文件夹（后端实时解析路径，跟随当前机器）
async function openFolderByPath(p){
  if(!p){ showMessage('提示','该条目没有本地路径'); return; }
  await _releaseTopForExternal();
  const r = await api('/api/open-folder',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({path:p})});
  if(!r.ok) showMessage('打开失败', r.message || '路径不存在');
}
async function openFolderByKey(key){
  await _releaseTopForExternal();
  const r = await api('/api/open-folder',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({dir:key})});
  if(!r.ok) showMessage('打开失败', r.message || '未知错误');
}
async function openFolderByFile(url){
  if(!url){ showMessage('提示','该条目没有本地文件'); return; }
  await _releaseTopForExternal();
  const r = await api('/api/open-folder',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({file:url})});
  if(!r.ok) showMessage('打开失败', r.message || '路径不存在');
}
async function openWeWorkshop(){
  const r = await api('/api/open/we-workshop',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
  if(!r||!r.ok) showMessage('打开失败',(r&&r.message)||'未找到 WE 工坊目录');
}
async function openWebApp(){
  await _releaseTopForExternal();
  const origin = (location.origin || 'http://127.0.0.1:5000').replace(/\/+$/, '');
  const r = await api('/api/open-webapp',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url:origin+'/'})});
  if(!r || !r.ok) showMessage('打开失败',(r&&r.message)||'未知错误');
}
// 快捷轮盘「工作站」：本机 9191 端口的个人工作站（整合包里登记的「个人工作站 Personal Workstation」）。
// 服务已在跑 → 直接用系统浏览器打开；没在跑 → 先拉起整合包里的启动程序（它会自启 Node 服务并打开浏览器）。
async function openWorkstation(){
  const url='http://127.0.0.1:9191/';
  const alive=async()=>{ try{ const c=new AbortController(); const t=setTimeout(()=>c.abort(),800); await fetch(url,{mode:'no-cors',cache:'no-store',signal:c.signal}); clearTimeout(t); return true; }catch(_){ return false; } };
  if(await alive()){
    await _releaseTopForExternal();
    const r=await api('/api/open-webapp',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url})});
    if(!r || !r.ok) showMessage('打开失败',(r&&r.message)||'未知错误');
    return;
  }
  let ws=null;
  try{ const list=(SOFTWARE&&SOFTWARE.length)?SOFTWARE:await loadSoftware(true); ws=(list||[]).find(s=>/工作站/.test(s.name||''))||null; }catch(_){}
  if(!ws){ showMessage('未找到工作站','整合包中没有登记「个人工作站」，请先在整合包软件中心添加 个人工作站.exe。'); return; }
  await _releaseTopForExternal();
  const r=await api('/api/software/launch',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:ws.id})});
  if(r && r.ok){ showToast('工作站启动中','个人工作站正在启动，浏览器会自动打开 127.0.0.1:9191'); }
  else showMessage('启动失败',(r&&r.message)||'未知错误');
}

// 快捷轮盘「备忘录」：顶栏 📝 笔记按钮已移除，改为直接打开备忘录弹窗并恢复上次编辑状态
function openNotesPanel(){
  restructureNotesToolbar();
  openModal('#notesModal');
  renderNotes();
  if(!activeNoteId && (DATA.notes||[]).length){ activeNoteId=DATA.notes[0].id; }
  if(noteDraft && noteDraft.id===activeNoteId){
    if($('#noteName')) $('#noteName').value=noteDraft.name;
    setNoteContent(noteDraft.content);
    renderMathIn(getNoteContentEl());
    anchorNotes = {...noteDraft.anchors};
  } else {
    fillNoteEditor();
  }
}

// ===== 卡片右键上下文菜单（第一批） =====
async function launchCardApp(app){
  await _releaseTopForExternal();
  const r=await api('/api/apps/'+app.id+'/launch',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
  if(!r.ok) showMessage('启动失败', r.message||'未知错误');
}
function closeCardCtxMenu(){ const m=$('#cardCtxMenu'); if(m) m.style.display='none'; }
function openCardCtxMenu(e, app){
  const m=$('#cardCtxMenu'); if(!m) return;
  m.innerHTML='';
  const items=[
    {label:'🚀 启动', act:()=>launchCardApp(app)},
    {label:'📂 打开所在目录', act:()=>openFolderByPath(app.path)},
    {label:'✏️ 重命名', act:()=>{ activeAppId=app.id; openRename({kind:'app', id:app.id, name:app.name, title:'修改应用名称'}); }},
    {label:'🗂 分类 / 封面详情', act:()=>openAppDetail(app.id)},
    {label:'🔗 复制路径', act:()=>copyPlainText(app.path)},
    {label:'🗑 删除', act:()=>confirmDialog('删除应用',`确定删除「${app.name}」吗？`, async ()=>{ await api('/api/apps/'+app.id,{method:'DELETE'}); await refresh(); })},
  ];
  items.forEach(it=>{ const b=document.createElement('button'); b.type='button'; b.className='ctx-item'; b.textContent=it.label;
    on(b,'click',()=>{ closeCardCtxMenu(); it.act(); }); m.appendChild(b); });
  m.style.display='block';
  const r=m.getBoundingClientRect(); let left=e.clientX, top=e.clientY;
  if(left+r.width>window.innerWidth-8) left=window.innerWidth-r.width-8;
  if(top+r.height>window.innerHeight-8) top=window.innerHeight-r.height-8;
  m.style.left=Math.max(8,left)+'px'; m.style.top=Math.max(8,top)+'px';
}
on(document,'mousedown',e=>{ const m=$('#cardCtxMenu'); if(m && m.style.display!=='none' && !e.target.closest('#cardCtxMenu')) closeCardCtxMenu(); });
on(document,'contextmenu',e=>{ if(!e.target.closest('#cardCtxMenu')) closeCardCtxMenu(); });

// 名称旁的圆形「打开所在文件夹」小图标
function dirIconBtn(path, title, onOpen){
  const b=document.createElement('button');
  b.type='button'; b.className='sc-dir-icon'; b.textContent='📖';
  b.title=title||'打开所在文件夹';
  on(b,'click', e=>{ e.stopPropagation(); e.preventDefault(); if(typeof onOpen==='function') onOpen(); else openFolderByPath(path); });
  return b;
}

const REC_GRADIENTS=['linear-gradient(135deg,#f59e0b,#ef4444)','linear-gradient(135deg,#22d3ee,#3b82f6)','linear-gradient(135deg,#a855f7,#ec4899)','linear-gradient(135deg,#10b981,#14b8a6)','linear-gradient(135deg,#f43f5e,#fb923c)','linear-gradient(135deg,#6366f1,#06b6d4)'];

// 网站分类体系
const WEB_CATEGORIES=[
  {id:'music',   label:'音乐', icon:'🎵'},
  {id:'novel',   label:'小说', icon:'📖'},
  {id:'video',   label:'影视', icon:'🎬'},
  {id:'anime',   label:'动漫', icon:'📺'},
  {id:'comic',   label:'漫画', icon:'📚'},
  {id:'game',    label:'游戏', icon:'🎮'},
  {id:'study',   label:'学习', icon:'✏️'},
  {id:'tool',    label:'工具', icon:'🛠'},
  {id:'news',    label:'资讯', icon:'📰'},
  {id:'social',  label:'社交', icon:'💬'},
  {id:'download',label:'下载', icon:'⬇️'},
  {id:'other',   label:'其他', icon:'📦'}
];
function inferWebCategory(name,url){
  const t=((name||'')+' '+(url||'')).toLowerCase();
  if(/mail\.qq\.com|mail\.163\.com|mail\.126\.com|gmail|邮箱|邮件/.test(t)) return 'tool';
  if(/music|163\.com|y\.qq\.com|音乐|网易云|酷狗|酷我|spotify|ytmusic/.test(t)) return 'music';
  if(/漫画|comic|manga|哔哩漫画|快看|dmzj|动漫之家|腾讯动漫|ac\.qq/.test(t)) return 'comic';
  if(/novel|小说|书架|阅读|book\.tstrs|saltyleo|电子书/.test(t)) return 'novel';
  if(/anime|番剧|动漫|bangumi|bgm\.tv|樱花|dmhy/.test(t)) return 'anime';
  if(/video|影视|电影|剧集|bilibili|哔哩|libretv|youtube|yt\.com|短剧|电视剧/.test(t)) return 'video';
  if(/game|游戏|扫雷|纸牌|棋|牌|nite\.games|cardgame|围棋|天元/.test(t)) return 'game';
  if(/study|学习|教程|词典|雅思|考试|英语|ielts|school|course|wiki|百科|万方|维普|知网|wanfang|cqvip|cnki|学术|期刊|论文|词霸|iciba|youdao|有道|dict/.test(t)) return 'study';
  if(/news|资讯|新闻|头条|日报/.test(t)) return 'news';
  if(/social|社区|社交|贴吧|论坛|chat|知乎|zhihu/.test(t)) return 'social';
  if(/download|下载|bt|磁力|torrent|网盘|qbittorrent/.test(t)) return 'download';
  if(/tool|工具|翻译|pdf|截图|剪辑|搜索|search|引擎|修图|抠图|作图|设计|美图|canva|remove\.bg|photopea|邮箱|邮件|mail|gmail/.test(t)) return 'tool';
  return 'other';
}
function webCategory(entry){ const f=getWebFlag(entry.url); return f.category || inferWebCategory(entry.name,entry.url); }

function uuidv4() { return 'id-' + Math.random().toString(36).substr(2, 9); }

// ==================== 基础 API 与 工具 ====================
async function api(path,opts={}){ 
    try{ const r=await fetch(path,opts); if(!r.ok) return {ok:false,message:'HTTP '+r.status}; return await r.json(); } 
    catch(e){ console.error('API',path,e); return {ok:false,message:'网络请求失败',err:String(e&&e.message||e)}; } 
}
function escapeHtml(s){ return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
// 弹窗/面板打开时把壳窗口临时抬到最前（不激活），关闭且无其他浮层时回到底层
function raiseShell(){ if(window.shellAPI&&window.shellAPI.holdTop) window.shellAPI.holdTop(); api('/shell/top').catch(()=>{}); }
function lowerShell(){ if(!anyModalOpen() && !$('#webviewPanel').classList.contains('show') && !$('#aiPanel').classList.contains('show')){ // 压底与归还焦点错到退出动画启动后的下一帧，避免和面板关闭重排、原生 Z 序调整挤在同一帧造成卡顿
  setTimeout(()=>{ if(window.shellAPI&&window.shellAPI.releaseTop) window.shellAPI.releaseTop(); api('/shell/bottom?restoreFg=1').catch(()=>{}); },60); } }
function openRename(opts){ renameCtx=opts; const h=$('#renameModal h2'); if(h) h.textContent=opts.title||'修改名称'; if($('#renameInput')) $('#renameInput').value=opts.name||''; openModal('#renameModal'); }
function openModal(sel){ const el=typeof sel==='string'?$(sel):sel; if(el){ _modalZTop+=1; el.style.zIndex=_modalZTop; // 面板重新打开即脱离挂起态：清掉残留的同面板挂起条目，避免右键被判 dup 而跳过
  if(suspendedPanels.some(p=>p.el===el)){ suspendedPanels=suspendedPanels.filter(p=>p.el!==el); renderRightDock(); }
  // 软件中心每次打开都回到分类层的快捷键导航态，清掉上次残留的卡片高亮/索引，避免回车误启别的软件
  if(el.id==='softwareModal'){ kbArea['software']='tabs'; delete kbFocusIdx['sw-cat']; delete kbFocusIdx['sw-mine']; delete kbFocusIdx['software']; }
  el.classList.add('show'); raiseShell(); if(window.__syncDeckState) window.__syncDeckState(); } }
function closeModal(el){ if(!el) return; el.classList.remove('show');
  // 释放弹窗内残留的 DOM 焦点与快捷键高亮圈：弹窗关掉后回车/空格不会再点到已隐藏的按钮，也不会把焦点圈带到别的页面
  const _ae=document.activeElement;
  if(_ae && _ae !== document.body && el.contains(_ae) && _ae.blur){ try{ _ae.blur(); }catch(_){} }
  el.querySelectorAll('.kb-focus').forEach(x=>x.classList.remove('kb-focus'));
  if(suspendedPanels.some(p=>p.el===el)){ suspendedPanels=suspendedPanels.filter(p=>p.el!==el); renderRightDock(); } if(el.id==='appDetailModal'){ const b=$('#detailLaunchBtn'); if(b) b.classList.remove('launch-pulse'); delete kbFocusIdx['detail']; el.querySelectorAll('.kb-focus').forEach(x=>x.classList.remove('kb-focus')); } lowerShell(); if(window.__syncDeckState) window.__syncDeckState();
  // 壁纸唤醒错到下一帧：避开浮层关闭重排与原生 Z 序调整挤在同一帧，恢复期主线程不再被一次性占满。
  // 弹窗/详情全部关闭且无面板驻留时复位卡片选中，避免关闭后原卡片残留抬高
  if(!anyModalOpen() && !$('#webviewPanel').classList.contains('show') && !$('#aiPanel').classList.contains('show')){ clearSelection(); }
  if(window.__wakeWall) setTimeout(window.__wakeWall, 120);
  }
function anyModalOpen(){ return !!document.querySelector('.modal.show'); }
// 当前打开的最顶层面板：普通弹窗按内联 zIndex 排序，其次网页/AI 面板；供穿透到 body 时回退挂起
function topOpenPanel(){
  const modals=[...document.querySelectorAll('.modal.show')].sort((a,b)=> (+b.style.zIndex||0)-(+a.style.zIndex||0));
  if(modals[0]) return modals[0];
  const wv=$('#webviewPanel'); if(wv&&wv.classList.contains('show')) return wv;
  const ai=$('#aiPanel'); if(ai&&ai.classList.contains('show')) return ai;
  return null;
}
// 某弹窗 / 面板是否是当前最顶层浮层：子弹窗（添加软件 / 目录扫描 / 消息框等）盖在上面时，快捷键不再作用于底层面板
function isTopPanel(id){ const t=topOpenPanel(); return !!(t && t.id===id); }
function calcAge(b){ if(!b) return ''; const p=String(b).split('-').map(Number); if(p.length!==3||p.some(isNaN)) return ''; const [y,m,d]=p,t=new Date(); let a=t.getFullYear()-y; const tm=t.getMonth()+1,td=t.getDate(); if(tm<m||(tm===m&&td<d)) a--; return a>=0?a+' 岁':''; }
let msgTimer=null;
function confirmDialog(title, body, onConfirm, confirmText){
  showMessage(title, body, [
    {text:'取消', onClick:()=>{}},
    {text: confirmText||'删除', primary:true, onClick:()=>{ if(typeof onConfirm==='function') onConfirm(); }}
  ]);
}
// ===== 批量删除状态 =====
const BATCH={mode:{},sel:{}};
function batchToggle(scope){ BATCH.mode[scope]=!BATCH.mode[scope]; if(BATCH.mode[scope]){ BATCH.sel[scope]=BATCH.sel[scope]||new Set(); } else { BATCH.sel[scope]=new Set(); const bid=BATCH_BAR_IDS[scope]; if(bid){ const old=document.getElementById(bid); if(old) old.remove(); } } return BATCH.mode[scope]; }
function batchSet(scope,id,on){ const s=BATCH.sel[scope]=BATCH.sel[scope]||new Set(); on?s.add(id):s.delete(id); }
function batchIds(scope){ return [...(BATCH.sel[scope]||new Set())]; }
function buildBatchBar(scope, anchorEl, allIds, opts){
  opts=opts||{};
  const old=document.getElementById(opts.barId); if(old) old.remove();
  const bar=document.createElement('div'); bar.id=opts.barId; bar.className='batch-bar';
  const sel=BATCH.sel[scope]=BATCH.sel[scope]||new Set();
  const allCb=document.createElement('input'); allCb.type='checkbox'; allCb.title='全选';
  allCb.checked=allIds.length>0&&allIds.every(id=>sel.has(id));
  const cnt=document.createElement('span'); cnt.className='batch-count'; cnt.textContent=`已选 ${sel.size} 项`;
  const del=document.createElement('button'); del.className='btn tiny danger'; del.textContent='删除所选';
  const exit=document.createElement('button'); exit.className='btn tiny ghost'; exit.textContent='退出批量';
  allCb.onchange=()=>{ allIds.forEach(id=>batchSet(scope,id,allCb.checked)); opts.refresh(); };
  del.onclick=()=>{ if(!sel.size){ showMessage('提示','请先勾选要删除的条目'); return; } confirmDialog('批量删除',`确定删除所选 ${sel.size} 个${opts.unit||'条目'}吗？`,opts.onDelete); };
  exit.onclick=()=>{ batchToggle(scope); opts.refresh(); };
  bar.append(allCb,cnt,del,exit);
  if(anchorEl.parentNode) anchorEl.parentNode.insertBefore(bar,anchorEl);
}
function batchCheckbox(scope,id){
  const cb=document.createElement('input'); cb.type='checkbox'; cb.className='batch-check'; cb.dataset.id=id;
  cb.checked=(BATCH.sel[scope]||new Set()).has(id);
  cb.onchange=()=>{ batchSet(scope,id,cb.checked); const bar=document.getElementById((BATCH_BAR_IDS[scope]||'')); if(bar){ const cnt=bar.querySelector('.batch-count'); if(cnt) cnt.textContent=`已选 ${(BATCH.sel[scope]||new Set()).size} 项`; const allCb=bar.querySelector('input[type=checkbox]'); if(allCb){ const all=[...bar.parentNode.querySelectorAll('.batch-check')].map(x=>x.dataset.id); allCb.checked=all.length>0&&all.every(x=>(BATCH.sel[scope]||new Set()).has(x)); } } };
  return cb;
}
const BATCH_BAR_IDS={notes:'notesBatchBar',web:'webBatchBar',software:'swBatchBar',wall:'wallBatchBar'};
function clearBatchBar(scope){ const bid=BATCH_BAR_IDS[scope]; if(bid){ const old=document.getElementById(bid); if(old) old.remove(); } }

// ===== 失效 / 空条目清理 =====
function _cleanNames(list){ const lines=list.slice(0,12).map(x=>'· '+(x.name||'未命名')); if(list.length>12) lines.push(`…等共 ${list.length} 项`); return lines.join('\n'); }
async function _scanCleanup(){ const r=await api('/api/cleanup/scan',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}); return (r&&r.ok)?r:null; }

async function cleanupNotes(){
  const r=await _scanCleanup();
  if(!r){ showMessage('清理无效','扫描失败，请稍后再试。'); return; }
  const list=r.notes||[];
  if(!list.length){ showMessage('清理无效','没有空内容的备忘录。'); return; }
  confirmDialog('清理空备忘录',`将删除 ${list.length} 条没有内容的备忘录：\n${_cleanNames(list)}\n\n（只删除条目记录，不影响其他文件）`, async ()=>{
    for(const n of list){ await api('/api/notes/'+n.id,{method:'DELETE'}); }
    DATA.notes=(DATA.notes||[]).filter(x=>!list.some(n=>n.id===x.id));
    if(activeNoteId && list.some(n=>n.id===activeNoteId)){ activeNoteId=DATA.notes[0]?DATA.notes[0].id:null; noteDirty=false; }
    await refresh(); renderNotes(); fillNoteEditor();
    showMessage('完成',`已清理 ${list.length} 条空备忘录。`);
  });
}

async function cleanupWalls(){
  const r=await _scanCleanup();
  if(!r){ showMessage('清理无效','扫描失败，请稍后再试。'); return; }
  const list=r.wallpapers||[];
  if(!list.length){ showMessage('清理无效','没有文件缺失的壁纸。'); return; }
  confirmDialog('清理失效壁纸',`将删除 ${list.length} 张本地文件已不存在的壁纸：\n${_cleanNames(list)}\n\n（远程链接壁纸不受影响）`, async ()=>{
    for(const w of list){ await api('/api/wallpapers/'+w.id,{method:'DELETE'}); }
    DATA.wallpapers=(DATA.wallpapers||[]).filter(x=>!list.some(w=>w.id===x.id));
    await refresh(); renderWallpaperSettings();
    showMessage('完成',`已清理 ${list.length} 张失效壁纸。`);
  });
}

async function cleanupSoftware(){
  const r=await _scanCleanup();
  if(!r){ showMessage('清理无效','扫描失败，请稍后再试。'); return; }
  const list=r.software||[];
  if(!list.length){ showMessage('清理无效','没有路径对应不上的软件。'); return; }
  confirmDialog('清理失效软件',`将处理 ${list.length} 个路径对应不上的软件：\n${_cleanNames(list)}\n\n（内置应用从中心移除、可在「已隐藏」恢复；自定义条目彻底删除）`, async ()=>{
    for(const s of list){
      if(s.builtin){ await api('/api/software/hide',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:s.id})}); }
      else { await api('/api/software/custom/'+s.id,{method:'DELETE'}); }
    }
    await loadSoftware(true); renderSoftware();
    showMessage('完成',`已清理 ${list.length} 个失效软件。`);
  });
}

async function cleanupOffice(){
  const r=await _scanCleanup();
  if(!r){ showMessage('清理无效','扫描失败，请稍后再试。'); return; }
  const docs=r.docs||[], apps=r.office_apps||[];
  if(!docs.length && !apps.length){ showMessage('清理无效','没有路径找不到、打不开或软件自带无关的文档、办公软件。'); return; }
  const docMissing=docs.filter(d=>d.reason==='missing');
  const docUnopen=docs.filter(d=>d.reason==='unopenable');
  const docNoise=docs.filter(d=>d.reason==='noise');
  const parts=[];
  if(docMissing.length) parts.push(`路径找不到的文档 ${docMissing.length} 个：\n${_cleanNames(docMissing)}`);
  if(docUnopen.length) parts.push(`存在但打不开的文档 ${docUnopen.length} 个：\n${_cleanNames(docUnopen)}`);
  if(docNoise.length) parts.push(`软件自带无关文档 ${docNoise.length} 个：\n${_cleanNames(docNoise)}`);
  if(apps.length) parts.push(`办公软件 ${apps.length} 个：\n${_cleanNames(apps)}`);
  confirmDialog('清理失效条目',`将移除以下条目：\n\n${parts.join('\n\n')}\n\n（只移除启动器内的条目记录，不删除磁盘上的其他文件）`, async ()=>{
    for(const d of docs){ await api('/api/docs/'+d.id,{method:'DELETE'}); }
    for(const a of apps){ await api('/api/office-apps/'+a.id,{method:'DELETE'}); }
    await refreshOffice();
    showMessage('完成',`已清理 ${docs.length} 个文档、${apps.length} 个办公软件。`);
  },'确认清理');
}

function showMessage(title,body,actions){ 
    actions=actions||[{text:'知道了',primary:true}]; 
    if($('#msgTitle')) $('#msgTitle').textContent=title; 
    if($('#msgBody')) $('#msgBody').textContent=body; 
    const box=$('#msgActions'); if(!box) return; box.innerHTML=''; 
    actions.forEach(a=>{ 
        const b=document.createElement('button'); b.className='btn '+(a.primary?'primary':'ghost'); b.textContent=a.text; 
        b.addEventListener('click',()=>{ closeModal($('#messageModal')); if(typeof a.onClick==='function') a.onClick(); }); 
        box.appendChild(b); 
    }); openModal('#messageModal');
    clearTimeout(msgTimer);
    const autoClose = actions.length===1 && typeof actions[0].onClick!=='function';
    if(autoClose) msgTimer=setTimeout(()=>{ closeModal($('#messageModal')); }, 3000);
}

// 轻量非模态浮层提示：用于保存成功等无需打断编辑的反馈
let toastTimer=null;
function showToast(title, body){
  let box=$('#toastBox');
  if(!box){ box=document.createElement('div'); box.id='toastBox'; document.body.appendChild(box); }
  box.innerHTML='';
  const t=document.createElement('div'); t.className='toast-title'; t.textContent=title||'';
  const b=document.createElement('div'); b.className='toast-body'; b.textContent=body||'';
  box.append(t,b);
  box.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer=setTimeout(()=>box.classList.remove('show'),1800);
}

// ==================== 声音与音效 ====================
let audioCtx=null;
function initAudio(){ if(!audioCtx){ try{ audioCtx=new (window.AudioContext||window.webkitAudioContext)(); }catch(e){ audioCtx=null; } } if(audioCtx&&audioCtx.state==='suspended') audioCtx.resume().catch(()=>{}); }
function beep(f,d,t,v){ if(!audioCtx) return; if(audioCtx.state==='suspended') audioCtx.resume().catch(()=>{}); try{ const o=audioCtx.createOscillator(),g=audioCtx.createGain(); o.type=t||'sine'; o.frequency.value=f; const n=audioCtx.currentTime; g.gain.setValueAtTime(v||.04,n); g.gain.exponentialRampToValueAtTime(.0001,n+d); o.connect(g); g.connect(audioCtx.destination); o.start(n); o.stop(n+d); }catch(e){} }
const soundTick=()=>beep(900,.05,'sine',.025);
const soundClick=()=>beep(520,.09,'triangle',.06);

// ==================== 音乐库（范围 全部/分组 × 方式 循环/轮播；单曲倍速；全局音量） ====================
let musicTracks=[], musicGroups=[], musicSettings={music_mode:'all', active_music_group_id:'', music_play:'loop'};
let musicQueue=[], musicIdx=-1, musicTab='all', musicKb=0;

function musicAudio(){ return $('#globalAudio'); }
function musicGroupOf(id){ const g=musicGroups.find(x=>x.id===id); return g?g.name:''; }

function syncMusicPlayUI(playing){
  const libBtn=$('#mlPlayBtn');
  const label = playing ? '⏸' : '▶';
  if(libBtn) libBtn.textContent=label;
}
function setMusicTitle(name){
  if($('#mlNowTitle')) $('#mlNowTitle').textContent=name||'未加载音乐';
}

async function loadMusicQueue(){
  const res=await api('/api/music/list');
  if(res.ok){
    musicTracks=res.files||[];
    musicGroups=res.groups||[];
    musicSettings=Object.assign({music_mode:'all',active_music_group_id:'',music_play:'loop'}, res.settings||{});
  }
  refreshMusicQueue();
  const audio=musicAudio();
  if(audio&&audio.src){
    const cur=musicQueue.findIndex(t=>decodeURIComponent(audio.src).endsWith(t.file));
    musicIdx=cur>=0?cur:-1;
  }
  renderMusicLib();
}
const loadMusicFolder=loadMusicQueue;

function refreshMusicQueue(){
  let list=musicTracks.slice();
  if(musicSettings.music_mode==='group') list=list.filter(t=>t.group_id===musicSettings.active_music_group_id);
  if(musicTab==='like') list=list.filter(t=>t.liked);
  else if(musicTab==='star') list=list.filter(t=>t.starred);
  musicQueue=list;
}

function mlActBtn(label,title,fn){
  const b=document.createElement('button');
  b.type='button'; b.className='sc-dir-icon'; b.textContent=label; b.title=title;
  on(b,'click',e=>{ e.stopPropagation(); e.preventDefault(); fn(); });
  return b;
}

function playMusicAt(i){
  if(i<0||i>=musicQueue.length) return;
  const t=musicQueue[i], a=musicAudio(); if(!a) return;
  musicIdx=i; musicKb=i;
  a.src=t.url; setMusicTitle(t.name);
  a.playbackRate=(t.speed||1);
  a.play().then(()=>syncMusicPlayUI(true)).catch(()=>syncMusicPlayUI(false));
  renderMusicLib();
}
function toggleMusicPlay(){
  const a=musicAudio(); if(!a) return;
  if(!a.src){ if(musicQueue.length) playMusicAt(0); return; }
  if(a.paused){ a.play().then(()=>syncMusicPlayUI(true)).catch(()=>{}); }
  else { a.pause(); syncMusicPlayUI(false); }
}
function playNext(auto){
  if(!musicQueue.length) return;
  if(musicIdx<musicQueue.length-1) playMusicAt(musicIdx+1);
  else if(!auto) playMusicAt(0);
}
function playPrev(){
  if(!musicQueue.length) return;
  playMusicAt(musicIdx<=0?0:musicIdx-1);
}

async function commitMusic(t, patch){
  const r=await api(`/api/music/${encodeURIComponent(t.file)}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(patch)});
  if(r.ok){ if(r.track) Object.assign(t, r.track); else Object.assign(t, patch); await loadMusicQueue(); }
  else showMessage('操作失败',r.message||'未知错误');
}

async function uploadMusicFiles(fileList){
  const files=Array.from(fileList||[]).filter(f=>/\.(mp3|flac|wav|m4a|ogg)$/i.test(f.name)||f.type.startsWith('audio/'));
  if(!files.length){ showMessage('提示','仅支持音频文件 mp3/flac/wav/m4a/ogg'); return; }
  let ok=0;
  for(const f of files){
    const fd=new FormData(); fd.append('file',f);
    const r=await api('/api/music/upload',{method:'POST',body:fd});
    if(r.ok) ok++; else showMessage('上传失败',r.message||f.name);
  }
  if(ok){ await loadMusicQueue(); showMessage('完成',`已添加 ${ok} 首音乐`); }
}

async function renameMusicTrack(t){
  const val=await askName({title:'音乐改名',hint:'仅修改显示名称，不改动磁盘文件',value:t.name});
  if(val===null) return;
  await commitMusic(t,{title:(val||'').trim()});
}
function deleteMusicTrack(t){
  confirmDialog('删除曲目','确定从音乐库移除该曲目吗？（磁盘音频文件保留）', async ()=>{
    const r=await api(`/api/music/${encodeURIComponent(t.file)}`,{method:'DELETE'});
    if(r.ok) await loadMusicQueue(); else showMessage('删除失败',r.message||'未知错误');
  });
}

async function commitMusicSettings(patch){
  await api('/api/music/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(patch)});
  Object.assign(musicSettings,patch);
  refreshMusicQueue(); renderMusicLib();
}
async function reorderMusic(files){
  await api('/api/music/reorder',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({files})});
  await loadMusicQueue();
}

function makeMusicItem(t,i){
  const li=document.createElement('li');
  li.className='sort-item ml-item'+(i===musicIdx?' active':'');
  li.draggable=true; li.dataset.id=t.file;
  const groupTag=(musicSettings.music_mode!=='group'&&t.group_id)?`<span class="wall-group-tag">${escapeHtml(musicGroupOf(t.group_id))}</span>`:'';
  const likeBtn=`<button class="btn tiny flag-like${t.liked?' active':''}" data-m-like="${escapeHtml(t.file)}" title="喜爱">${t.liked?'❤️':'🤍'}</button>`;
  const starBtn=`<button class="btn tiny flag-star${t.starred?' active':''}" data-m-star="${escapeHtml(t.file)}" title="收藏">${t.starred?'⭐':'☆'}</button>`;
  const speed=t.speed||1;
  const rateCtrl=`<span class="wall-rate-row"><input type="range" class="wall-rate-range" min="0.1" max="3" step="0.1" value="${speed}" data-rate-music="${escapeHtml(t.file)}" title="该曲目倍速 0.1–3"><span class="wall-rate-num-wrap"><input type="number" class="wall-rate-num" min="0.1" max="3" step="0.1" value="${speed.toFixed(1)}" data-rate-num-music="${escapeHtml(t.file)}" title="输入倍速 0.1–3"><span class="wall-rate-x">×</span></span></span>`;
  li.innerHTML=`<span class="drag-handle">⋮⋮</span><span class="mini-cover music-cover">🎵</span><span class="sort-name ml-name">${escapeHtml(t.name)}</span>${groupTag}${rateCtrl}`;
  const renameBtn=mlActBtn('✏️','改名',()=>renameMusicTrack(t));
  li.appendChild(renameBtn);
  li.insertAdjacentHTML('beforeend',likeBtn+starBtn);
  const dir=dirIconBtn(null,'打开所在文件夹',()=>openFolderByFile(t.url)); li.appendChild(dir);
  const del=mlActBtn('🗑','删除',()=>deleteMusicTrack(t)); li.appendChild(del);

  li.querySelector('[data-m-like]').onclick=e=>{ e.stopPropagation(); commitMusic(t,{liked:!t.liked}); };
  li.querySelector('[data-m-star]').onclick=e=>{ e.stopPropagation(); commitMusic(t,{starred:!t.starred}); };

  const rateRange=li.querySelector('[data-rate-music]');
  const rateNum=li.querySelector('[data-rate-num-music]');
  const syncNum=r=>{ if(rateNum) rateNum.value=r.toFixed(1); };
  const commitSpeed=async r=>{
    if(!(r>=0.1&&r<=3)) r=1;
    rateRange.value=String(r); syncNum(r);
    await commitMusic(t,{speed:r});
    const a=musicAudio();
    if(a && musicQueue[musicIdx]===t) a.playbackRate=r;
  };
  if(rateRange){
    on(rateRange,'input',e=>{ e.stopPropagation(); syncNum(Number(rateRange.value)); });
    on(rateRange,'change',e=>{ e.stopPropagation(); commitSpeed(Number(rateRange.value)); });
  }
  if(rateNum){
    on(rateNum,'input',e=>{ e.stopPropagation(); });
    on(rateNum,'change',e=>{ e.stopPropagation(); commitSpeed(Number(rateNum.value)); });
    on(rateNum,'keydown',e=>{ if(e.key==='Enter'){ e.stopPropagation(); rateNum.blur(); } });
  }

  on(li,'click',e=>{ if(e.target.closest('.flag-like, .flag-star, .sc-dir-icon, .wall-rate-row')) return; playMusicAt(i); soundClick(); });
  const nameEl=li.querySelector('.ml-name');
  on(nameEl,'dblclick',()=>renameMusicTrack(t));
  return li;
}

function renderMusicLib(){
  const list=$('#mlList'); if(!list) return;
  // 范围 / 方式按钮态
  $$('#mlScopeSwitch .mode-btn').forEach(b=>b.classList.toggle('active',b.dataset.scope===musicSettings.music_mode));
  $$('#mlPlaySwitch .mode-btn').forEach(b=>b.classList.toggle('active',b.dataset.play===musicSettings.music_play));
  const groupPanel=$('#mlGroupPanel');
  if(groupPanel) groupPanel.classList.toggle('hidden',musicSettings.music_mode!=='group');
  // 分组 chips
  const chips=$('#mlGroupChips');
  if(chips){
    chips.innerHTML='';
    musicGroups.forEach(g=>{
      const btn=document.createElement('button');
      btn.type='button'; btn.className='group-chip'+(g.id===musicSettings.active_music_group_id?' active':'');
      const count=musicTracks.filter(t=>t.group_id===g.id).length;
      btn.innerHTML=`<span>${escapeHtml(g.name)}</span><span class="chip-count">${count}</span>`;
      on(btn,'click',()=>commitMusicSettings({active_music_group_id:g.id}));
      chips.appendChild(btn);
    });
  }
  const curG=musicGroups.find(g=>g.id===musicSettings.active_music_group_id);
  if($('#mlGroupName')) $('#mlGroupName').value=curG?curG.name:'';
  if($('#mlGroupInterval')) $('#mlGroupInterval').value=curG?(curG.interval??30):30;
  // 筛选态
  $$('#mlFilterTabs .wall-tab').forEach(b=>b.classList.toggle('active',b.dataset.mtab===musicTab));
  // 列表
  list.innerHTML='';
  if(!musicQueue.length){
    list.innerHTML='<li class="ml-empty">音乐库为空，拖入音频文件或点「选择音乐」添加</li>';
    return;
  }
  musicQueue.forEach((t,i)=>list.appendChild(makeMusicItem(t,i)));
  enableDragSort(list, async ids=>{ await reorderMusic(ids); });
}

function bindMusicDrop(zoneSel){
  const zone=$(zoneSel); if(!zone) return;
  ['dragover','dragenter'].forEach(ev=>on(zone,ev,e=>{ e.preventDefault(); e.stopPropagation(); zone.classList.add('dragover'); }));
  ['dragleave','drop'].forEach(ev=>on(zone,ev,e=>{ e.preventDefault(); e.stopPropagation(); zone.classList.remove('dragover'); }));
  on(zone,'drop',async e=>{ const dt=e.dataTransfer; if(dt&&dt.files) await uploadMusicFiles(dt.files); });
}

let musicKbHandler=null;
function initMusicPlayer() {
  const audio=musicAudio(); if(!audio) return;

  audio.volume=(localStorage.getItem('music_vol')||50)/100;
  audio.playbackRate=1;
  const volEl=$('#mlVolume'), volNum=$('#mlVolumeNum');
  if(volEl) volEl.value=audio.volume*100;
  if(volNum) volNum.textContent=Math.round(audio.volume*100)+'%';

  on($('#musicLibBtn'),'click',async ()=>{ await loadMusicQueue(); openModal('#musicLibModal'); soundClick(); });
  on($('#shortcutsBtn'),'click',()=>{ openModal('#shortcutsModal'); soundClick(); });

  on($('#mlPlayBtn'),'click',()=>toggleMusicPlay());
  on($('#mlPrevBtn'),'click',()=>playPrev());
  on($('#mlNextBtn'),'click',()=>playNext(false));

  const syncProgress=()=>{
    if(audio.duration){
      const pct=(audio.currentTime/audio.duration)*100;
      const mp=$('#mlProgress'); if(mp) mp.value=pct;
      const m=Math.floor(audio.currentTime/60), s=Math.floor(audio.currentTime%60).toString().padStart(2,'0');
      if($('#mlMusicTime')) $('#mlMusicTime').textContent=`${m}:${s}`;
    }
  };
  on(audio,'timeupdate',syncProgress);
  on($('#mlProgress'),'input',e=>{ if(audio.duration) audio.currentTime=(e.target.value/100)*audio.duration; });
  const applyVol=v=>{ audio.volume=v/100; localStorage.setItem('music_vol',v); if(volEl) volEl.value=v; if(volNum) volNum.textContent=v+'%'; };
  on(volEl,'input',e=>applyVol(Number(e.target.value)));
  on(audio,'ended',()=>{
    const scope=musicSettings.music_mode, play=musicSettings.music_play;
    if(scope==='all'&&play==='loop'){ audio.currentTime=0; audio.play().catch(()=>{}); return; }
    if(musicIdx<musicQueue.length-1){ playMusicAt(musicIdx+1); }
    else if(play==='loop'){ playMusicAt(0); }
    else { syncMusicPlayUI(false); }
  });

  on($('#mlPickFile'),'change',async e=>{ await uploadMusicFiles(e.target.files); e.target.value=''; });
  const addNetwork=()=>{ const url=prompt('请输入音乐直链 URL (mp3/flac/wav 等):'); if(!url) return; audio.src=url; setMusicTitle('网络音乐'); audio.playbackRate=1; audio.play().then(()=>syncMusicPlayUI(true)).catch(()=>{}); };
  on($('#mlUrlBtn'),'click',addNetwork);
  on($('#mlFolderBtn'),'click',()=>fsBrowse('music',{types:'media',title:'音乐库'}));

  // 范围 / 方式 / 筛选 / 分组控件
  $$('#mlScopeSwitch .mode-btn').forEach(b=>on(b,'click',()=>commitMusicSettings({music_mode:b.dataset.scope})));
  $$('#mlPlaySwitch .mode-btn').forEach(b=>on(b,'click',()=>commitMusicSettings({music_play:b.dataset.play})));
  $$('#mlFilterTabs .wall-tab').forEach(b=>on(b,'click',()=>{ musicTab=b.dataset.mtab; refreshMusicQueue(); renderMusicLib(); }));
  on($('#mlAddGroupBtn'),'click',async ()=>{
    const val=await askName({title:'新建分组',hint:'分组名称',value:''});
    if(val===null) return;
    const r=await api('/api/music/groups',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:(val||'').trim()||'新分组',interval:30})});
    if(r.ok){ await loadMusicQueue(); commitMusicSettings({active_music_group_id:r.id}); }
  });
  on($('#mlDelGroupBtn'),'click',()=>{
    const gid=musicSettings.active_music_group_id; if(!gid) return;
    confirmDialog('删除分组','确定删除当前音乐分组吗？组内曲目将变为未分组。', async ()=>{
      const r=await api(`/api/music/groups/${gid}`,{method:'DELETE'});
      if(r.ok) await loadMusicQueue(); else showMessage('删除失败',r.message||'未知错误');
    });
  });
  on($('#mlGroupName'),'change',async e=>{
    const gid=musicSettings.active_music_group_id; if(!gid) return;
    await api(`/api/music/groups/${gid}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:e.target.value})});
    await loadMusicQueue();
  });
  on($('#mlGroupInterval'),'change',async e=>{
    const gid=musicSettings.active_music_group_id; if(!gid) return;
    await api(`/api/music/groups/${gid}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({interval:parseInt(e.target.value,10)||30})});
  });

  bindMusicDrop('#mlDropZone');

  // 键盘 WSAD：弹窗打开时生效
  musicKbHandler=e=>{
    const modal=$('#musicLibModal'); if(!modal||!modal.classList.contains('show')) return;
    if(isRadialWheelOpen()) return;  // 快捷轮盘盖在最上面时不操作背后的音乐列表
    if(focusedTextEntry()) return;  // 输入框/分组名聚焦时，W/S/Enter 让位给文本输入，不导航列表
    const items=$$('#mlList .ml-item'); if(!items.length) return;
    const key=e.key.toLowerCase();
    if(key==='w'||key==='s'){
      e.preventDefault();
      musicKb=(musicKb+(key==='s'?1:-1)+items.length)%items.length;
      items.forEach((el,i)=>el.classList.toggle('kb-focus',i===musicKb));
      items[musicKb].scrollIntoView({block:'nearest'}); soundTick();
    } else if(key==='enter'){
      e.preventDefault(); playMusicAt(musicKb);
    }
  };
  document.addEventListener('keydown',musicKbHandler);
}

function applyWallSound(on) {
  const vd = $('#wallpaperVideo'), toggle = $('#wallSoundToggle'), volSlider = $('#wallVolumeSlider');
  if (!vd) return;
  if (on) {
    const v = parseInt(localStorage.getItem('wall_volume') || '50', 10);
    vd.muted = false; vd.volume = v / 100;
    localStorage.setItem('wall_sound', '1');
    if (toggle) toggle.checked = true;
    if (vd.paused) vd.play().catch(()=>{});
  } else {
    vd.muted = true; localStorage.setItem('wall_sound', '0');
    if (toggle) toggle.checked = false;
  }
}
function toggleWallSound(){ applyWallSound(localStorage.getItem('wall_sound') !== '1'); }
function setWallVolume(v) {
  const vd = $('#wallpaperVideo'), volSlider = $('#wallVolumeSlider');
  v = Math.max(0, Math.min(100, v));
  if (volSlider) volSlider.value = v;
  localStorage.setItem('wall_volume', String(v));
  if (vd) vd.volume = v / 100;
}
function wallRateOf(w, scope){
  const key=scope==='group'?'rate_group':'rate_single';
  let r=Number(w&&w[key]);
  if(!(r>=0.1&&r<=3)) r=Number(w&&w.rate);
  return (r>=0.1&&r<=3)?r:1;
}

function initWallSound() {
  const toggle = $('#wallSoundToggle'), vd = $('#wallpaperVideo'), volSlider = $('#wallVolumeSlider');
  if (!toggle || !vd) return;
  const savedSound = localStorage.getItem('wall_sound') === '1';
  const savedVol = localStorage.getItem('wall_volume') || 50;
  toggle.checked = savedSound;
  if (volSlider) volSlider.value = savedVol;
  if (savedSound) { vd.muted = false; vd.volume = savedVol / 100; }

  on(toggle, 'change', function() { applyWallSound(this.checked); });

  on(volSlider, 'input', function() { setWallVolume(parseInt(this.value, 10)); });
}

// ---- 界面动画总开关：关闭后压掉 CSS transition/animation，降低软件合成下的整窗重绘开销 ----
function applyAnimations(off){
  const toggle=$('#animToggle');
  document.body.classList.toggle('anim-off', !!off);
  localStorage.setItem('stars_anim_off', off?'1':'0');
  if(toggle) toggle.checked=!!off;
}
function initAnimToggle(){
  const toggle=$('#animToggle'); if(!toggle) return;
  const off=localStorage.getItem('stars_anim_off')==='1';
  document.body.classList.toggle('anim-off', off);
  toggle.checked=off;
  on(toggle,'change',function(){ applyAnimations(this.checked); });
}

// ==================== 太阳镀层 ====================
function buildShardHtml(){
  const FACE_LIGHT='url(#goldFacet)';
  const FACE_DARK='rgba(214,170,96,.15)';
  const FACE_SIDE='url(#goldFacetSide)';
  const FACE_GUARD='rgba(176,124,58,.07)';
  const CHIP='rgba(238,205,138,.14)';
  const EDGE='rgba(255,236,190,.66)';
  const SEAM='rgba(232,196,120,.38)';
  const RIDGE_HI='rgba(255,250,236,.8)';
  const GUARD='rgba(255,232,178,.5)';
  const CORNERS=[
    {x:0,    y:0,    hx:1,  vy:1,  delay:'0.00s'},
    {x:1600, y:0,    hx:-1, vy:1,  delay:'0.06s'},
    {x:0,    y:900,  hx:1,  vy:-1, delay:'0.12s'},
    {x:1600, y:900,  hx:-1, vy:-1, delay:'0.18s'}
  ];
  const map=(c,u,v)=>[c.x+c.hx*u, c.y+c.vy*v];
  const ptsStr=ps=>ps.map(p=>p[0].toFixed(1)+','+p[1].toFixed(1)).join(' ');
  let html='';
  CORNERS.forEach(c=>{
    const r=Math.random;
    const k=0.92+r()*0.16; // 整副甲片尺寸微扰，避免四角完全雷同
    const poly=(pts,fill,stroke,sw)=>{
      const ps=pts.map(([u,v])=>map(c,u*k,v*k));
      html+=`<polygon class="shard" style="transition-delay:${c.delay}s" points="${ptsStr(ps)}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" stroke-linejoin="round"/>`;
    };
    const ridge=(a,b,color,sw=1)=>{
      const A=map(c,a[0]*k,a[1]*k), B=map(c,b[0]*k,b[1]*k);
      html+=`<line class="shard-line" style="transition-delay:${c.delay}s" x1="${A[0].toFixed(1)}" y1="${A[1].toFixed(1)}" x2="${B[0].toFixed(1)}" y2="${B[1].toFixed(1)}" stroke="${color}" stroke-width="${sw}"/>`;
    };
    const dot=(u,v,rad)=>{
      const q=map(c,u*k,v*k);
      html+=`<circle class="shard" style="transition-delay:${c.delay}s" cx="${q[0].toFixed(1)}" cy="${q[1].toFixed(1)}" r="${rad}" fill="url(#starGlow)"/>`;
    };
    // 受光主面：亮金渐变折面
    poly([[0,0],[220,0],[185,80],[95,125]], FACE_LIGHT, EDGE, 1.3);
    // 背光主面：暗金折面
    poly([[0,0],[95,125],[0,75]], FACE_DARK, EDGE, 1.1);
    // 受光面内细分小三角切面
    const M=[120,45];
    poly([[220,0],[185,80],M], 'rgba(255,224,150,.12)', SEAM, .9);
    // 上翻边：侧面暗金折面
    poly([[220,0],[270,0],[185,80]], FACE_SIDE, GUARD, 1);
    // 侧翻边：侧面暗金折面
    poly([[0,75],[0,120],[95,125]], FACE_SIDE, GUARD, 1);
    // 下延副甲：叠压在侧边翻边之下
    poly([[0,120],[95,125],[55,180],[0,150]], FACE_DARK, GUARD, 1);
    // 上护边：贴顶边拉长到边中段的切面
    poly([[270,0],[420,0],[185,80]], FACE_GUARD, GUARD, .9);
    // 侧护边：贴左边拉长到边中段的切面
    poly([[0,120],[0,300],[95,125]], FACE_GUARD, GUARD, .9);
    // 主脊高光棱线
    ridge([0,0],[95,125], RIDGE_HI, 1.1);
    // 分面暗缝棱线
    ridge([220,0],[95,125], SEAM, .9);
    ridge([185,80],[95,125], SEAM, .9);
    ridge([185,80],M, SEAM, .8);
    ridge([220,0],M, SEAM, .8);
    // 护边斜拉棱线：从甲片内点拉到边中段端点
    ridge([185,80],[420,0], GUARD, 1.1);
    ridge([95,125],[0,300], GUARD, 1.1);
    // 外凸点光泽亮点
    dot(185,80, 2.2);
    // 虚线小三角轮廓
    {
      const q=map(c,150*k,95*k); const s=14+r()*10;
      const dash=[[q[0],q[1]-s],[q[0]+s*1.1,q[1]+s*.7],[q[0]-s*.8,q[1]+s*.5],[q[0],q[1]-s]];
      html+=`<polyline class="shard-line" style="transition-delay:${c.delay}s" points="${ptsStr(dash)}" fill="none" stroke="rgba(255,232,178,.4)" stroke-width="1" stroke-dasharray="3 3" stroke-linejoin="round"/>`;
    }
    // 沿上边裂片：护边外缘排小三角锯齿
    const nTop=3+Math.floor(r()*2);
    for(let i=0;i<nTop;i++){
      const u=430+i*26+r()*10, v=6+r()*10, s=10+r()*8;
      poly([[u,v-s],[u+s*1.1,v+s*.7],[u-s*.6,v+s*.5]], CHIP, 'rgba(255,232,178,.34)', 1);
    }
    // 沿左边裂片
    const nSide=2+Math.floor(r()*2);
    for(let i=0;i<nSide;i++){
      const u=6+r()*10, v=310+i*24+r()*10, s=9+r()*8;
      poly([[u-s,v],[u+s*.7,v+s*1.1],[u+s*.5,v-s*.6]], CHIP, 'rgba(255,232,178,.34)', 1);
    }
  });
  return html;
}
function buildShards(){
  const g=$('#shardGroup'); if(!g) return;
  g.innerHTML=buildShardHtml();
}

// 二十八宿简化主星坐标（归一化单元，x 横 / y 纵向下为正），分组：东·北·西·南
const MANSIONS=[
  // 东方青龙七宿
  [[-2,-3],[2,-3],[-1,0],[1,0],[-1,3],[1,3]],            // 角
  [[-3,0],[0,-1],[3,0],[5,1]],                            // 亢
  [[-3,0],[0,-2],[3,0],[0,3]],                            // 氐
  [[-2,-2],[2,-2],[2,2],[-2,2]],                          // 房
  [[-1,-4],[0,0],[1,4]],                                  // 心
  [[0,0],[2,1],[4,2],[6,3],[7,5],[5,6],[3,5]],            // 尾
  [[-2,-2],[2,-2],[3,2],[-1,2]],                          // 箕
  // 北方玄武七宿
  [[-2,-2],[2,-2],[3,1],[1,3],[-1,2],[-2,0]],            // 斗
  [[-3,-1],[-1,0],[1,1],[3,0],[4,-2],[2,-3]],            // 牛
  [[-2,0],[0,-1],[2,0],[3,1]],                            // 女
  [[-1,-2],[0,1],[1,3]],                                  // 虚
  [[-2,0],[0,-2],[2,0]],                                  // 危
  [[-2,0],[2,0]],                                         // 室
  [[-1,-1],[1,1]],                                        // 壁
  // 西方白虎七宿
  [[-3,-2],[0,-3],[3,-2],[4,0],[2,2],[-1,2]],            // 奎
  [[-2,0],[0,-1],[2,0]],                                  // 娄
  [[-1,-1],[0,1],[1,-1]],                                 // 胃
  [[-1.5,-1],[0,-1.5],[1.5,-1],[-1.5,1],[0,1.5],[1.5,1]], // 昴
  [[-2,-2],[0,-1],[2,0],[3,2],[0,1],[-2,2]],              // 毕
  [[-1,0],[0,-1],[1,0]],                                  // 觜
  [[-3,-3],[3,-3],[-1,0],[0,0],[1,0],[-2,4],[2,4]],      // 参
  // 南方朱雀七宿
  [[-2,-2],[2,-2],[-2,0],[2,0],[-2,2],[2,2]],             // 井
  [[-2,-1],[2,-1],[2,1],[-2,1]],                          // 鬼
  [[-2,-2],[0,-1],[2,0],[3,2],[1,3],[-1,2]],            // 柳
  [[-1,-3],[0,-1],[1,-2],[0,0],[1,2],[0,3],[-1,1]],       // 星
  [[-2,-1],[0,-2],[2,-1],[3,1],[1,2],[-1,1]],             // 张
  [[-3,0],[-1,-1],[1,0],[3,-1],[2,1],[0,1]],              // 翼
  [[-2,-1],[2,-1],[3,1],[-1,1]]                           // 轸
];
// 黄道十二宫简化主星坐标（归一化单元）
const ZODIAC=[
  [[-3,0],[-1,-2],[1,-1],[3,0],[2,2]],                    // 白羊
  [[-2,-1],[0,-2],[2,-1],[3,1],[0,2],[-3,1]],            // 金牛
  [[-2,-2],[-2,2],[2,-2],[2,2],[0,0]],                   // 双子
  [[-3,0],[-1,-1],[1,0],[-1,1],[-3,2]],                  // 巨蟹
  [[-3,0],[-1,-1],[1,0],[3,1],[4,3],[2,2]],               // 狮子
  [[-2,-2],[0,-1],[2,0],[1,2],[-1,1]],                    // 室女
  [[-2,-1],[2,-1],[0,0],[-1,2],[1,2]],                   // 天秤
  [[-2,-2],[0,-1],[2,0],[3,2],[2,3],[1,1]],              // 天蝎
  [[-3,2],[-1,0],[1,-2],[3,-3],[0,0],[2,1]],              // 射手
  [[-2,-2],[0,-1],[2,0],[3,2],[1,1]],                     // 摩羯
  [[-2,-1],[0,-2],[2,-1],[1,1],[-1,2]],                  // 宝瓶
  [[-3,-1],[-1,0],[1,-1],[3,0],[3,2],[1,1],[-1,2]]        // 双鱼
];
const TEMPLATES=[...MANSIONS, ...ZODIAC];
function buildStarHtml(){
  let html='';
  const starDot=(x,y,r,bright)=>{
    const sp=r*(bright?2.8:2.1);
    const diag=sp*.5;
    const halo=r*(bright?4.4:3.6);
    const ring=r*1.7;
    return `<g class="star">
      <circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${halo.toFixed(1)}" fill="url(#starGlow)"/>
      <circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${ring.toFixed(1)}" fill="none" stroke="rgba(255,224,150,.5)" stroke-width=".8"/>
      <line x1="${(x-sp).toFixed(1)}" y1="${y.toFixed(1)}" x2="${(x+sp).toFixed(1)}" y2="${y.toFixed(1)}" stroke="rgba(255,236,190,.6)" stroke-width=".8"/>
      <line x1="${x.toFixed(1)}" y1="${(y-sp).toFixed(1)}" x2="${x.toFixed(1)}" y2="${(y+sp).toFixed(1)}" stroke="rgba(255,236,190,.6)" stroke-width=".8"/>
      <line x1="${(x-diag).toFixed(1)}" y1="${(y-diag).toFixed(1)}" x2="${(x+diag).toFixed(1)}" y2="${(y+diag).toFixed(1)}" stroke="rgba(255,236,190,.32)" stroke-width=".6"/>
      <line x1="${(x-diag).toFixed(1)}" y1="${(y+diag).toFixed(1)}" x2="${(x+diag).toFixed(1)}" y2="${(y-diag).toFixed(1)}" stroke="rgba(255,236,190,.32)" stroke-width=".6"/>
      <circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r.toFixed(1)}" fill="${bright?'rgba(255,250,235,1)':'rgba(255,226,150,.95)'}"/>
      <circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${(r*.45).toFixed(1)}" fill="rgba(255,255,255,.95)"/>
    </g>`;
  };
  const groups=7; // 每次固定 7 组不重复星宿
  const used=[], placed=[];
  for(let n=0;n<groups;n++){
    let t;
    do{ t=TEMPLATES[Math.floor(Math.random()*TEMPLATES.length)]; }while(used.includes(t));
    used.push(t);
    let cx, cy, tries=0;
    // 中央偏上椭圆禁区：避开壁纸人脸常见区域（viewBox 1600×900）
    const inFace=(x,y)=>{ const dx=(x-800)/320, dy=(y-350)/190; return dx*dx+dy*dy<1; };
    do{
      cx=120+Math.random()*1260; cy=120+Math.random()*460; tries++;
    }while((placed.some(p=>Math.hypot(p[0]-cx,p[1]-cy)<220) || inFace(cx,cy)) && tries<30);
    placed.push([cx,cy]);
    const s=26+Math.random()*12;
    const ang=(Math.random()*50-25)*Math.PI/180;
    const ca=Math.cos(ang), sa=Math.sin(ang);
    const pt=(px,py)=>[cx+s*(px*ca-py*sa), cy+s*(px*sa+py*ca)];
    const coords=t.map(q=>pt(q[0],q[1]));
    const linePts=coords.map(p=>p[0].toFixed(1)+','+p[1].toFixed(1)).join(' ');
    html+=`<polyline class="star-line" points="${linePts}" fill="none" stroke="rgba(255,214,130,.9)" stroke-width="1.3" stroke-dasharray="5 3"/>`;
    coords.forEach((p,idx)=>{ html+=starDot(p[0],p[1], idx===0?6.0:4.6, idx===0); });
  }
  return html;
}
function buildStars(){
  const g=$('#starGroup'); if(!g) return;
  g.innerHTML=buildStarHtml();
}

function initSunFeature(){
  const icon=$('#sunIcon'), menu=$('#sunMenu'), layer=$('#goldLayer');
  if(!icon||!menu||!layer) return;
  const delayInput=$('#sunDelay'), statusEl=$('#sunStatus'), toggle=$('#sunToggle');
  // 碎片/星宿 HTML 字符串缓存：隐藏态不挂 SVG 节点，释放帧只把缓存字符串插入空组
  let _shardHtml=buildShardHtml(), _starHtml=buildStarHtml();

  const END_KEY='sun_end', DELAY_KEY='sun_delay';
  let delayTimer=null, endTimer=null, loopTimer=null, primeTimer=null, unloadTimer=null;
  let armed=false, releasing=false;

  const savedDelay=parseInt(localStorage.getItem(DELAY_KEY)||'3',10);
  const savedEnd=localStorage.getItem(END_KEY)||'hold';
  if(delayInput) delayInput.value=isNaN(savedDelay)?3:savedDelay;
  $$('input[name=sunEnd]').forEach(r=>{ r.checked=(r.value===savedEnd); });

  const getDelay=()=>{ const v=parseInt(delayInput&&delayInput.value,10); return isNaN(v)||v<0?0:v; };
  const getEnd=()=>{ const r=$('input[name=sunEnd]:checked'); return r?r.value:'hold'; };

  function stopTimers(){ [delayTimer,endTimer,loopTimer,primeTimer,unloadTimer].forEach(t=>{ if(t) clearTimeout(t); }); delayTimer=endTimer=loopTimer=primeTimer=unloadTimer=null; }
  // 收起后空闲预生成下一轮碎片/星宿字符串：把几百个 SVG 节点的字符串拼接挪出释放帧，避免释放瞬间主线程长任务卡顿。
  function primeStars(){ if(primeTimer) clearTimeout(primeTimer); primeTimer=setTimeout(()=>{ _shardHtml=buildShardHtml(); _starHtml=buildStarHtml(); }, 180); }
  function retract(){
    layer.classList.remove('show'); icon.classList.remove('expanded'); document.body.classList.remove('sun-active');
    releasing=false; primeStars();
    // 覆盖 .5s 淡出过渡后卸载碎片节点，隐藏态零 SVG 开销；defs 渐变保留在 svg 内不动
    if(unloadTimer) clearTimeout(unloadTimer);
    unloadTimer=setTimeout(()=>{
      const sg=$('#shardGroup'), stg=$('#starGroup');
      if(sg) sg.innerHTML=''; if(stg) stg.innerHTML='';
    }, 600);
    if(window.__syncDeckState) window.__syncDeckState();
  }

  function paintStatus(){
    if(!toggle||!statusEl) return;
    if(!armed){
      toggle.textContent='开启'; toggle.classList.add('primary'); toggle.classList.remove('ghost');
      statusEl.textContent='未开启';
    } else {
      toggle.textContent='停止'; toggle.classList.add('primary'); toggle.classList.remove('ghost');
      const inLoop=getEnd()==='loop' && !releasing;
      statusEl.textContent=releasing?'镀层释放中…':(inLoop?'循环中…':'倒计时中…');
    }
  }

  function release(){
    releasing=true;
    // 空组才插入预生成缓存字符串；已有节点（未被卸载）不重复重建
    const sg=$('#shardGroup'), stg=$('#starGroup');
    if(sg && !sg.childNodes.length) sg.innerHTML=_shardHtml || (_shardHtml=buildShardHtml());
    if(stg && !stg.childNodes.length) stg.innerHTML=_starHtml || (_starHtml=buildStarHtml());
    layer.classList.add('show'); icon.classList.add('expanded'); document.body.classList.add('sun-active');
    replayBrandWipe();
    if(window.__syncDeckState) window.__syncDeckState();
    paintStatus();
    const sec=getDelay(), end=getEnd();
    if(end==='hold') return;
    const holdMs=Math.max(sec,1)*1000;
    endTimer=setTimeout(()=>{
      retract();
      if(end==='once-fade'){ disarm(); }
      else if(end==='loop'){ paintStatus(); loopTimer=setTimeout(release, Math.max(sec,1)*1000); }
    }, holdMs);
  }

  function disarm(){ armed=false; stopTimers(); retract(); paintStatus(); }

  function openMenu(x,y){
    menu.classList.add('show');
    const r=menu.getBoundingClientRect();
    let left=x, top=y;
    if(left+r.width>window.innerWidth-8) left=window.innerWidth-r.width-8;
    if(top+r.height>window.innerHeight-8) top=window.innerHeight-r.height-8;
    menu.style.left=Math.max(8,left)+'px'; menu.style.top=Math.max(8,top)+'px';
  }
  function closeMenu(){ menu.classList.remove('show'); }

  on(icon,'contextmenu',e=>{ e.preventDefault(); e.stopPropagation(); const b=icon.getBoundingClientRect(); openMenu(b.left, b.bottom+6); });
  on(document,'mousedown',e=>{ if(!e.target.closest('#sunMenu') && !e.target.closest('#sunIcon')) closeMenu(); });
  on(document,'keydown',e=>{ if(e.key==='Escape') closeMenu(); });

  if(delayInput) on(delayInput,'change',()=>localStorage.setItem(DELAY_KEY,String(getDelay())));
  $$('input[name=sunEnd]').forEach(r=>on(r,'change',()=>localStorage.setItem(END_KEY,r.value)));

  on(toggle,'click',e=>{
    e.stopPropagation();
    if(!armed){
      armed=true;
      paintStatus();
      delayTimer=setTimeout(release, Math.max(getDelay(),0)*1000);
    } else { disarm(); }
  });

  paintStatus();
}

// ==================== 桌面壳形态（Electron） ====================
function initShellFeature(){
  const inShell = !!(window.shellAPI && window.shellAPI.isShell);
  if(inShell) document.body.classList.add('in-shell');
  else document.body.classList.add('web-mode');

  // 后台降载：冻结壁纸视频与全部 CSS 动画，整窗隐藏 / 失焦时避免透明窗口持续重绘拖累桌面
  function pauseShellBg(){
    const vd=$('#wallpaperVideo');
    if(vd && !vd.classList.contains('hidden')){ vd.pause(); vd.dataset.pausedByShell='1'; }
    document.body.classList.add('bg-paused');
  }
  function resumeShellBg(){
    document.body.classList.remove('bg-paused');
    const vd=$('#wallpaperVideo');
    if(vd){
      vd.dataset.pausedByShell='';
      const kick=()=>{ if(vd && !vd.classList.contains('hidden') && vd.paused){ const p=vd.play(); if(p&&p.catch) p.catch(()=>{}); } };
      kick();
      // 元素刚从隐藏/暂停恢复时解码管线可能未就绪，play() 首帧被拒；延时复查补拉两次
      setTimeout(kick, 300); setTimeout(kick, 900);
    }
  }
  // 即时唤醒复查：非透视、未被壳主动暂停、已挂源的视频若处于 paused 立即补拉；
  // 供点击/面板开合等交互事件直接调用，不必等轮询周期。
  function wakeWall(){
    if(document.body.classList.contains('mode-transparent')) return;
    if(document.body.classList.contains('bg-paused')) return; // 被壳主动暂停（隐藏/失焦）时不抢核唤醒
    const vd=$('#wallpaperVideo');
    if(vd && !vd.classList.contains('hidden') && vd.dataset.currentUrl && vd.dataset.pausedByShell!=='1' && vd.paused){
      const p=vd.play(); if(p&&p.catch) p.catch(()=>{});
    }
  }
  window.__pauseShellBg=pauseShellBg; window.__resumeShellBg=resumeShellBg; window.__wakeWall=wakeWall;

  // ---- 浮层繁忙态降载：面板/详情/AI/网页/搜索/星盘菜单打开期间暂停自带壁纸解码，
  // 让出解码与渲染核给浮层；仅停视频（不冻结面板自身入场动画），全部关闭后自动恢复。
  function deckOpenNow(){
    // 仅真正的模态浮层（弹窗 / 网页 / AI 面板）打开时暂停自带壁纸解码；
    // 太阳镀层/星盘是纯上层 SVG 动画，不暂停底层壁纸，避免镀层保持态把壁纸冻帧。
    return anyModalOpen()
      || ($('#webviewPanel') && $('#webviewPanel').classList.contains('show'))
      || ($('#aiPanel') && $('#aiPanel').classList.contains('show'));
  }
  function pauseWallOnly(){
    const vd=$('#wallpaperVideo');
    if(vd && !vd.classList.contains('hidden') && vd.dataset.currentUrl){ vd.pause(); vd.dataset.pausedByShell='1'; }
  }
  function syncDeckState(){
    const open=deckOpenNow();
    document.body.classList.toggle('floating-open', open);
    if(open){ document.body.classList.remove('bg-paused'); pauseWallOnly(); }
    else{
      const vd=$('#wallpaperVideo'); if(vd) vd.dataset.pausedByShell='';
      if(!document.body.classList.contains('mode-transparent')) resumeShellBg();
    }
  }
  window.__syncDeckState=syncDeckState;
  // 临时禁用自动监听：二分排查 renderer 暴涨；浮层开合仍由 openModal/closeModal 手动同步
  // try{
  //   const mo=new MutationObserver(()=>{ try{ syncDeckState(); }catch(e){} });
  //   mo.observe(document.body,{subtree:true,attributes:true,attributeFilter:['class']});
  // }catch(e){}

  // 隐藏图标：隐藏左右 Dock（分类栏）、顶栏按钮、主区卡片与搜索栏，仅保留左上七星；
  // 菜单按钮与左键七星共用同一状态，隐藏后左键七星即可唤回。
  const hideIcons=$('#hideIconsToggle');
  const syncIcons=()=>{ if(hideIcons) hideIcons.classList.toggle('on', document.body.classList.contains('icons-hidden')); };
  const toggleIcons=()=>{
    const wasHidden=document.body.classList.contains('icons-hidden');
    document.body.classList.toggle('icons-hidden');
    syncIcons();
    if(wasHidden && window.__wakeWall){
      // 由隐藏切回显示：错一帧唤醒被挂起的壁纸，避开显隐重排当帧，降低掉帧
      setTimeout(window.__wakeWall,120);
    }
  };
  window.__toggleIcons=toggleIcons;
  if(hideIcons){
    syncIcons();
    on(hideIcons,'click',()=>toggleIcons());
  }

  // 按壁纸平均亮度自动适配提亮：亮壁纸不提，暗壁纸适度提，上限 1.14，避免过曝
  function lumaToBrightness(l){
    if(!isFinite(l)||l<0) l=0; if(l>1) l=1;
    if(l>=0.62) return 1.00;
    const boost=Math.min(0.14, Math.max(0,0.62-l)*0.32);
    return +(1+boost).toFixed(3);
  }
  function applyWallBrightness(luma){
    const b=lumaToBrightness(luma);
    const vd=$('#wallpaperVideo'), im=$('#wallpaperImage');
    [vd,im].forEach(el=>{ if(el) el.style.filter=`brightness(${b})`; });
  }
  // 采样壁纸平均亮度，判定融合档位：dark 压暗相乘 / light 提亮滤色 / mid 中性；并按亮度动态适配提亮幅度
  function sampleFusion(){
    const classify=(luma)=>document.body.setAttribute('data-fusion', luma<0.38?'dark':luma>0.62?'light':'mid');
    const fallback=()=>{ document.body.setAttribute('data-fusion','mid'); applyWallBrightness(0.5); };
    try{
      const vd=$('#wallpaperVideo'), im=$('#wallpaperImage');
      if(vd && !vd.classList.contains('hidden') && vd.videoWidth>0){
        const c=document.createElement('canvas'); c.width=16; c.height=16;
        const x=c.getContext('2d'); x.drawImage(vd,0,0,16,16);
        const d=x.getImageData(0,0,16,16).data; let s=0,n=0;
        for(let i=0;i<d.length;i+=4){ s+=0.2126*d[i]+0.7152*d[i+1]+0.0722*d[i+2]; n++; }
        const luma=s/n/255; classify(luma); applyWallBrightness(luma); return;
      }
      const bg=im && getComputedStyle(im).backgroundImage;
      const m=bg && /url\(["']?(.*?)["']?\)/.exec(bg);
      if(m && m[1]){
        const img=new Image(); img.crossOrigin='anonymous';
        img.onload=()=>{ try{ const c=document.createElement('canvas'); c.width=16; c.height=16; const x=c.getContext('2d'); x.drawImage(img,0,0,16,16); const d=x.getImageData(0,0,16,16).data; let s=0,n=0; for(let i=0;i<d.length;i+=4){ s+=0.2126*d[i]+0.7152*d[i+1]+0.0722*d[i+2]; n++; } const luma=s/n/255; classify(luma); applyWallBrightness(luma); }catch(e){ fallback(); } };
        img.onerror=()=>fallback();
        img.src=m[1]; return;
      }
      fallback();
    }catch(e){ fallback(); }
  }
  window.__sampleFusion=sampleFusion;

  // 背景模式三档：
  // independent 独立：自带壁纸底板铺满 + 控件原生底板，自成一套不透下层；
  // blend 融合：保留自带壁纸透出，控件纯浮层按壁纸亮度 multiply/screen 滤色融合（画中画观感）；
  // transparent 透视：隐藏自带壁纸/遮罩，背景全透直接透出下层 Wallpaper Engine。
  const MODE_KEY='shell_bg_mode';
  const modeIndBtn=$('#modeIndependent'), modeBlendBtn=$('#modeBlend'), modeTransBtn=$('#modeTransparent');
  const applyBgMode=(mode)=>{
    const isTrans = mode==='transparent';
    const isBlend = mode==='blend';
    document.body.classList.toggle('mode-independent', mode==='independent');
    document.body.classList.toggle('mode-blend', isBlend);
    document.body.classList.toggle('mode-transparent', isTrans);
    // 融合模式控件走透明浮层，叠在下层 WE 壁纸之上做融合观感
    document.body.classList.toggle('fusion', isBlend);
    document.body.removeAttribute('data-fusion');
    if(modeIndBtn) modeIndBtn.classList.toggle('on', mode==='independent');
    if(modeBlendBtn) modeBlendBtn.classList.toggle('on', isBlend);
    if(modeTransBtn) modeTransBtn.classList.toggle('on', isTrans);
    if(isTrans){ pauseShellBg(); }
    else {
      resumeShellBg();
      // 独立/融合模式都回填自带壁纸（切换阶段可能未挂 src）；仅融合模式按壁纸亮度采样档位
      applyWallpaper();
      if(isBlend && window.__sampleFusion) setTimeout(window.__sampleFusion,350);
    }
  };
  // 旧值迁移：早期 fusion 即现独立模式；无值默认融合
  let bgMode = localStorage.getItem(MODE_KEY);
  if(bgMode==='fusion' || bgMode==='') bgMode='independent';
  else if(!bgMode) bgMode='blend';
  if(!['independent','blend','transparent'].includes(bgMode)) bgMode='blend';
  // 浏览器环境无透明桌面与下层 WE：强制独立模式，隐藏融合/透视入口，避免透出浏览器底色
  if(!inShell){
    bgMode='independent';
    if(modeBlendBtn) modeBlendBtn.style.display='none';
    if(modeTransBtn) modeTransBtn.style.display='none';
  }
  applyBgMode(bgMode);
  api('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({shell_bg_mode:bgMode})}).catch(()=>{});
  const setMode=(m)=>{
    if(!inShell) m='independent'; // 浏览器环境仅独立模式可用
    bgMode=m; localStorage.setItem(MODE_KEY,m); applyBgMode(m);
    api('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({shell_bg_mode:m})}).catch(()=>{});
  };
  if(modeIndBtn) on(modeIndBtn,'click',()=>setMode('independent'));
  if(modeBlendBtn) on(modeBlendBtn,'click',()=>setMode('blend'));
  if(modeTransBtn) on(modeTransBtn,'click',()=>setMode('transparent'));

  // 兜底：混合模式下壁纸异步加载完成后，复查一次，避免被误冻结成首帧 / 动画停住
  setTimeout(()=>{
    if(document.body.classList.contains('mode-transparent')) return;
    resumeShellBg();
  },2000);
  // 周期采样壁纸进度：对比相邻 tick 的 currentTime 是否增长，区分“被暂停”与“解码停滞”。
  // 窗口置底/非前台时 Chromium 可能静默挂起媒体而不触发 pause 事件，onpause 自愈抓不到；
  // 这里用 currentTime 增量判断停滞，连续一个周期不前进则主动 play() 唤醒解码/渲染管线。
  let _lastWallT=-1, _stallCount=0, _lastStallWakeAt=0;
  setInterval(()=>{
    if(document.body.classList.contains('mode-transparent')){ _lastWallT=-1; return; }
    const vd=$('#wallpaperVideo');
    if(!vd || vd.classList.contains('hidden') || !vd.dataset.currentUrl){ _lastWallT=-1; return; }
    // 浮层打开 / 被壳主动暂停期间视频是被主动暂停，不判停滞、不抢核唤醒
    if(document.body.classList.contains('floating-open') || document.body.classList.contains('bg-paused')){ _lastWallT=vd.currentTime||0; _stallCount=0; return; }
    const t=vd.currentTime||0;
    if(_lastWallT>=0){
      const delta=t-_lastWallT;
      const wrapped=delta<-0.5; // loop 到末尾回绕到 0，属正常
      if(!wrapped && Math.abs(delta)<0.05){
        _stallCount++;
        // 缓冲尚未就绪时先等解码；两次强制唤醒间隔 5 秒，避免解码没跟上就反复 play 抢核叠加。
        if(_stallCount>=1 && vd.readyState>=2 && Date.now()-_lastStallWakeAt>=5000){
          _lastStallWakeAt=Date.now(); wakeWall();
        }
      } else { _stallCount=0; }
    }
    _lastWallT=t;
  },2000);

  // 隐藏到桌面（仅壳内可用；普通浏览器降级为无操作）
  const hideBtn=$('#shellHideBtn');
  const doHide=()=>{ pauseShellBg(); if(window.shellAPI&&window.shellAPI.hide) window.shellAPI.hide(); };
  if(inShell && hideBtn){
    hideBtn.style.display='';
    on(hideBtn,'click',e=>{ e.stopPropagation(); doHide(); });
  }

  // 窗口显隐事件：Electron 唤出 / 收起时同步降载与恢复
  if(inShell && window.shellAPI){
    if(window.shellAPI.onHidden) window.shellAPI.onHidden(pauseShellBg);
    if(window.shellAPI.onShown) window.shellAPI.onShown(resumeShellBg);
    // 全局组合键导航：主进程未聚焦也能触发；合成一条 keydown 派发，复用现有整套分派与门控，不重写动作。
    if(window.shellAPI.onGlobalNav) window.shellAPI.onGlobalNav((action)=>{
      if(!action) return;
      if(action==='toggle-icons'){ if(window.__toggleIcons) window.__toggleIcons(); return; }
      if(action==='clear-selection'){ clearSelection(); return; }
      if(focusedTextEntry()) return;  // 输入聚焦时不返回主界面/不导航，避免打断文本输入
      if(action==='back-main'){ backToMain(); return; }
      const key = action==='enter' ? 'Enter' : action;
      try{ document.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles:true, cancelable:true })); }catch(_){}
    });
    if(window.shellAPI.onOpenSettings) window.shellAPI.onOpenSettings(()=>{
      openModal('#settingsModal'); renderSettings();
      if(typeof paintSettingsInit==='function') paintSettingsInit();
    });
    document.addEventListener('visibilitychange',()=>{ if(document.hidden) pauseShellBg(); else resumeShellBg(); });
  }

  // ---- B 方案：透明 overlay 命中测试（空白穿透到下层，控件接收鼠标） ----
  if(inShell && window.shellAPI && window.shellAPI.setIgnoreMouse){
    // 命中控件时只唤醒壁纸，不主动抢前台焦点：避免点击把壳从底层抬到普通层前部、盖住下层 Dock。
    // 键盘焦点由按键链路按需获取；打开面板/唤起仍走 raiseShell 置顶。
    document.addEventListener('mousedown', (e) => {
      // 点左上七星：本次为整行显隐切换，不在 mousedown 当帧重启壁纸解码，避免与重排同帧叠加掉帧；
      // 是否需要唤醒交给 toggleIcons 按“重新显示”状态错帧处理。
      if(e.target && e.target.closest && e.target.closest('#sunIcon')) return;
      // 落在任务栏热区条带：按下前先把壳置为穿透，避免当次点击被不穿透壳窗截获
      if(isTaskbarZone(e.clientY)){ applyIgnore(true, true); return; }
      if(window.__wakeWall) window.__wakeWall();
    });
    const INTERACTIVE=[
      '.side-dock','.side-dock-right','.suspend-dock','.suspend-item','.topbar',
      '.webview-panel','.ai-panel','.modal-box','.modal',
      '.sun-menu','.ctx-menu','.math-sym-panel',
      '.search-results','.restore-widget','.user-tip','.hub-pop',
      '.hof-clock','.hof-wave','.hc-restore'
    ].join(',');
    const PASS_THROUGH=[
      'body','.wallpaper-container','.wallpaper-image','.wallpaper-video','.wallpaper-mask',
      '.main','.row-title','.gold-layer','.scroll-tip'
    ].join(',');

    let ignoring=false;            // 当前 OS 级是否处于穿透态
    let cursorReqPending=false;
    let cancelled=false;
    let lastFlipAt=0;
    const FLIP_COOLDOWN=450;       // 穿透态翻转冷却：边界抖动期内不反复横跳，避免高频 IPC/改样式
    let pendingNext=null;         // 冷却期挂起的目标穿透态，到期补翻，避免状态卡住
    let lastHitKey='';
    let lastMoveAt=0;
    const MOVE_THROTTLE=220;       // mousemove 命中节流：避免每帧 elementFromPoint 开销拖累桌面
    const CONFIRM_WIN=140;        // 边界确认窗：连续两次命中同一目标态才落位翻转，压制抖动横跳
    // 自动隐藏任务栏呼出热区高度（本机实测 Shell_TrayWnd=48px）：面板抬到顶层期间，把屏幕底部这条带
    // 判为穿透，让鼠标消息落到任务栏，避免铺满全屏的顶层壳窗挡住底边、呼不出自动隐藏任务栏。
    const TASKBAR_HOTZONE=48;
    let candidateKey='', candidateAt=0;

    function applyIgnore(next, force){
      if(ignoring===next && pendingNext===null) return;
      const now=Date.now();
      // force：任务栏热区等安全穿透区立即落位，不走冷却挂起，避免快速点击时穿透态滞后被壳窗截获
      if(!force && now-lastFlipAt<FLIP_COOLDOWN){ pendingNext=next; return; } // 冷却期挂起，到期补翻
      lastFlipAt=now;
      ignoring=next;
      pendingNext=null;
      // 切回穿透（指针落在空白区）时复位卡片选中，避免穿透态 mouseleave 丢失造成残留抬高
      if(next){ try{ clearSelection(); }catch(e){} }
      try{ window.shellAPI.setIgnoreMouse(next, next?{forward:true}:undefined); }catch(e){}
    }
    // 冷却到期补翻：冷却期内挂起的目标态在冷却结束后落位，避免边界抖动后穿透卡住
    const flipTimer=setInterval(()=>{
      if(pendingNext===null) return;
      if(Date.now()-lastFlipAt>=FLIP_COOLDOWN) applyIgnore(pendingNext);
    }, FLIP_COOLDOWN);
    // 底部任务栏热区条带（独立模式除外）：面板抬起与否都计入，任务栏弹出时该条带必须直达系统任务栏
    function isTaskbarZone(y){
      return typeof y==='number' && y>=0 && !document.body.classList.contains('mode-independent')
        && y>=window.innerHeight-TASKBAR_HOTZONE;
    }
    function hitTest(el, y){
      const independent = document.body.classList.contains('mode-independent');
      // 底部任务栏热区：强制立即穿透，跳过冷却与边界确认，避免快速点击时穿透态滞后、被不穿透壳窗截获
      if(isTaskbarZone(y)){
        if(lastHitKey!=='out'){ lastHitKey='out'; candidateKey=''; }
        applyIgnore(true, true);
        return;
      }
      // 桌面时钟（两块复刻钟 + ◷ 恢复钮）：进即收鼠标、出即穿透 —— 不走 140ms 边界确认/450ms 冷却，
      // 否则鼠标划过时钟立刻点/拖会被当穿透吞掉（表现为点不动、点一下消失后再也点不开）。
      const clockZone = !!(el && el.closest && el.closest('.hof-clock,.hof-wave,.hc-restore'));
      if(clockZone){
        lastHitKey='clock'; candidateKey='';
        applyIgnore(false, true);
        return;
      }
      if(lastHitKey==='clock' && ignoring===false){ lastHitKey='out'; applyIgnore(true, true); }
      let key;
      if(!el){ key='out'; }
      else if(el.closest(INTERACTIVE) || el.closest('.card') || el.closest('.carousel')){ key='in'; }
      else if(independent){ key='in'; } // 独立模式：底板不透下层，壳内其余区域都接收鼠标
      else if(el.closest(PASS_THROUGH)){ key='out'; } // 混合/透视：透明共同区域穿透到下层 WE
      else { key='out'; } // 混合/透视：未归类元素默认穿透，不判定进入七星
      if(key===lastHitKey){ candidateKey=''; return; } // 同类命中不重复触发切换
      // 边界确认：同一目标态在确认窗内被再次命中才落位，避免压线抖动导致穿透/接收反复横跳
      const now=Date.now();
      if(key===candidateKey && now-candidateAt>=CONFIRM_WIN){
        lastHitKey=key; candidateKey='';
        applyIgnore(key==='out');
      } else if(key!==candidateKey){
        candidateKey=key; candidateAt=now;
      }
    }
    function currentCursorHitTest(){
      if(typeof window.shellAPI.getCursorPos!=='function'||cursorReqPending) return;
      cursorReqPending=true;
      window.shellAPI.getCursorPos().then(pos=>{
        if(cancelled) return;
        if(pos&&typeof pos.x==='number'&&typeof pos.y==='number'&&
           pos.x>=0&&pos.y>=0&&pos.x<window.innerWidth&&pos.y<window.innerHeight){
          hitTest(document.elementFromPoint(pos.x,pos.y), pos.y);
        }else{ applyIgnore(true); }
      }).catch(()=>{ if(!cancelled) applyIgnore(true); })
        .finally(()=>{ cursorReqPending=false; });
    }

    // 挂载先做一次真实命中测试，避免首击被默认穿透吞掉
    currentCursorHitTest();

    function onMove(e){
      if(e.buttons!==0) return; // 拖拽/划条手势中不切换，避免打断手势
      // 任务栏热区条带绕过节流即时命中，保证指针一进入底部条带立刻穿透
      if(isTaskbarZone(e.clientY)){ hitTest(document.elementFromPoint(e.clientX,e.clientY), e.clientY); return; }
      const now=Date.now();
      if(now-lastMoveAt<MOVE_THROTTLE) return;
      lastMoveAt=now;
      hitTest(document.elementFromPoint(e.clientX,e.clientY), e.clientY);
    }
    function onUp(e){
      if(e.buttons!==0) return;
      hitTest(document.elementFromPoint(e.clientX,e.clientY), e.clientY);
    }

    // 兜底轮询：Windows 偶发漏掉 forward 过渡，忽略态下周期性重测（降频减少 IPC 与命中开销）
    const poll=setInterval(()=>{ if(!ignoring) return; currentCursorHitTest(); },1500);

    window.addEventListener('mousemove',onMove,{passive:true});
    window.addEventListener('mouseup',onUp,{passive:true});
    window.addEventListener('beforeunload',()=>{
      cancelled=true; clearInterval(poll); clearInterval(flipTimer);
      try{ window.shellAPI.setIgnoreMouse(false); }catch(e){}
    });
  }

  // 左上七星左键：隐藏 / 显示全部图标（右键仍为设置菜单）
  const icon=$('#sunIcon');
  if(icon){
    on(icon,'click',e=>{
      e.preventDefault(); e.stopPropagation();
      toggleIcons();
    });
  }
}

// ==================== 分类管理 ====================
const CAT_DEFS=[
  {id:'all', name:'全部', icon:'🏠'}, {id:'game', name:'游戏', icon:'🎮'},
  {id:'media', name:'影音', icon:'🎬'}, {id:'ai', name:'AI', icon:'🤖'},
  {id:'work', name:'工作', icon:'💼'}, {id:'social', name:'社交', icon:'💬'},
  {id:'other', name:'其他', icon:'📦'}
];
const CAT_RULES=[
  {id:'ai', re:/chatgpt|openai|\bgpt\b|claude|kimi|deepseek|豆包|文心|通义|qwen|gemini|copilot|智谱|chatglm|perplexity|\bpoe\b|月之暗面|通义千问|海螺|星火|讯飞|百川/i},
  {id:'social', re:/wechat|weixin|微信|qq|tencent|tim|钉钉|企业微信|飞书|slack|discord|telegram|whatsapp|陌陌|soul|探探|微博|贴吧/i},
  {id:'game', re:/steam|epic|wegame|游戏|game|launcher|登录器|启动器|鸣潮|wuthering|原神|genshin|崩坏|honkai|绝区零|zenless|王者|万象棋|英雄联盟|league of legends|lol\b|生化危机|resident evil|requiem|minecraft|我的世界|育碧|ubisoft|battle\.net|战网|csgo|cs2|dota|apex|pubg|永劫无间|nara|逆水寒|剑网3|ff14|最终幻想/i},
  {id:'media', re:/bilibili|哔哩|b站|抖音|douyin|网易云|qq音乐|音乐|music|视频|video|potplayer|vlc|爱奇艺|腾讯视频|优酷|芒果|快手|红果|mpv|foobar|spotify|netflix|youtube|油管|直播|虎牙|斗鱼|喜马拉雅|播客/i},
  {id:'work', re:/office|word|excel|powerpoint|wps|notion|obsidian|typora|vmware|virtualbox|ensp|会议室|roombox|zoom|腾讯会议|vscode|visual studio|pycharm|idea64|photoshop|after effects|premiere|xmind|processon|navicat|mobaxterm|xshell|putty|wireshark|postman|apifox|git|svn/i},
  {id:'other', re:/chrome|msedge|firefox|brave|opera|vivaldi|safari|浏览器|360se|qqbrowser|sogou|edge|store|商店|app store|微软商店|vpn|clash|v2ray|shadowsocks|下载|迅雷|idm|网盘|百度网盘|阿里云盘/i}
];
function categorize(app){
  if(app.category && CAT_DEFS.find(c=>c.id===app.category)) return app.category;
  const s=((app.name||'')+' '+(app.path||'')).toLowerCase();
  for(const r of CAT_RULES){ if(r.re.test(s)) return r.id; }
  return 'other';
}
function catDef(id){ return CAT_DEFS.find(c=>c.id===id); }
function visibleApps(){
  if(!DATA || !DATA.apps) return [];
  // 主界面卡片只显示普通应用；合集条目归合集、办公软件归办公区，互不扎堆
  const apps=DATA.apps.filter(a=>!a.hub && !a.zone);
  if(currentCategory==='all') return apps;
  return apps.filter(a=>categorize(a)===currentCategory);
}

// ==================== AI 面板 ====================
const AI_SITES=[
  {id:'chatgpt', name:'ChatGPT', url:'https://chatgpt.com/'}, {id:'claude', name:'Claude', url:'https://claude.ai/'},
  {id:'deepseek', name:'DeepSeek', url:'https://chat.deepseek.com/'}, {id:'kimi', name:'Kimi', url:'https://kimi.moonshot.cn/'},
  {id:'doubao', name:'豆包', url:'https://www.doubao.com/chat/'}, {id:'tongyi', name:'通义千问', url:'https://www.tongyi.com/qianwen/'},
  {id:'yiyan', name:'文心一言', url:'https://yiyan.baidu.com/'}, {id:'chatglm', name:'智谱清言', url:'https://chatglm.cn/'},
  {id:'gemini', name:'Gemini', url:'https://gemini.google.com/'}, {id:'perplexity', name:'Perplexity', url:'https://www.perplexity.ai/'}
];
function aiSiteList(){
  const list=AI_SITES.slice();
  (DATA&&DATA.apps||[]).forEach(a=>{ if(categorize(a)==='ai' && /^https?:\/\//i.test(a.path||'')) list.push({id:'app-'+a.id, name:a.name, url:a.path}); });
  return list;
}
function openAiPanel(){
  $('#aiPanel').classList.add('show'); raiseShell(); if(window.__syncDeckState) window.__syncDeckState();
  const list=aiSiteList();
  if(!aiCurrent||!list.find(s=>s.id===aiCurrent)) aiCurrent=list.length?list[0].id:null;
  renderAiTabs(); if(aiCurrent) selectAiSite(aiCurrent,true);
}
function closeAiPanel(){
  // 关闭即卸载内嵌站点：iframe 置 about:blank 释放页面与解码缓冲；重开时 openAiPanel 按当前站点重新装载
  const f=$('#aiFrame');
  if(f && f.src && !/about:blank/i.test(f.src)){ try{ f.src='about:blank'; }catch(_){} }
  $('#aiPanel').classList.remove('show'); lowerShell(); if(window.__syncDeckState) window.__syncDeckState();
}
function renderAiTabs(){
  const box=$('#aiTabs'); if(!box) return; box.innerHTML='';
  aiSiteList().forEach(s=>{
    const b=document.createElement('button'); b.type='button'; b.className='ai-tab'+(s.id===aiCurrent?' active':''); b.dataset.id=s.id; b.textContent=s.name; b.title=s.url;
    on(b, 'click', ()=>{ soundClick(); selectAiSite(s.id); });
    box.appendChild(b);
  });
}
function selectAiSite(id,force){
  const s=aiSiteList().find(x=>x.id===id); if(!s) return;
  const changed = id!==aiCurrent || force; aiCurrent=id;
  $$('#aiTabs .ai-tab').forEach(x=>x.classList.toggle('active',x.dataset.id===id));
  if(changed && $('#aiFrame')) $('#aiFrame').src=s.url;
}

// ==================== 壁纸管理 ====================
function wallGroupIds(w){ const a=w&&w.group_ids; if(Array.isArray(a)) return a.map(String).filter(Boolean); const g=(w&&w.group_id)||''; return g?[g]:[]; }
function singlePool(){ return (DATA&&DATA.wallpapers)||[]; }
function groupPool(g){ return (DATA&&DATA.wallpapers||[]).filter(w=>wallGroupIds(w).includes(g)); }
function groupNameOf(id){ const g=(DATA&&DATA.wallpaper_groups||[]).find(x=>x.id===id); return g?g.name:''; }
function getWallpaperInterval(){ const s=(DATA&&DATA.settings)||{}; const m=s.wallpaper_mode||'single'; if(m==='group'){ const g=(DATA.wallpaper_groups||[]).find(g=>g.id===s.active_group_id); return g?Number(g.interval)||0:0; } return 0; }
function applyWallpaper(){
  // DATA 尚未就绪时不改动已有壁纸，避免早期空数据把已挂的视频清成空白
  if(!DATA) return;
  // 仅透视模式隐藏自带壁纸、跳过解码；独立/融合模式都加载七星自带壁纸作为背景。
  if(document.body.classList.contains('mode-transparent')) return;
  const s=(DATA&&DATA.settings)||{};
  let item=null;
  const m=s.wallpaper_mode||'single';
  if(m==='single'){
    const pool=singlePool(); const def=s.default_wallpaper||'';
    if(def) item=pool.find(w=>w.id===def)||null; if(!item) item=pool[0]||null;
  } else {
    const pool=groupPool(s.active_group_id||'');
    if(pool.length) item=pool[wallIndex%pool.length];
  }
  const im=$('#wallpaperImage'),vd=$('#wallpaperVideo');
  if(!im || !vd) return;
  if(item){
    const isV=/\.(mp4|webm)(\?|$)/i.test(item.url);
    if(isV){
      im.style.opacity='0'; vd.classList.remove('hidden'); vd.dataset.pausedByShell='';
      if(vd.dataset.currentUrl!==item.url){
        vd.dataset.currentUrl=item.url; vd.src=wallSrc(item.url); vd.style.opacity='0';
        const soundOn = localStorage.getItem('wall_sound') === '1';
        vd.muted = !soundOn; vd.volume = (localStorage.getItem('wall_volume') || 50) / 100;
        vd.playbackRate = wallRateOf(item, m==='group'?'group':'single');
        const kick=()=>{ const p=vd.play(); if(p&&p.catch){ p.catch(()=>{ if(!vd.muted){ vd.muted=true; vd.play().catch(()=>{}); } }); } };
        // 元数据就绪即播放并显形，避免大视频卡在 canplay 之前一直透明
        vd.onloadedmetadata=()=>{ vd.playbackRate=wallRateOf(item, m==='group'?'group':'single'); kick(); vd.style.opacity='1'; };
        vd.oncanplay=()=>{ vd.playbackRate=wallRateOf(item, m==='group'?'group':'single'); kick(); vd.style.opacity='1'; };
        // playing 兜底：前两个事件被浏览器节流/漏掉时，一旦真正起播就显形
        vd.onplaying=()=>{ vd.style.opacity='1'; };
        // 意外暂停自愈：非透视、未隐藏、且不是壳主动暂停时，被浏览器/降载暂停则自动续播
        vd.onpause=()=>{
          if(document.body.classList.contains('mode-transparent')) return;
          if(vd.classList.contains('hidden')||vd.dataset.pausedByShell==='1') return;
          if(!vd.dataset.currentUrl) return;
          const p=vd.play();
          if(p&&p.catch) p.catch(()=>{ setTimeout(()=>{ if(!vd.classList.contains('hidden') && vd.dataset.currentUrl){ vd.play().catch(()=>{}); } },500); });
        };
        vd.onerror=()=>{ try{ console.warn('[wallpaper] video error', vd.error&&vd.error.code, item.url); }catch(e){} };
      } else { vd.play().catch(()=>{}); vd.style.opacity='1'; }
    } else {
      vd.style.opacity='0'; vd.classList.add('hidden'); vd.pause(); vd.dataset.currentUrl='';
      const disp=item.cover||item.url;
      im.style.backgroundImage=`url("${wallSrc(disp)}")`; im.style.opacity='1';
    }
  } else {
    im.style.opacity='1'; im.style.backgroundImage='';
    vd.style.opacity='0'; vd.classList.add('hidden'); vd.pause(); vd.dataset.currentUrl='';
  }
  // 壁纸切换后按新壁纸平均亮度重新分档并适配提亮幅度（视频等帧就绪后再采样）
  if(window.__sampleFusion){
    setTimeout(window.__sampleFusion, 350);
  }
}
let _rotKey='';
function startWallpaperRotation(){
  const m=(DATA.settings&&DATA.settings.wallpaper_mode)||'single';
  const gid=(DATA.settings&&DATA.settings.active_group_id)||'';
  const def=(DATA.settings&&DATA.settings.default_wallpaper)||'';
  const iv=getWallpaperInterval();
  // key 纳入默认壁纸 id：单张模式换图后 def 变化也要触发回填，否则背景停留在上一张
  const key=m+'|'+gid+'|'+iv+'|'+def;
  const same=_rotKey===key;
  // 仅当轮播模式 / 分组 / 间隔真正变化时才重置轮播位置并回填壁纸；
  // 无关刷新（改应用、改设置项）不再把轮播跳回第一张、不重建视频源，避免无谓解码重挂。
  if(!same){ clearInterval(wallTimer); wallTimer=null; wallIndex=0; applyWallpaper(); _rotKey=key; }
  if(m!=='group') return;
  const pool=groupPool(gid);
  if(pool.length<=1||iv<=0) return;
  if(same && wallTimer) return;
  wallTimer=setInterval(()=>{
    const p=groupPool((DATA.settings&&DATA.settings.active_group_id)||'');
    if(p.length<=1) return; wallIndex=(wallIndex+1)%p.length; applyWallpaper();
  },iv*1000);
}

// ==================== 核心渲染 ====================
// ============ 封面 / 头像：点击放大 + 下载 + 历史空间 ============
let _previewUrl = '', _previewName = '';
function assetBaseName(url){
  const raw = String(url || '').split('/').pop() || '';
  try { return decodeURIComponent(raw); } catch(e) { return raw; }
}
// 去掉文件名末尾扩展名，保留主干（改名输入框默认值用，后缀由后端保留）。
function stripExt(name){
  return String(name || '').replace(/\.[^.]+$/, '');
}
function openImagePreview(url, name){
  if(!url) return;
  _previewUrl = url;
  _previewName = name || assetBaseName(url) || '图片';
  const img = $('#imgPreviewImg'); if(img) img.src = url;
  const nm = $('#imgPreviewName'); if(nm) nm.textContent = _previewName;
  openModal('#imgPreviewModal');
}
function downloadAsset(url, name){
  if(!url) return;
  const a = document.createElement('a');
  a.href = '/api/download?url=' + encodeURIComponent(url) + (name ? ('&name=' + encodeURIComponent(name)) : '');
  if(name) a.download = name;
  a.rel = 'noopener';
  document.body.appendChild(a); a.click(); a.remove();
}
function assetHistory(kind){
  const h = (DATA && DATA.asset_history) || {};
  return Array.isArray(h[kind]) ? h[kind] : [];
}

// ============ 整理图片：重复扫描 + 清理 ============
const KIND_NAME={wallpaper:'壁纸',avatar:'头像',cover:'封面',audio:'音频',other:'其他'};
let dedupKind='';
async function loadDupUrls(){
  try{
    const r=await api('/api/uploads/duplicates',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
    DUP_URLS=new Set();
    if(r&&r.ok) r.groups.forEach(g=>g.dups.forEach(d=>DUP_URLS.add(d.url)));
  }catch(e){}
}
async function openDedupModal(kind){
  dedupKind=kind||'';
  const sum = $('#dedupSummary'), list = $('#dedupList');
  if(sum) sum.textContent = '正在扫描上传目录…';
  if(list) list.innerHTML = '';
  openModal('#dedupModal');
  const body=dedupKind?JSON.stringify({kind:dedupKind}):'{}';
  const r = await api('/api/uploads/duplicates', {method:'POST', headers:{'Content-Type':'application/json'}, body:body});
  if(!r.ok){ if(sum) sum.textContent = r.message || '扫描失败'; return; }
  const waste = (r.total_waste / 1048576).toFixed(2);
  const scopeName=dedupKind?(KIND_NAME[dedupKind]||'该类'):'全部';
  if(sum) sum.textContent = r.groups.length
    ? `发现 ${r.groups.length} 组${scopeName}重复，共 ${r.dup_count} 个冗余文件，可释放约 ${waste} MB。清理时先移入 backup\\duplicates，可恢复。`
    : `${scopeName}目录没有发现重复文件。`;
  const runBtn = $('#dedupRun'); if(runBtn) runBtn.disabled = !r.groups.length;
  if(!list) return;
  if(!r.groups.length){ list.innerHTML = '<div class="dedup-empty">很干净，没有重复文件。</div>'; return; }
  const byKind={};
  r.groups.forEach(g=>{ (byKind[g.kind||'other']=byKind[g.kind||'other']||[]).push(g); });
  Object.keys(byKind).forEach(k=>{
    const sec=document.createElement('div'); sec.className='dedup-section';
    sec.innerHTML=`<div class="dedup-section-title">${KIND_NAME[k]||k}</div>`;
    byKind[k].forEach(g=>{
      const el=document.createElement('div'); el.className='dedup-group';
      const dupLines=g.dups.map(d=>`<div class="dedup-dup">🗑 <span>${escapeHtml(d.rel)}</span><span class="dedup-item-note">${(d.size/1048576).toFixed(2)} MB${d.referenced?' · 曾被引用，将自动改指向保留文件':''}</span></div>`).join('');
      el.innerHTML=`<div class="dedup-group-head"><span>同一文件 ${(g.size/1048576).toFixed(2)} MB × ${g.dups.length+1}</span><span class="dedup-size">可省 ${(g.waste/1048576).toFixed(2)} MB</span></div><div class="dedup-keep">✔ 保留 ${escapeHtml(g.keep_name)}</div>${dupLines}`;
      sec.appendChild(el);
    });
    list.appendChild(sec);
  });
}

async function refresh(){
  DATA=await api('/api/state');
  if(!DATA||DATA.ok===false){ await new Promise(r=>setTimeout(r,1000)); DATA=await api('/api/state'); }
  if(!DATA||DATA.ok===false){ // 启动期后端可能尚未就绪：定时重试直到取到数据，避免界面一直晾空；不弹误导性失败提示
    setTimeout(()=>{ refresh(); }, 1500); return; }
  if(!DATA.notes) DATA.notes=[];
  if(!DATA.bookmarks) DATA.bookmarks=[];
  renderProfile(); renderDock(); renderRowTitle(); renderApps(); renderMenu(); renderSettings(); renderRightDock(); applySelection(); startWallpaperRotation();
  renderBrandAnim();
  // REPKG-GUI 程序未打包就位时，隐藏对应入口，避免点了报“未找到”
  const repkgOk = !!DATA.repkg_gui;
  ['#openRepkgGuiBtn1','#openRepkgGuiBtn2'].forEach(s=>{ const b=$(s); if(b) b.style.display = repkgOk ? '' : 'none'; });
  // 数据就绪后延迟复查：非透视且视频未隐藏时，若被停在暂停态则补播一次，避免首帧卡住不动
  setTimeout(()=>{
    if(document.body.classList.contains('mode-transparent')) return;
    const vd=$('#wallpaperVideo');
    if(vd && !vd.classList.contains('hidden') && vd.dataset.currentUrl && vd.paused){ vd.play().catch(()=>{}); }
  },600);
  syncOpenAppsHealth();
  checkApiRedDot();
  const ipRes = await api('/api/ip'); if(ipRes.ok && $('#localIpInput')) $('#localIpInput').value = `http://${ipRes.ip}:${location.port || 5000}`;
  loadDupUrls().then(()=>{ try{ renderSinglePanel(); renderGroupPanel(); if($('#avatarHistoryList')&&$('#avatarHistoryList').children.length) renderAvatarHistory(); }catch(_){} });
}
function renderProfile(){ const p=DATA.profile||{},nick=p.nickname||'玩家'; if($('#userNick')) $('#userNick').textContent=nick; const av=$('#userAvatar'); if(av){ if(p.avatar){ av.style.backgroundImage=`url("${p.avatar}")`; av.textContent=''; }else{ av.style.backgroundImage=''; av.textContent=nick.slice(0,1); } } if($('#userTipName')) $('#userTipName').textContent=nick; if($('#userTipSign')) $('#userTipSign').textContent=p.signature||'这个人很懒，什么都没有留下'; }
function renderDock(){
  const counts={}; (DATA.apps||[]).filter(a=>!a.hub && !a.zone).forEach(a=>{ const c=categorize(a); counts[c]=(counts[c]||0)+1; });
  const items=CAT_DEFS.filter(c=>{ if(c.id==='all'||c.id==='other') return true; if(c.id==='ai') return false; return !!counts[c.id]; });
  if(!items.find(c=>c.id===currentCategory)) currentCategory='all';
  const dock=$('#sideDock'); if(!dock) return; const scrollPos = dock.scrollTop;
  const frag=document.createDocumentFragment();
  items.forEach(c=>{
    const btn=document.createElement('button'); btn.type='button'; btn.className='dock-btn'+(c.id===currentCategory?' active':''); btn.dataset.cat=c.id;
    let suffix=''; if(c.id==='all') suffix=`（${(DATA.apps||[]).filter(a=>!a.hub && !a.zone).length}）`; else if(counts[c.id]) suffix=`（${counts[c.id]}）`;
    btn.title=c.name+suffix+(c.id==='ai'?' · 网页内打开':'');
    btn.innerHTML=`<span class="dock-icon">${c.icon}</span><span class="dock-label">${escapeHtml(c.name)}</span>`;
    on(btn, 'click', ()=>{ soundClick(); setCategory(c.id); }); frag.appendChild(btn);
  });
  dock.replaceChildren(...frag.childNodes);
  dock.scrollTop = scrollPos;
  const activeBtn = dock.querySelector('.dock-btn.active'); if(activeBtn) setTimeout(() => { activeBtn.scrollIntoView({block:'nearest',behavior:'smooth'}); }, 50);
}
function renderRowTitle(){ const c=catDef(currentCategory); const t=currentCategory==='all'?'全部应用':(c?c.name:'')+' · 应用'; const el=$('#rowTitleText')||$('#rowTitle'); if(el) el.textContent=t; }
function setCategory(id){ currentCategory=id; selection={row:'apps',index:0}; renderDock(); renderRowTitle(); renderApps(); applySelection(); if(id!=='ai') closeAiPanel(); }
function moveCategory(delta) {
  const counts={}; (DATA.apps||[]).filter(a=>!a.hub && !a.zone).forEach(a=>{ const c=categorize(a); counts[c]=(counts[c]||0)+1; });
  const items=CAT_DEFS.filter(c=>{ if(c.id==='all'||c.id==='other') return true; if(c.id==='ai') return false; return !!counts[c.id]; });
  let idx = items.findIndex(c=>c.id===currentCategory); if (idx === -1) idx = 0;
  idx = (idx + delta + items.length) % items.length; setCategory(items[idx].id); soundTick();
}
function renderApps(){
  const row=$('#appRow'); if(!row) return;
  const scrollX=row.scrollLeft;
  _selCardEl=null;
  const apps=visibleApps();
  const frag=document.createDocumentFragment();
  apps.forEach((app,i)=>{
    const card=document.createElement('button'); card.type='button'; card.className='card'; card.dataset.row='apps'; card.dataset.index=i;
    const bg=app.cover?` style="background-image:url('${app.cover}')"`:'';
    card.innerHTML=`<div class="card-cover"${bg}>${app.cover?'':escapeHtml((app.name||'?').slice(0,1))}</div><div class="card-label">${escapeHtml(app.name)}</div>`;
    on(card, 'mouseenter', ()=>{ if(selection.index!==i||selection.row!=='apps') soundTick(); selection={row:'apps',index:i}; applySelection({delayScroll:130}); });
    on(card, 'click', ()=>{ soundClick(); selection={row:'apps',index:i}; applySelection(); openAppDetail(app.id); });
    on(card, 'contextmenu', e=>{ e.preventDefault(); e.stopPropagation(); openCardCtxMenu(e, app); });
    frag.appendChild(card);
  });
  const addCard=document.createElement('button'); addCard.type='button'; addCard.className='card add-card'; addCard.dataset.row='apps'; addCard.dataset.index=apps.length;
  addCard.innerHTML=`<div class="plus">+</div><div class="card-label">添加应用</div>`;
  on(addCard, 'mouseenter', ()=>{ if(selection.index!==apps.length||selection.row!=='apps') soundTick(); selection={row:'apps',index:apps.length}; applySelection({delayScroll:130}); });
  on(addCard, 'click', ()=>{ soundClick(); selection={row:'apps',index:apps.length}; applySelection(); tempCoverUrl=''; pendingHub=null; if($('#addAppName')) $('#addAppName').value=''; if($('#addAppPath')) $('#addAppPath').value=''; if($('#addAppCover')) $('#addAppCover').value=''; const hint=$('#addAppCoverHint'); if(hint) hint.textContent='未选择封面'; openModal('#addAppModal'); });
  frag.appendChild(addCard);
  row.replaceChildren(...frag.childNodes);
  row.scrollLeft=scrollX;
}
function countIn(r){ return r==='apps' ? visibleApps().length+1 : 0; }
function applySelection(opts){
  const scroll = !(opts && opts.scroll===false);
  const delay = (opts && typeof opts.delayScroll==='number') ? opts.delayScroll : 0; // 悬停停留确认毫秒数：快速划过时不落地滚行，停住才居中
  const t=countIn(selection.row); if(t<=0) return;
  if(selection.index>=t) selection.index=t-1;
  const el = selection.index<0 ? null : document.querySelector(`.card[data-row="${selection.row}"][data-index="${selection.index}"]`);
  // 只清上一张选中卡，不再全量遍历整行；抬升/层级由 CSS .card.selected 负责
  if(el && el===_selCardEl) return; // 同一卡片已是当前选中，重复悬停不重复强制布局/居中滚动
  if(_selCardEl && _selCardEl!==el){ _selCardEl.classList.remove('selected'); _selCardEl.style.transform=''; _selCardEl.style.zIndex=''; }
  if(el){ el.classList.add('selected'); _selCardEl=el;
    if(scroll){ // 横向平滑居中：选中卡整行滑到中心（PS5 式）；只动横向 scrollLeft，不碰纵向，避免整页抖动
      const row=el.closest('.carousel');
      if(row){
        clearTimeout(row._centerT); // 新悬停打断上一个待落地的居中，避免连排卡片排队滚行拉扯
        const doCenter=()=>{
          if(_selCardEl!==el || !document.contains(el)) return; // 已切到别的卡或卡片被重建，放弃本次居中
          const rr=row.getBoundingClientRect(), r=el.getBoundingClientRect();
          const target=Math.max(0, row.scrollLeft+(r.left-rr.left)-(rr.width-r.width)/2);
          const wasScrolling=row.classList.contains('row-scrolling');
          if(!wasScrolling){ row.classList.add('row-scrolling'); } // 平滑滑动期间复用滚动态降级，压制过渡/底色/阴影逐帧重绘
          row.scrollTo({left:target, behavior:'smooth'});
          if(!wasScrolling){ clearTimeout(row._smoothT); row._smoothT=setTimeout(()=>row.classList.remove('row-scrolling'),260); }
        };
        if(delay>0){ row._centerT=setTimeout(doCenter, delay); } else { doCenter(); }
      }
    }
  } else { _selCardEl=null; }
}
// 退出选中模式：移除卡片选中抬层高亮；同步重置选中位置、清残留内联样式并失焦（鼠标划过/方向键移动会重新选中）
function clearSelection(){
  const _row=document.querySelector('.carousel'); if(_row) clearTimeout(_row._centerT); // 取消待落地的悬停居中，避免清除选中后行又被拽回去
  // 空跑早退：当前本就没有选中卡片时，不遍历整张卡片行，仅复位选中态与焦点
  if(!document.querySelector('.card.selected')){
    selection={row:'apps',index:-1};
    _selCardEl=null;
    const ae=document.activeElement; if(ae && ae.classList && ae.classList.contains('card')){ try{ ae.blur(); }catch(_){} }
    return;
  }
  if(_selCardEl && _selCardEl.classList.contains('selected')){
    _selCardEl.classList.remove('selected');
    _selCardEl.style.transform=''; _selCardEl.style.zIndex='';
  } else {
    const cards=$$('.card');
    cards.forEach(el=>{
      if(el.classList.contains('selected')){
        el.classList.remove('selected');
        el.style.transform=''; el.style.zIndex='';
      }
    });
  }
  _selCardEl=null;
  selection={row:'apps',index:-1};
  const ae=document.activeElement; if(ae && ae.classList && ae.classList.contains('card')){ try{ ae.blur(); }catch(_){} }
}
// 返回主界面：挂起网页 / 关闭 AI、备忘录、锚点与所有弹窗，再取消卡片选中并把壳降回底层
function backToMain(){
  closeRadialWheel();
  if($('#webviewPanel') && $('#webviewPanel').classList.contains('show')) suspendWebview();
  closeAiPanel();
  const notes=$('#notesModal'); if(notes && notes.classList.contains('show')){ suspendNote(); }
  const anchor=$('#anchorModal'); if(anchor && anchor.classList.contains('show')){ closeAnchorModal(true); }
  document.querySelectorAll('.modal.show').forEach(m=>closeModal(m));
  clearSelection();
  lowerShell();
  if(window.__syncDeckState) window.__syncDeckState();
}
// 读当前有效选中卡片下标：优先 DOM 上带 selected 的卡片（鼠标悬停/点击落点），回退到 state；二者漂移时以 DOM 为准
function currentCardIndex(){
  const sel=document.querySelector('.card.selected[data-row="apps"]');
  if(sel && sel.dataset.index!==undefined){ const n=parseInt(sel.dataset.index,10); if(!isNaN(n)) return n; }
  if(selection.row==='apps' && selection.index>=0) return selection.index;
  return -1;
}
function moveSelection(d){
  const t=countIn('apps'); if(t<=0) return;
  selection.row='apps';
  let cur=currentCardIndex();
  if(cur<0 || cur>=t){
    selection.index = d>0 ? 0 : t-1; // 无有效选中：直接锚定首卡 / 末位，首键不再跳过锚点
  } else {
    selection.index=(cur+d+t)%t;
  }
  applySelection(); soundTick();
}
// 通用键盘方向移动：在一组可点击元素间切换高亮，移动时播放与鼠标悬停相同的音效
const kbFocusIdx = {};
const kbArea = {};
function paintSettingsInit(){
  const m=$('#settingsModal'); if(!m||!m.classList.contains('show')) return;
  const topTabs=[...m.querySelectorAll('.tab')].filter(el=>el.getClientRects().length>0);
  const act=topTabs.findIndex(b=>b.classList.contains('active'));
  const onWall=act>=0 && topTabs[act].dataset.tab==='wallpaper';
  const soundRow=[...document.querySelectorAll('#tab-wallpaper .wall-sound-row')].filter(el=>el.offsetParent);
  const modeBtns=[...document.querySelectorAll('#tab-wallpaper .mode-btn')].filter(el=>el.offsetParent);
  const groups=[topTabs, soundRow, modeBtns].filter(g=>g.length);
  document.querySelectorAll('.kb-focus').forEach(el=>el.classList.remove('kb-focus'));
  const gi=onWall?groups.length-1:0;
  const list=groups[gi]; if(!list||!list.length) return;
  const ai=list.findIndex(b=>b.classList.contains('active'));
  kbFocusIdx['settings-grp']=gi;
  kbFocusIdx['settings']=ai>=0?ai:0;
  list.forEach((el,i)=>el.classList.toggle('kb-focus',i===kbFocusIdx['settings']));
}
function cardInFirstRow(card){
  const grid = card.closest('.site-card-grid') || card.closest('#softwareList');
  if(!grid) return true;
  const first = grid.querySelector('.site-card');
  return !!first && Math.abs(first.offsetTop - card.offsetTop) < 4;
}
function kbMove(list, key, scene){
  if(!list || !list.length) return;
  const first = kbFocusIdx[scene] === undefined;
  let idx = first ? 0 : kbFocusIdx[scene];
  const d = (key==='d'||key==='s') ? 1 : -1;
  idx = first ? 0 : (idx + d + list.length) % list.length;
  kbFocusIdx[scene] = idx;
  document.querySelectorAll('.kb-focus').forEach(el=>el.classList.remove('kb-focus'));
  list.forEach((el,i)=>el.classList.toggle('kb-focus', i===idx));
  if(list[idx].scrollIntoView) list[idx].scrollIntoView({block:'nearest',inline:'nearest'});
  soundTick();
}
// 网格卡片：A/D 同行左右，W/S 同列上下（按 offsetTop / offsetLeft 分组）
function gridMove(cards, key, scene){
  if(!cards || !cards.length) return;
  let idx = kbFocusIdx[scene]; if(idx===undefined) idx=0;
  const cur=cards[idx];
  const row=cards.filter(c=>Math.abs(c.offsetTop-cur.offsetTop)<4);
  const col=cards.filter(c=>Math.abs(c.offsetLeft-cur.offsetLeft)<4);
  let ni=idx;
  if(key==='a'||key==='d'){
    const ri=row.findIndex(c=>c===cur);
    const nr=(ri+(key==='d'?1:-1)+row.length)%row.length;
    ni=cards.indexOf(row[nr]);
  } else {
    const ci=col.findIndex(c=>c===cur);
    const nc=(ci+(key==='s'?1:-1)+col.length)%col.length;
    ni=cards.indexOf(col[nc]);
  }
  kbFocusIdx[scene]=ni;
  document.querySelectorAll('.kb-focus').forEach(el=>el.classList.remove('kb-focus'));
  cards.forEach((el,i)=>el.classList.toggle('kb-focus',i===ni));
  if(cards[ni].scrollIntoView) cards[ni].scrollIntoView({block:'nearest',inline:'nearest'});
  soundTick();
}
function activateCurrent(){ const el=document.querySelector(`.card[data-row="${selection.row}"][data-index="${selection.index}"]`); if(el) el.click(); }

function buildMenuRecRow(entry,i){
  const disp=webDisplayName(entry);
  const row=document.createElement('button'); row.type='button'; row.className='rec-item';
  const icon=document.createElement('span'); icon.className='rec-icon'; icon.style.background=REC_GRADIENTS[i%REC_GRADIENTS.length]; icon.textContent=disp.slice(0,1);
  const text=document.createElement('span'); text.className='rec-text';
  const nameRow=document.createElement('span'); nameRow.className='rec-name-row';
  const nameSpan=document.createElement('span'); nameSpan.className='rec-name'; nameSpan.textContent=disp;
  const ren=document.createElement('button'); ren.className='sc-rename'; ren.title='改名'; ren.textContent='✏️';
  on(ren,'click',e=>{ e.stopPropagation(); makeInlineRename(nameSpan, webDisplayName(entry), v=>commitWebRename(entry,v)); });
  nameRow.appendChild(nameSpan); nameRow.appendChild(ren); nameRow.appendChild(categoryButton(entry)); nameRow.appendChild(flagButtons('web',entry.url)); nameRow.appendChild(copyUrlBtn(entry.url));
  const desc=document.createElement('span'); desc.className='rec-desc'; desc.textContent=entry.desc||'';
  text.appendChild(nameRow); text.appendChild(desc);
  const arrow=document.createElement('span'); arrow.className='rec-arrow'; arrow.textContent='›';
  row.appendChild(icon); row.appendChild(text); row.appendChild(arrow);
  on(row,'click',()=>{ soundClick(); closeModal($('#menuModal')); openWebSearch(disp,entry.url); });
  return row;
}
function switchMenuTab(col){
  if(col!=='rec' && col!=='mine') col='rec';
  kbArea['menuCol']=col;
  kbArea['menuZone']='main';
  $$('#menuModal .menu-main-tab').forEach(b=>b.classList.toggle('active', b.dataset.mtab===col));
  $('#menuRecCol').classList.toggle('hidden', col!=='rec');
  $('#mineWebArea').classList.toggle('hidden', col!=='mine');
  delete kbFocusIdx['menu-rec']; delete kbFocusIdx['menu-mine']; delete kbFocusIdx['menu-sub'];
  document.querySelectorAll('.kb-focus').forEach(el=>el.classList.remove('kb-focus'));
  if(col==='mine') renderMineWeb();
  const first=document.querySelector(col==='rec'?'#recList .rec-item':'#mineWebList .rec-item');
  if(first){ first.classList.add('kb-focus'); kbFocusIdx['menu-'+col]=0; if(first.scrollIntoView) first.scrollIntoView({block:'nearest'}); }
}
function renderMenu(){
  const box=$('#recList'); if(!box) return; box.innerHTML='';
  const recEntries=(DATA.recommended||[]).map(rec=>({source:'rec',id:rec.id,name:rec.name,desc:rec.desc||'',url:rec.url}));
  renderCatTabs($('#recCatTabs'), recEntries);
  recEntries.filter(webCatMatch).forEach((entry,i)=>{ box.appendChild(buildMenuRecRow(entry,i)); });
  const mainTabs=$('#menuModal .menu-main-tabs'); if(mainTabs && !mainTabs.dataset.bound){ mainTabs.dataset.bound='1';
    on(mainTabs,'click',e=>{ const b=e.target.closest('.menu-main-tab'); if(!b) return; switchMenuTab(b.dataset.mtab); });
  }
  const addBm=$('#menuAddBookmark'); if(addBm && !addBm.dataset.bound){ addBm.dataset.bound='1'; on(addBm,'click',promptAddBookmark); }
  const batchBm=$('#menuBatchBookmark'); if(batchBm && !batchBm.dataset.bound){ batchBm.dataset.bound='1'; on(batchBm,'click',openBatchBookmark); }
  const batchWeb=$('#menuBatchWeb'); if(batchWeb && !batchWeb.dataset.bound){ batchWeb.dataset.bound='1'; on(batchWeb,'click',()=>{ batchToggle('web'); renderMineWeb(); }); }
  const mineSearch=$('#mineWebSearch'); if(mineSearch && !mineSearch.dataset.bound){ mineSearch.dataset.bound='1'; on(mineSearch,'input',renderMineWeb); }
  const tabs=$('#mineWebTabs'); if(tabs && !tabs.dataset.bound){ tabs.dataset.bound='1';
    on(tabs,'click',e=>{ const b=e.target.closest('.mine-tab'); if(!b) return; mineTab=b.dataset.mtab; $$('#mineWebTabs .mine-tab').forEach(t=>t.classList.toggle('active',t===b)); renderMineWeb(); });
  }
  renderMineWeb();
}
function renderMineWeb(){
  const box=$('#mineWebList'); if(!box) return; box.innerHTML=''; if(!BATCH.mode.web) clearBatchBar('web');
  renderCatTabs($('#mineCatTabs'), webEntries());
  const kw=($('#mineWebSearch')&&$('#mineWebSearch').value||'').toLowerCase().trim();
  let items=webEntries().filter(e=>{
    const f=getFlag('web',e.url);
    const isBm=e.source==='bm';
    if(mineTab==='like') return !!f.liked;
    if(mineTab==='star') return !!f.starred;
    if(!(isBm||f.liked||f.starred)) return false;
    if(!webCatMatch(e)) return false;
    return true;
  });
  if(kw) items=items.filter(e=>webDisplayName(e).toLowerCase().includes(kw)||e.url.toLowerCase().includes(kw));
  const mode=!!BATCH.mode.web;
  const bmItems=items.filter(e=>e.source==='bm');
  const allIds=bmItems.map(e=>e.id);
  if(mode) buildBatchBar('web', box, allIds, {barId:'webBatchBar', unit:'收藏', refresh:renderMineWeb, onDelete:async()=>{
    const ids=batchIds('web');
    for(const id of ids){ await api('/api/bookmarks/'+id,{method:'DELETE'}); }
    DATA.bookmarks=(DATA.bookmarks||[]).filter(x=>!ids.includes(x.id));
    BATCH.sel.web=new Set(); renderMineWeb();
  }});
  if(!items.length){ box.innerHTML='<div class="site-empty">还没有标记的网页，在推荐网页点 ❤️ 或 ⭐ 即可收录到这里。</div>'; return; }
  items.forEach(e=>{
    const opened=openApps.find(a=>a.id===e.id);
    const row=document.createElement('div'); row.className='rec-item'+(opened?' open':'')+(mode?' batch-item':'');
    const disp=webDisplayName(e);
    const icon=document.createElement('span'); icon.className='rec-icon'; icon.style.background='linear-gradient(135deg,#6366f1,#06b6d4)'; icon.textContent='🌐';
    const text=document.createElement('span'); text.className='rec-text';
    const nameRow=document.createElement('span'); nameRow.className='rec-name-row';
    const nameSpan=document.createElement('span'); nameSpan.className='rec-name'; nameSpan.textContent=disp;
    const ren=document.createElement('button'); ren.className='sc-rename'; ren.title='改名'; ren.textContent='✏️';
    on(ren,'click',ev=>{ ev.stopPropagation(); makeInlineRename(nameSpan, webDisplayName(e), v=>commitWebRename(e,v)); });
    nameRow.appendChild(nameSpan); nameRow.appendChild(ren); nameRow.appendChild(categoryButton(e)); nameRow.appendChild(flagButtons('web',e.url)); nameRow.appendChild(copyUrlBtn(e.url));
    const desc=document.createElement('span'); desc.className='rec-desc'; desc.title=e.url; desc.textContent=e.url;
    text.appendChild(nameRow); text.appendChild(desc);
    const acts=document.createElement('span'); acts.className='mine-actions';
    const openBtn=document.createElement('button'); openBtn.className='btn tiny primary'; openBtn.textContent='打开';
    const openE=()=>{ soundClick(); addOpenApp({id:e.id,name:disp,icon:'🌐',type:'url',url:e.url}); openWebview(e.url,disp,e.id); };
    on(openBtn,'click',ev=>{ ev.stopPropagation(); openE(); });
    acts.appendChild(openBtn);
    if(e.source==='bm'){
      const del=document.createElement('button'); del.className='btn tiny danger'; del.textContent='删除';
      if(mode) del.style.display='none';
      on(del,'click',async ev=>{ ev.stopPropagation(); confirmDialog('删除收藏','确定删除该收藏吗？', async ()=>{ await api('/api/bookmarks/'+e.id,{method:'DELETE'}); DATA.bookmarks=DATA.bookmarks.filter(x=>x.id!==e.id); renderMineWeb(); }); });
      acts.appendChild(del);
      if(mode) row.prepend(batchCheckbox('web',e.id));
    }
    row.appendChild(icon); row.appendChild(text); row.appendChild(acts);
    on(row,'click',()=>{
      if(mode){ if(e.source!=='bm') return; const cb=row.querySelector('.batch-check'); if(cb){ cb.checked=!cb.checked; cb.onchange(); } return; }
      if(opened){ activateOpenApp(e.id); return; } openE();
    });
    box.appendChild(row);
  });
}
function performSearch(q){ 
  const box=$('#searchResults'); if(!box) return; q=q.toLowerCase().trim(); 
  if(!q){ box.classList.remove('show'); return; } 
  const apps=(DATA.apps||[]).filter(a=>!a.hub && !a.zone && a.name.toLowerCase().includes(q));
  const recs=(DATA.recommended||[]).filter(r=>r.name.toLowerCase().includes(q)); 
  if(!apps.length&&!recs.length){ box.innerHTML=`<div class="search-item" style="cursor:default;color:var(--text-3);">未找到匹配项</div>`; box.classList.add('show'); return; } 
  let h=''; 
  apps.forEach(a=>{ h+=`<div class="search-item" onclick="openAppDetail('${a.id}');document.getElementById('searchResults').classList.remove('show');document.getElementById('searchInput').value='';"><span class="type-tag">应用</span><span>${escapeHtml(a.name)}</span></div>`; }); 
  recs.forEach(r=>{ 
    const idx = (DATA.recommended||[]).indexOf(r);
    h+=`<div class="search-item" onclick="openWebSearchIndex(${idx});document.getElementById('searchResults').classList.remove('show');document.getElementById('searchInput').value='';"><span class="type-tag" style="background:rgba(59,130,246,.16);color:var(--accent-soft);">推荐</span><span>${escapeHtml(r.name)}</span></div>`; 
  }); 
  box.innerHTML=h; box.classList.add('show'); 
}

// ==================== Webview 逻辑 (多标签) ====================
function normalizeWvInput(input){
  let s = (input || '').trim().replace(/^["'“”]|["'“”]$/g, ''); if(!s) return '';
  if(/^(https?|file|about|data|ftp):/i.test(s)) return s;
  if(/^[\w-]+(\.[\w-]+)+(:\d+)?([\/?#].*)?$/.test(s)) return 'https://' + s;
  if(/^localhost(:\d+)?([\/?#].*)?$/i.test(s)) return 'http://' + s;
  if(/^\d{1,3}(\.\d{1,3}){3}(:\d+)?([\/?#].*)?$/.test(s)) return 'http://' + s;
  return '';
}

// 关闭指定标签：移除其独立 iframe；若关的是当前页，切到剩余第一个；无剩余则整体关闭
function closeWvTab(wv) {
  if (!wv) return;
  if (wv.appId) removeOpenApp(wv.appId);
  detachWvFrame(wv);
  wvList = wvList.filter(x => x.id !== wv.id);
  if (activeWvId === wv.id) {
    if (wvList.length) {
      activeWvId = wvList[0].id;
      const w0 = wvList[0];
      const f0 = ensureWvFrame(w0);
      reloadIfBlank(f0, w0.url);
      showWvFrame(w0.id);
      if ($('#wvAddressInput')) $('#wvAddressInput').value = w0.url;
    } else { closeWebview(); return; }
  }
  renderWvTabs(); updateRestoreWidget();
}

function renderWvTabs() {
  const tabs = $('#wvTabs');
  if (!tabs) return;
  tabs.innerHTML = '';
  wvList.forEach(wv => {
    const btn = document.createElement('button');
    btn.className = 'btn tiny ' + (wv.id === activeWvId ? 'primary' : 'ghost');
    btn.textContent = wv.title || '新标签页';
    btn.style.maxWidth = '140px'; btn.style.overflow = 'hidden'; btn.style.textOverflow = 'ellipsis'; btn.style.whiteSpace = 'nowrap';
    btn.title = '左键切换 · 右键关闭此页';
    // 左键单击：选中该页（切换显隐，不重载）
    on(btn, 'click', (e) => {
      e.stopPropagation();
      activeWvId = wv.id;
      wvSuspendedAt = 0; wvUnloaded = false;
      const fr = ensureWvFrame(wv);
      reloadIfBlank(fr, wv.url);
      showWvFrame(wv.id);
      if ($('#wvAddressInput')) $('#wvAddressInput').value = wv.url;
      renderWvTabs();
    });
    // 右键：关闭该页
    on(btn, 'contextmenu', (e) => {
      e.preventDefault(); e.stopPropagation();
      closeWvTab(wv);
    });
    tabs.appendChild(btn);
  });
}

// 网页面板复位到默认居中位置（之前被拖出屏幕也能拉回中间）
// 网页面板复位到默认居中位置（之前被拖出屏幕也能拉回中间）
function resetWebviewPanelPos(){
  const p = $('#webviewPanel'); if(!p) return;
  p.style.setProperty('--wv-tx', '0px');
  p.style.setProperty('--wv-ty', '0px');
  p.style.left = p.style.top = p.style.width = p.style.height = '';
  p.style.right = p.style.bottom = '';
}
// 外部清单站点：交系统默认浏览器打开，不建内嵌 iframe、不进内嵌面板
async function openInSystemBrowser(url){
  soundClick();
  closeModal($('#menuModal')); closeModal($('#softwareModal'));
  try{
    const r=await api('/api/open-external',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url})});
    if(r&&r.ok) return;
  }catch(e){}
  await _releaseTopForExternal();
  window.open(url,'_blank');
}

function openWebview(url, title, appId) {
  if(isExternalOnlyUrl(url)){ openInSystemBrowser(url); return; }
  let wv = wvList.find(x => x.url === url);
  if (!wv) {
    wv = { id: uuidv4(), url, title: title || url, appId: appId || null, frame: null };
    wvList.push(wv);
    while (wvList.length > 5) { const old = wvList.shift(); detachWvFrame(old); }
  } else if (appId && !wv.appId) {
    wv.appId = appId;
  }
  activeWvId = wv.id;
  lastOpenWvAt = Date.now();
  wvSuspendedAt = 0; wvUnloaded = false;
  const fr = ensureWvFrame(wv);
  reloadIfBlank(fr, url);
  showWvFrame(wv.id);
  if($('#wvAddressInput')) $('#wvAddressInput').value = url;
  resetWebviewPanelPos();
  if($('#webviewPanel')){ $('#webviewPanel').classList.add('show'); raiseShell(); if(window.__syncDeckState) window.__syncDeckState(); }
  if($('#restoreWidget')) $('#restoreWidget').classList.remove('show');
  closeModal($('#softwareModal')); closeModal($('#menuModal')); soundClick();
  if (appId) { activeAppDockId = appId; renderRightDock(); }
  renderWvTabs(); updateRestoreWidget();
  syncOpenAppsHealth();
}

function openWebSearch(name, originalUrl) {
  if (originalUrl && /^https?:\/\//i.test(originalUrl)) {
    openWebview(originalUrl, name);
  } else {
    const searchUrl = 'https://cn.bing.com/search?q=' + encodeURIComponent(name);
    openWebview(searchUrl, '必应搜索: ' + name);
  }
}
function openWebSearchIndex(i){ const r = (DATA && DATA.recommended || [])[i]; if(!r) return; openWebSearch(r.name, r.url); }
function wvNavigateFromAddress(){
  const raw = $('#wvAddressInput').value.trim(); if(!raw) return;
  const url = normalizeWvInput(raw);
  if(url){ openWebview(url, url); }
  else { const searchUrl = 'https://cn.bing.com/search?q=' + encodeURIComponent(raw); openWebview(searchUrl, '必应搜索: ' + raw); }
  soundClick();
}
// 退到后台保活：仅隐藏面板、压回底层，保留标签与各自 iframe（表单/滚动/播放状态不丢）；
// 不记挂起时间、不进入超时回收，下次从恢复球/标签回来仍是原页面。
function hideWebviewBackground() {
  if($('#webviewPanel')) $('#webviewPanel').classList.remove('show');
  resetWebviewPanelPos();
  lowerShell(); if(window.__syncDeckState) window.__syncDeckState();
  if($('#restoreWidget')) $('#restoreWidget').classList.add('show');
  wvSuspendedAt = 0; wvUnloaded = false; // 不记挂起时间，避免 reclaimIdleMemory 把 iframe 回收成 about:blank
  updateRestoreWidget(); syncOpenAppsHealth(); soundClick();
}
function suspendWebview() {
  if($('#webviewPanel')) $('#webviewPanel').classList.remove('show');
  resetWebviewPanelPos(); // 复位拖出屏外的位移，避免头部条残留遮挡底部卡片/任务栏
  lowerShell(); if(window.__syncDeckState) window.__syncDeckState();
  if($('#restoreWidget')) $('#restoreWidget').classList.add('show');
  wvSuspendedAt = Date.now(); wvUnloaded = false;
  updateRestoreWidget(); syncOpenAppsHealth(); soundClick();
}
function updateRestoreWidget() {
  const cnt = wvList.length;
  const c = $('#restoreCount');
  if (c) {
    if (cnt > 0) { c.style.display = 'block'; c.textContent = cnt; }
    else { c.style.display = 'none'; }
  }
  const sw=$('#restoreWidget'), sd=$('#suspendDock');
  if(sd){ sd.style.top=(sw&&sw.classList.contains('show'))?'160px':'108px'; }
}
function closeWebview() {
  let closed = [];
  if (activeWvId) { closed = wvList.filter(x => x.id === activeWvId); wvList = wvList.filter(x => x.id !== activeWvId); } else { closed = wvList; wvList = []; }
  closed.forEach(w => { if (w.appId) removeOpenApp(w.appId); detachWvFrame(w); });
  if (wvList.length === 0) {
    const stage = wvStage(); if (stage) stage.innerHTML = '';
    if($('#webviewPanel')) $('#webviewPanel').classList.remove('show'); lowerShell(); if(window.__syncDeckState) window.__syncDeckState();
    if($('#restoreWidget')) $('#restoreWidget').classList.remove('show');
    if($('#wvAddressInput')) $('#wvAddressInput').value = '';
    activeWvId = null;
  } else {
    activeWvId = wvList[0].id;
    const wv = wvList[0];
    const f0 = ensureWvFrame(wv);
    reloadIfBlank(f0, wv.url);
    showWvFrame(wv.id);
    if ($('#wvAddressInput')) $('#wvAddressInput').value = wv.url;
  }
  resetWebviewPanelPos(); // 清除拖出屏外的残留位移，头部条不再卡在底部遮挡点击
  renderWvTabs(); updateRestoreWidget(); soundClick();
}

// ==================== 附件上传与裁剪 ====================
async function uploadFile(file, type){
  const fd=new FormData(); fd.append('file',file); if(type) fd.append('type',type);
  try{ const r=await fetch('/api/upload',{method:'POST',body:fd}); const j=await r.json(); if(!j.ok){ showMessage('上传失败',j.message||'未知错误'); return null; } return j.url; }
  catch(e){ showMessage('上传失败',String(e)); return null; }
}
function openCropModal(file,ar,cb){
  const rd=new FileReader();
  rd.onload=e=>{
    const img=$('#cropImage'); if(!img){ cb&&cb(null); return; }
    img.src=e.target.result; openModal('#cropModal'); if(cropper) cropper.destroy();
    currentUploadCallback=cb;
    img.onload=()=>{ try{ if(typeof Cropper!=='undefined'){ cropper=new Cropper(img,{aspectRatio:ar,viewMode:1,background:false,autoCropArea:.9}); } }catch(_){ cropper=null; } };
  };
  rd.onerror=()=>{ cb&&cb(null); };
  rd.readAsDataURL(file);
}
const fsState = { kind:'avatar', types:'image', multi:false, dir:'', parent:'', root:'', files:[], dirs:[], sel:new Set(), cb:null, askName:false, nameDefault:'', fromWe:false, viewOnly:false, pickOnly:false, appId:'', renderList:[], renderCount:0 };

// 文件弹窗按来源页面染色：壁纸/设置图标与动画→霓虹青，资料头像→白金花园，其余保持中性深玻璃
function applyFsTheme(kind){
  const m = $('#fsModal'); if(!m) return;
  m.classList.remove('fs-theme-neon','fs-theme-garden','fs-theme-pink');
  const neonKinds=['wallpaper','icon_library','anim','icon_history','anim_history'];
  const gardenKinds=['avatar','avatar_history'];
  if(neonKinds.includes(kind)) m.classList.add('fs-theme-neon');
  else if(gardenKinds.includes(kind)) m.classList.add('fs-theme-garden');
}

// 命名弹窗：返回 Promise；null=取消，''=自动命名，其他=用户输入的名字
let nameAskResolve = null;
function askName(opts){
  opts = opts || {};
  return new Promise(resolve => {
    const modal = $('#nameAskModal');
    if(!modal){ resolve(null); return; }
    if($('#nameAskTitle')) $('#nameAskTitle').textContent = opts.title || '文件命名';
    if($('#nameAskHint')) $('#nameAskHint').textContent = opts.hint || '';
    if($('#nameAskInput')) $('#nameAskInput').value = opts.value || '';
    nameAskResolve = resolve;
    openModal('#nameAskModal');
    setTimeout(()=>{ const i = $('#nameAskInput'); if(i){ i.focus(); i.select(); } }, 120);
  });
}
function nameAskDone(value){
  const r = nameAskResolve; nameAskResolve = null;
  closeModal($('#nameAskModal'));
  if(r) r(value);
}

// 视频首帧加载失败时的回退播放图标（内联 SVG，不依赖 emoji 字体）
const FS_PLAY_SVG = '<svg viewBox="0 0 24 24" width="26" height="26" fill="rgba(255,255,255,.92)"><path d="M8 5.4v13.2L19 12z"/></svg>';

async function fsOpen(kind, opts){
  opts = opts || {};
  fsState.kind = kind;
  applyFsTheme(kind);
  fsState.types = opts.types || 'image';
  fsState.multi = !!opts.multi;
  fsState.cb = opts.onDone || null;
  fsState.askName = !!opts.askName;
  fsState.nameDefault = opts.nameDefault || '';
  fsState.fromWe = !!opts.fromWe;
  fsState.viewOnly = false;
  fsState.pickOnly = !!opts.pickOnly;
  fsState.appId = opts.appId || '';
  fsState.sel = new Set();
  const titleEl = $('#fsTitle');
  if(titleEl) titleEl.textContent = opts.title || (fsState.multi ? '选择文件（可多选）' : '选择文件');
  if($('#fsFilterInput')) $('#fsFilterInput').value = '';
  if($('#fsImportBtn')) $('#fsImportBtn').textContent = fsState.multi ? '选择（0）' : '选择';
  applyFsViewMode();
  const dedupBtn=$('#fsDedupBtn'); if(dedupBtn) dedupBtn.style.display=(fsState.kind==='cover_app')?'':'none';
  const openDirBtn=$('#fsOpenDirBtn'); if(openDirBtn) openDirBtn.style.display=(fsState.kind==='cover_app')?'':'none';
  openModal('#fsModal');
  await fsLoad(opts.dir || '');
}

// 壳内纯浏览模式：只查看素材目录，不提供导入/选择；隐藏底部导入按钮与勾选框。
function fsBrowse(kind, opts){
  opts = opts || {};
  fsState.kind = kind;
  applyFsTheme(kind);
  fsState.types = opts.types || 'media';
  fsState.multi = false;
  fsState.cb = null;
  fsState.askName = false;
  fsState.nameDefault = '';
  fsState.fromWe = false;
  fsState.viewOnly = true;
  fsState.pickOnly = false;
  fsState.sel = new Set();
  const titleEl = $('#fsTitle');
  if(titleEl) titleEl.textContent = opts.title || '浏览素材';
  if($('#fsFilterInput')) $('#fsFilterInput').value = '';
  applyFsViewMode();
  openModal('#fsModal');
  fsLoad(opts.dir || '');
}

function applyFsViewMode(){
  const view = !!fsState.viewOnly;
  const imp = $('#fsImportBtn'), dirImp = $('#fsDirImportBtn');
  if(imp) imp.style.display = view ? 'none' : '';
  if(dirImp) dirImp.style.display = view ? 'none' : '';
}

async function fsLoad(dir){
  const r = await api('/api/fs/list?kind=' + encodeURIComponent(fsState.kind) + '&types=' + encodeURIComponent(fsState.types) + '&dir=' + encodeURIComponent(dir || '') + (fsState.appId ? '&app_id=' + encodeURIComponent(fsState.appId) : ''));
  if(!r.ok){ showMessage('无法打开', r.message || '未知错误'); return; }
  fsState.dir = r.dir; fsState.parent = r.parent || ''; fsState.root = r.root || '';
  fsState.files = r.files || []; fsState.dirs = r.dirs || [];
  fsState.sel = new Set();
  if($('#fsPathInput')) $('#fsPathInput').value = r.dir;
  const quick = $('#fsQuickList'); if(quick){
    quick.innerHTML = '';
    (r.quick || []).forEach(it => { const li = document.createElement('li'); li.textContent = it.label; li.title = it.dir;
      on(li, 'click', () => { if(/WE/i.test(it.label)){ api('/api/open/we-workshop',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}).then(res=>{ if(!res||!res.ok) showMessage('打开失败',(res&&res.message)||'未找到 WE 工坊目录'); }); return; } fsLoad(it.dir); });
      if(!/WE/i.test(it.label)){
        li.addEventListener('dragover', e => {
          if(e.dataTransfer.types.includes('text/fs-path') || e.dataTransfer.types.includes('Files')){ e.preventDefault(); li.classList.add('drop-target'); }
        });
        li.addEventListener('dragleave', () => li.classList.remove('drop-target'));
        li.addEventListener('drop', e => {
          e.preventDefault(); e.stopPropagation(); li.classList.remove('drop-target');
          const src = e.dataTransfer.getData('text/fs-path');
          if(src){ fsMoveTo([src], it.dir); return; }
          if(e.dataTransfer.files && e.dataTransfer.files.length){ fsDropUpload(e.dataTransfer.files, it.dir); }
        });
      }
      quick.appendChild(li); });
  }
  const dl = $('#fsDriveList'); if(dl){
    dl.innerHTML = '';
    (r.drives || []).forEach(d => { const li = document.createElement('li'); li.textContent = '💾 ' + d; on(li, 'click', () => fsLoad(d)); dl.appendChild(li); });
  }
  const dd = $('#fsDirList'); if(dd){
    dd.innerHTML = '';
    if(r.parent){ const chip = document.createElement('div'); chip.className = 'fs-dir-chip'; chip.textContent = '⬆ 上一级'; on(chip, 'click', () => fsLoad(r.parent)); dd.appendChild(chip); }
    (r.dirs || []).forEach(d => {
      const chip = document.createElement('div');
      chip.className = 'fs-dir-chip';
      chip.title = d.dir;
      const label = document.createElement('span');
      label.className = 'fs-dir-label';
      label.textContent = '📁 ' + d.name;
      chip.appendChild(label);
      if(!fsState.viewOnly && !d.protected){
        const del = document.createElement('button');
        del.type = 'button';
        del.className = 'fs-dir-del';
        del.title = '删除此文件夹及其中素材';
        del.textContent = '✕';
        on(del, 'click', e => { e.stopPropagation(); e.preventDefault(); fsDeleteDir(d); });
        chip.appendChild(del);
      }
      on(chip, 'click', () => fsLoad(d.dir));
      chip.addEventListener('dragover', e => {
        if(e.dataTransfer.types.includes('text/fs-path') || e.dataTransfer.types.includes('Files')){
          e.preventDefault(); e.dataTransfer.dropEffect = 'move'; chip.classList.add('drop-target');
        }
      });
      chip.addEventListener('dragleave', () => chip.classList.remove('drop-target'));
      chip.addEventListener('drop', e => {
        e.preventDefault(); e.stopPropagation(); chip.classList.remove('drop-target');
        const src = e.dataTransfer.getData('text/fs-path');
        if(src){ fsMoveTo([src], d.dir); return; }
        if(e.dataTransfer.files && e.dataTransfer.files.length){ fsDropUpload(e.dataTransfer.files, d.dir); }
      });
      dd.appendChild(chip);
    });
  }
  if($('#fsImportBtn')) $('#fsImportBtn').textContent = fsState.pickOnly ? (fsState.multi ? `选择（${fsState.sel.size}）` : '选择') : (fsState.multi ? '导入所选（0）' : '选择并导入');
  fsRenderCrumbs();
  fsRenderFiles();
  if($('#fsInfo')) $('#fsInfo').textContent = `共 ${fsState.files.length} 个可选文件`;
}

function _fsNorm(p){ return (p||'').replace(/\//g,'\\').replace(/\\+$/,''); }

function fsRenderCrumbs(){
  const box = $('#fsCrumbs'); if(!box) return; box.innerHTML='';
  const root = _fsNorm(fsState.root), dir = _fsNorm(fsState.dir);
  if(!dir) return;
  let segs = [];
  const inRoot = root && dir.toLowerCase().startsWith(root.toLowerCase() + '\\');
  if(!root || !inRoot){
    segs = [{ label: dir.split('\\').pop() || dir, dir: dir }];
  } else {
    segs.push({ label: root.split('\\').pop() || root, dir: root });
    if(dir.toLowerCase() !== root.toLowerCase()){
      const rel = dir.slice(root.length).replace(/^\\+/,'');
      let acc = root;
      rel.split('\\').filter(Boolean).forEach(part => { acc = acc + '\\' + part; segs.push({ label: part, dir: acc }); });
    }
  }
  segs.forEach((s, i) => {
    const last = i === segs.length - 1;
    const cr = document.createElement('span');
    cr.className = 'fs-crumb' + (last ? ' current' : ' clickable');
    cr.textContent = s.label;
    if(!last) on(cr, 'click', () => fsLoad(s.dir));
    box.appendChild(cr);
    if(!last){ const sep = document.createElement('span'); sep.className='fs-crumb-sep'; sep.textContent='/'; box.appendChild(sep); }
  });
}

const FS_BATCH = 24;
// 允许在目录浏览弹窗内直接磁盘改名的素材类型（音乐不在本期范围）。
const FS_RENAME_KINDS = new Set(['wallpaper', 'avatar', 'avatar_history', 'cover', 'cover_app', 'icon_library', 'icon_history', 'anim', 'anim_history']);
function fsRenderFiles(){
  const box = $('#fsFileList'); if(!box) return;
  const kw = (($('#fsFilterInput') || {}).value || '').trim().toLowerCase();
  box.innerHTML = '';
  const list = fsState.files.filter(f => !kw || f.name.toLowerCase().includes(kw));
  if(!list.length){
    box.innerHTML = `<div class="hint" style="grid-column:1/-1;padding:24px;text-align:center;color:var(--text-3);">这个目录里没有可选文件，点上面的目录切换一下</div>`;
    fsState.renderList = []; fsState.renderCount = 0;
    return;
  }
  fsState.renderList = list;
  fsState.renderCount = 0;
  if(box && !fsState._scrollBound){
    fsState._scrollBound = true;
    on(box, 'scroll', () => {
      if(box.scrollTop + box.clientHeight >= box.scrollHeight - 120) fsAppendBatch();
    });
  }
  fsAppendBatch();
}

function fsAppendBatch(){
  const box = $('#fsFileList'); if(!box) return;
  const viewOnly = !!fsState.viewOnly;
  const AUDIO_EXT = new Set(['mp3', 'wav', 'flac', 'm4a', 'ogg']);
  const next = fsState.renderList.slice(fsState.renderCount, fsState.renderCount + FS_BATCH);
  next.forEach(f => box.appendChild(fsMakeFileEl(f, viewOnly, AUDIO_EXT)));
  fsState.renderCount += next.length;
}

function fsMakeFileEl(f, viewOnly, AUDIO_EXT){
  const el = document.createElement('div');
  el.className = 'fs-file';
  let thumb;
  if (f.cover) {
    thumb = `<img src="/api/fs/preview?path=${encodeURIComponent(f.cover)}" loading="lazy" alt="">`;
  } else if (f.image) {
    thumb = `<img src="/api/fs/preview?path=${encodeURIComponent(f.path)}" loading="lazy" alt="">`;
  } else {
    const src = `/api/fs/preview?path=${encodeURIComponent(f.path)}#t=0.1`;
    thumb = viewOnly
      ? `<video class="fs-video" controls preload="none" src="${src}"></video>`
      : `<video class="fs-video" muted playsinline preload="none" src="${src}"></video>`;
  }
  const canRename = FS_RENAME_KINDS.has(fsState.kind);
  const stem = f.name.replace(/\.[^.]+$/, '');
  const renameBtn = canRename ? '<button type="button" class="fs-rename" title="重命名（保留后缀）">✏️</button>' : '';
  el.innerHTML = `<div class="fs-thumb">${thumb}</div><div class="fs-name"><span class="fs-name-text" title="${escapeHtml(f.name)}">${escapeHtml(f.name)}</span>${renameBtn}</div>${viewOnly ? '' : '<div class="fs-check">✓</div>'}`;
  const vid = el.querySelector('.fs-video');
  if (vid) vid.addEventListener('error', () => {
    const fb = document.createElement('span');
    fb.className = 'fs-emoji';
    fb.innerHTML = FS_PLAY_SVG;
    vid.replaceWith(fb);
  });
  const rnBtn = el.querySelector('.fs-rename');
  if (rnBtn) on(rnBtn, 'click', e => {
    e.stopPropagation(); e.preventDefault();
    openRename({ kind: fsState.kind, path: f.path, url: '', name: stem, title: '重命名素材', onDone: () => fsLoad(fsState.dir) });
  });
  if(fsState.sel.has(f.path)) el.classList.add('selected');
  if(!viewOnly){
    el.draggable = true;
    el.addEventListener('dragstart', e => {
      e.dataTransfer.setData('text/fs-path', f.path);
      e.dataTransfer.effectAllowed = 'move';
    });
  }
  if(viewOnly){
    on(el, 'click', () => {
      if(f.image){
        openImagePreview('/api/fs/preview?path=' + encodeURIComponent(f.path), f.name);
      } else if(AUDIO_EXT.has(f.ext)){
        const au = document.createElement('audio'); au.controls = true; au.autoplay = true;
        au.src = '/api/fs/preview?path=' + encodeURIComponent(f.path);
        document.body.appendChild(au); au.play && au.play().catch(() => {});
      }
    });
  } else {
    on(el, 'click', () => fsToggle(f.path, el));
    on(el, 'dblclick', async () => { fsState.sel = new Set([f.path]); await fsImportNow(); });
  }
  return el;
}

function fsToggle(path, el){
  if(!fsState.multi){
    fsState.sel = new Set([path]);
    const box = $('#fsFileList');
    if(box) [...box.children].forEach(c => c.classList.remove('selected'));
    el.classList.add('selected');
  } else if(fsState.sel.has(path)) {
    fsState.sel.delete(path); el.classList.remove('selected');
  } else {
    fsState.sel.add(path); el.classList.add('selected');
  }
  const btn = $('#fsImportBtn');
  if(btn) btn.textContent = fsState.pickOnly ? (fsState.multi ? `选择（${fsState.sel.size}）` : '选择') : (fsState.multi ? `导入所选（${fsState.sel.size}）` : '选择并导入');
}

async function fsImportNow(paths, opts){
  opts = opts || {};
  const list = paths || [...fsState.sel];
  if(!list.length){ showMessage('提示', '请先选择一个文件。'); return; }
  // pickOnly：库内已有素材，直接回传原文件预览地址，不复制入库、不命名。
  if(fsState.pickOnly){
    const urls = list.map(p => '/api/fs/preview?path=' + encodeURIComponent(p));
    const items = list.map(p => (fsState.files||[]).find(f => f.path === p)).filter(Boolean);
    closeModal($('#fsModal'));
    const cb0 = fsState.cb; fsState.cb = null;
    if(cb0) await cb0(urls, items);
    return;
  }
  let names = null;
  if(list.length === 1 && fsState.askName){
    const auto = fsState.nameDefault || '';
    const typed = await askName({
      title:'封面文件命名',
      hint: auto ? `自动命名会存为「${auto}」，重名自动加序号；也可以自己写一个名字。` : '留空则直接使用原文件名。',
      value: auto
    });
    if(typed === null) return;
    const t = (typed || '').trim();
    names = [t || auto || ''];
  }
  const r = await api('/api/fs/import', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({kind:fsState.kind, paths:list, names:names, group_pick:!!opts.groupPick, from_we:fsState.fromWe, app_id:fsState.appId})});
  if(!r.ok){ showMessage('导入失败', r.message || '未知错误'); return; }
  closeModal($('#fsModal'));
  const cb = fsState.cb; fsState.cb = null;
  if(cb) await cb(r.urls || [], r);
  else showMessage('完成', `已导入 ${r.count} 个文件。`);
}

async function fsMoveTo(paths, targetDir){
  if(!paths || !paths.length) return;
  const r = await api('/api/fs/move', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({paths, target_dir:targetDir})});
  if(!r.ok){ showMessage('移动失败', r.message || '未知错误'); return; }
  showMessage('完成', `已移动 ${r.count} 个文件。`);
  fsLoad(fsState.dir);
}

async function fsDropUpload(fileList, targetDir){
  const files = [...(fileList || [])];
  if(!files.length) return;
  let ok = 0;
  for(const file of files){
    const fd = new FormData();
    fd.append('file', file);
    fd.append('target_dir', targetDir || fsState.dir);
    const r = await api('/api/fs/upload', {method:'POST', body:fd});
    if(r && r.ok) ok++; else showMessage('上传失败', (r && r.message) || file.name);
  }
  if(ok){ showMessage('完成', `已拖入 ${ok} 个文件。`); fsLoad(fsState.dir); }
}

async function fsDeleteDir(d){
  if(!d || !d.dir) return;
  const msg = `删除文件夹「${d.name}」及其内全部素材？\n其中被引用的壁纸 / 头像 / 封面 / 品牌动画会一并清除，操作不可恢复。`;
  if(!confirm(msg)) return;
  const r = await api('/api/fs/delete-dir', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({path:d.dir})});
  if(!r.ok){ showMessage('删除失败', r.message || '未知错误'); return; }
  showMessage('完成', `已删除文件夹，清理 ${r.removed || 0} 个文件。`);
  fsLoad(fsState.dir);
}

async function openFilePicker(callback, opts){
  opts = opts || {}; filePickerCallback = callback;
  const res = await api('/api/uploads'); if(!res.ok){ showMessage('失败','无法读取 uploads 文件夹'); return; }
  let files = res.files || []; const kind = opts.kind || 'image';
  if(kind === 'image') files = files.filter(f => /\.(png|jpg|jpeg|gif|webp|bmp)$/i.test(f.name));
  const list = $('#filePickerList'); if(!list) return; list.innerHTML = '';
  if(!files.length){ list.innerHTML = `<li class="hint" style="grid-column:1/-1;padding:20px;text-align:center;">uploads 里还没有文件，请先上传。</li>`; }
  else {
    files.forEach(f=>{
      const li = document.createElement('li'); li.className = 'sort-item clickable';
      li.innerHTML = `<span class="mini-cover" style="background-image:url('${f.url}')"></span><span class="sort-name" title="${escapeHtml(f.name)}">${escapeHtml(f.name)}</span>`;
      on(li, 'click', async ()=>{ closeModal($('#filePickerModal')); const cb = filePickerCallback; filePickerCallback = null; if(cb) await cb(f.url); });
      list.appendChild(li);
    });
  }
  if($('#filePickerHint')) $('#filePickerHint').textContent = `共 ${files.length} 个文件，点击即可选用（不新建文件）。`; openModal('#filePickerModal');
}

// ==================== 应用详情与分类 ====================
async function openAppDetail(appId){ 
  const app=DATA.apps.find(a=>a.id===appId); if(!app) return; activeAppId=appId; if($('#detailName')) $('#detailName').textContent=app.name; 
  kbFocusIdx['detail']=0;
  const launchBtn=$('#detailLaunchBtn'); if(launchBtn) launchBtn.classList.add('launch-pulse');
  if($('#detailCategory')) $('#detailCategory').value = app.category || '';
  const cat = catDef(categorize(app));
  if($('#detailPath')) $('#detailPath').innerHTML = `${escapeHtml(app.path||'（未设置路径）')}<br><span style="color:var(--accent-soft);font-size:12px;margin-top:4px;display:inline-block;">当前分类：${cat.icon} ${cat.name}${app.category?'（手动）':'（自动）'}</span>`;
  const cover=$('#detailCover'); 
  if(cover) { if(app.cover){ cover.style.backgroundImage=`url("${app.cover}")`; cover.textContent=''; } else { cover.style.backgroundImage=''; cover.textContent=(app.name||'?').slice(0,1); } }
  const status=$('#detailStatus'); if(status) { status.textContent='正在检查可执行文件…'; status.className='detail-status'; }
  openModal('#appDetailModal'); 
  const dBtns=[...document.querySelectorAll('.detail-actions .btn')];
  dBtns.forEach((b,i)=>b.classList.toggle('kb-focus',i===0));
  const res=await api('/api/apps/'+appId+'/check'); 
  const resolveBtn=$('#detailResolveBtn'); const resolveBox=$('#detailResolveBox');
  if(resolveBox) resolveBox.innerHTML='';
  if(resolveBtn) resolveBtn.style.display='none';
  if(status) {
    if(res.ok&&res.exists&&(res.launchable||res.is_exe)){ status.textContent='✅ 已找到可启动文件（exe / bat / cmd），可以启动'; status.className='detail-status ok'; if(launchBtn) launchBtn.classList.add('launch-pulse'); }
    else if(res.ok&&res.exists){ status.textContent='⚠️ 路径存在，但不是 .exe / .bat / .cmd 文件'; status.className='detail-status warn'; if(launchBtn) launchBtn.classList.remove('launch-pulse'); if(resolveBtn) resolveBtn.style.display='inline-flex'; }
    else { status.textContent='❌ 未找到可执行文件，请先下载游戏，或直接云玩'; status.className='detail-status bad'; if(launchBtn) launchBtn.classList.remove('launch-pulse'); if(resolveBtn) resolveBtn.style.display='inline-flex'; } 
  }
}

async function resolveAppCandidates(appId){
  const box=$('#detailResolveBox'); if(!box) return;
  const r=await api('/api/apps/'+appId+'/resolve',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
  box.innerHTML='';
  if(!r.ok||!(r.candidates||[]).length){ box.innerHTML='<div class="hint">未在常见目录找到可启动文件。</div>'; return; }
  r.candidates.forEach(c=>{
    const cp = typeof c==='string' ? c : (c.path||'');
    const nm = typeof c==='string' ? cp.split(/[\\/]/).pop() : (c.name||cp);
    const b=document.createElement('button'); b.type='button'; b.className='btn ghost tiny'; b.style.margin='4px 6px 0 0';
    b.textContent=nm||'?'; b.title=cp;
    on(b,'click',async ()=>{
      await api('/api/apps/'+appId,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({path:cp})});
      await refresh(); await openAppDetail(appId);
    });
    box.appendChild(b);
  });
}

// ==================== 备忘录与翻译 ====================
function getNoteContentEl() {
    return document.getElementById('noteContent');
}
function getNoteContent() {
    const el = getNoteContentEl();
    if (!el) return '';
    return el.tagName === 'TEXTAREA' ? el.value : el.innerHTML;
}
function setNoteContent(val) {
    const el = getNoteContentEl();
    if (!el) return;
    if (el.tagName === 'TEXTAREA') {
        el.value = val || '';
    } else {
        if (val && !val.includes('<')) el.innerText = val;
        else el.innerHTML = val || '';
    }
}

// ===== 数学公式渲染（KaTeX；离线/未加载时降级为源码文本） =====
function makeMathSpan(tex, display){
  const span=document.createElement('span');
  span.className='math-formula'+(display?' math-display':'');
  span.setAttribute('data-tex', tex);
  span.contentEditable='false';
  span.spellcheck=false;
  try{
    if(window.katex){ span.innerHTML=window.katex.renderToString(tex,{displayMode:display,throwOnError:false,strict:false}); }
    else { span.textContent=(display?'$$':'$')+tex+(display?'$$':'$'); }
  }catch(e){ span.textContent=(display?'$$':'$')+tex+(display?'$$':'$'); }
  return span;
}
function renderMathIn(el){
  if(!el || typeof window.katex==='undefined') return;
  const walker=document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null);
  const texts=[]; let n;
  while(n=walker.nextNode()){ if(n.nodeValue && n.nodeValue.indexOf('$')>=0) texts.push(n); }
  texts.forEach(textNode=>{
    const txt=textNode.nodeValue;
    if(!txt || txt.indexOf('$')<0) return;
    const frag=document.createDocumentFragment();
    txt.split(/(\$\$[\s\S]+?\$\$)/g).forEach(part=>{
      if(!part) return;
      if(/^\$\$[\s\S]+\$\$$/.test(part)){
        frag.appendChild(makeMathSpan(part.slice(2,-2),true));
      } else {
        part.split(/(\$[^\$]+\$)/g).forEach(s=>{
          if(!s) return;
          if(/^\$[^\$]+\$$/.test(s)){ frag.appendChild(makeMathSpan(s.slice(1,-1),false)); }
          else { frag.appendChild(document.createTextNode(s)); }
        });
      }
    });
    if(textNode.parentNode) textNode.parentNode.replaceChild(frag,textNode);
  });
}
function unrenderMath(el){
  if(!el) return;
  el.querySelectorAll('.math-formula').forEach(sp=>{
    const tex=(sp.getAttribute('data-tex')||'').trim();
    if(!tex){ if(sp.parentNode) sp.parentNode.removeChild(sp); return; }
    const wrap=sp.classList.contains('math-display')?'$$':'$';
    if(sp.parentNode) sp.parentNode.replaceChild(document.createTextNode(wrap+tex+wrap),sp);
  });
}
// 清理被掏空的公式/上下标与遗留零宽空格，避免删不干净、残留空标签
function cleanupMathEditor(el){
  if(!el) return;
  const walker=document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null);
  const texts=[]; let tn;
  while(tn=walker.nextNode()) texts.push(tn);
  texts.forEach(t=>{
    if(t.nodeValue && t.nodeValue.indexOf('\u200b')>=0){
      t.nodeValue=t.nodeValue.replace(/\u200b/g,'');
      if(!t.nodeValue && t.parentNode) t.parentNode.removeChild(t);
    }
  });
  el.querySelectorAll('.math-formula').forEach(sp=>{
    if(!(sp.getAttribute('data-tex')||'').trim()){ if(sp.parentNode) sp.parentNode.removeChild(sp); }
  });
  el.querySelectorAll('sup,sub').forEach(tag=>{
    if(!tag.textContent.trim() && !tag.firstElementChild){ if(tag.parentNode) tag.parentNode.removeChild(tag); }
  });
}
// ===== 粘贴 LaTeX 自动识别：判断是否为纯公式片段并规范包裹 =====
function looksLikeLatex(s){
  if(/[\u4e00-\u9fff]/.test(s)) return false;            // 含中文自然语言，不当公式
  if(/\\[a-zA-Z]/.test(s)) return true;                  // 含 LaTeX 命令
  if(/[_^]/.test(s) && /[{}]/.test(s)) return true;      // 上下标带分组
  return false;
}
function normalizePasteLatex(text){
  let t=(text||'').replace(/\r/g,'').trim();
  if(!t) return text||'';
  t=t.replace(/^```[a-zA-Z]*\n?/,'').replace(/\n?```$/,'').trim(); // 剥离代码围栏
  if(t.indexOf('$')>=0) return t;                       // 已带分隔符，原样交给渲染
  if(!looksLikeLatex(t)) return t;
  return t.indexOf('\n')>=0 ? '$$'+t+'$$' : '$'+t+'$';
}

// ===== AI 文案清洗与排版美化（保守：保留 emoji、标点、全角字符与公式） =====
// 不可见/格式字符：保留 ZWJ(200D)/ZWNJ(200C) 以保护 emoji 组合序列与连写
const AI_INVISIBLE = new RegExp('[\\u200B\\uFEFF\\u2060\\u00AD\\u200E\\u200F\\u202A-\\u202E\\u2066-\\u2069\\u034F\\u2061-\\u2064\\u{E0000}-\\u{E007F}]','gu');
// 控制字符：保留 \t(09) \n(0A) \r(0D)
const AI_CTRL = /[\x00-\x08\x0B\x0C\x0E-\x1F\x7F\x80-\x9F]/g;
// 异常空白（行内）→ 普通空格；换行原样保留
const AI_WEIRD_SPACE = new RegExp('[\\u00A0\\u202F\\u2009\\u200A\\u2002-\\u2008\\u3000\\t]','g');
const AI_CJK = '\\u4e00-\\u9fff\\u3040-\\u30ff\\uac00-\\ud7af';

// 保守清洗：去不可见字符/控制字符/异常空白，折叠行内空格，去行尾空格
function sanitizeAiText(text){
  if(text==null) return '';
  let t=String(text).normalize('NFC');
  t=t.replace(AI_INVISIBLE,'').replace(AI_CTRL,'');
  t=t.replace(AI_WEIRD_SPACE,' ');
  t=t.replace(/ {2,}/g,' ');          // 行内连续空格折一
  t=t.replace(/ +(\n|$)/g,'$1');     // 去行尾空格
  return t;
}

// 中英文/中数字之间补空格（不动标点与公式）
function padCjkSpacing(s){
  if(!s) return s;
  s=s.replace(new RegExp('(['+AI_CJK+'])([A-Za-z0-9])','g'),'$1 $2');
  s=s.replace(new RegExp('([A-Za-z0-9])(['+AI_CJK+'])','g'),'$1 $2');
  return s;
}

// 剥离常见 Markdown 标记（只去标题井号/列表符/链接外壳/转义；保留 **加粗** 与 `行内代码` 交给行内渲染）
function stripMarkdownInline(line){
  let s=line;
  s=s.replace(/^[ \t]{0,3}#{1,6}[ \t]+/,'');            // 标题井号
  s=s.replace(/^( *)(?:[-*•·▪◦●‣◻◼▫])\s+/,'$1- ');      // 列表符归一为 -
  s=s.replace(/\[([^\]]*)\]\([^)\s]*\)/g,'$1');        // 链接保留文字
  s=s.replace(/__/g,'');                                 // 下划线强调（行内渲染只认 **）
  s=s.replace(/\\([\\`*_#\[\]()!])/g,'$1');             // 转义反斜杠
  return s;
}

// 把一段文本按 **加粗**/`代码` 切分挂到 parent；加粗内部再递归拆行内代码
function appendInline(parent, text){
  const re=/\*\*([^*]+)\*\*|`([^`]+)`/g;
  let last=0, m;
  while((m=re.exec(text))){
    if(m.index>last) parent.appendChild(document.createTextNode(text.slice(last,m.index)));
    if(m[1]!=null){
      const b=document.createElement('b');
      appendInline(b, m[1]); // 加粗内部再拆行内代码
      parent.appendChild(b);
    } else {
      const c=document.createElement('code'); c.textContent=m[2]; parent.appendChild(c);
    }
    last=m.index+m[0].length;
  }
  if(last<text.length) parent.appendChild(document.createTextNode(text.slice(last)));
}

// 行内 **加粗** 与 `行内代码` 转为富文本元素；公式源码/代码块节点由调用方跳过
function renderInlineMarkdown(node){
  const v=node.nodeValue||'';
  if(!v || v.includes('$')) return;
  if(!/\*\*[^*]+\*\*|`[^`]+`/.test(v)) return;
  const parent=node.parentNode; if(!parent) return;
  const frag=document.createDocumentFragment();
  appendInline(frag, v);
  parent.replaceChild(frag,node);
}

// 段首缩进：两个全角空格（对 br 换行生效，兼容 contenteditable）
const NOTE_INDENT='\u3000\u3000';
// 无序列表符号集合（含常见 AI/网页项目符号）
const RE_UL_PREFIX=/^\s*(?:[-*•·▪◦●‣◻◼▫])\s+/;
const RE_OL_PREFIX=/^\s*\d+[.)]\s+/;
const RE_HEADING=/^\s*#{1,6}\s+/;
const RE_FENCE=/^\s*```/;

// 行类型：heading 标题 / ul 无序列表 / ol 有序列表 / codebody 代码块内 / p 正文 / blank 空行
function noteLineKind(text, inCode){
  const s=(text||'').trim();
  if(!s) return 'blank';
  if(RE_FENCE.test(s)) return 'fence';
  if(inCode) return 'codebody';
  if(RE_HEADING.test(s)) return 'heading';
  if(RE_UL_PREFIX.test(s)) return 'ul';
  if(RE_OL_PREFIX.test(s)) return 'ol';
  return 'p';
}

// 不参与首行缩进的行：列表/序号、标题、代码块、公式行、【标签】行
function isNoIndentLine(text){
  const s=(text||'').trim();
  if(!s) return true;
  if(RE_UL_PREFIX.test(s)||RE_OL_PREFIX.test(s)) return true;
  if(RE_HEADING.test(s)) return true;
  if(/^\$\$?/.test(s)) return true;
  if(/^【[^】]*】/.test(s)) return true;
  return false;
}

// 把列表节点挂入编辑器：ul 归一符号为 `- `，ol 保留原序号；去掉行首多余空白
function attachListNodes(ed, seg, marker){
  const firstText=seg.find(n=>n.nodeType===3 && n.nodeValue);
  if(firstText){
    let v=firstText.nodeValue;
    if(marker){ v=v.replace(RE_UL_PREFIX,''); firstText.nodeValue=marker+' '+v; }
    else { firstText.nodeValue=v.replace(/^\s+/,''); }
  } else if(marker){
    ed.appendChild(document.createTextNode(marker+' '));
  }
  seg.forEach(n=>ed.appendChild(n));
}

// 段落级美化：清洗 + 剥离标记 + 紧凑列表 + 标题加粗 + 段首缩进（纯文本）
function beautifyAiText(text){
  let t=sanitizeAiText(text);
  if(!t.trim()) return '';
  const raw=t.split('\n');
  let inCode=false, prevKind=null;
  const out=[];
  raw.forEach(line=>{
    const trimmed=line.trim();
    if(!trimmed){ return; }
    let kind=noteLineKind(line,inCode);
    if(kind==='fence'){ inCode=!inCode; return; } // 围栏不保留
    let cleaned=stripMarkdownInline(line.trimEnd());
    cleaned=padCjkSpacing(cleaned);
    if(kind==='heading') cleaned='【'+cleaned.replace(/^【|】$/g,'').trim()+'】';
    const isList=kind==='ul'||kind==='ol';
    const prevList=prevKind==='ul'||prevKind==='ol';
    const continuation=prevList && kind==='p';
    const needBlank=prevKind!==null && !(isList&&prevList) && !continuation;
    if(needBlank) out.push('');
    if(kind==='p' && !continuation && !isNoIndentLine(cleaned)) cleaned=NOTE_INDENT+cleaned.replace(/^[\s\u3000]+/,'');
    out.push(cleaned);
    if(!continuation) prevKind=kind;
  });
  return out.join('\n');
}

// 编辑器内块级规整：依据预判定类型渲染标题/列表/代码块；紧凑列表、标题加粗套【】、段首缩进
function formatNoteLines(ed, segments, kinds){
  const textOf=seg=>seg.map(n=>n.textContent||'').join('');
  const blocks=segments.map((seg,i)=>({seg, kind:kinds[i], text:textOf(seg).trim()}))
    .filter(b=>b.kind!=='fence');

  [...ed.childNodes].forEach(n=>ed.removeChild(n));

  let prevKind=null, sawBlank=false;
  blocks.forEach(b=>{
    if(!b.text.trim()){ sawBlank=true; return; } // 空行：标记段落分隔，不清空 prevKind
    const isList=b.kind==='ul'||b.kind==='ol';
    const prevList=prevKind==='ul'||prevKind==='ol';
    const continuation=prevList && b.kind==='p' && !sawBlank; // 列表项折行并入；有空行则不并入
    const continuationCode=prevKind==='codebody' && b.kind==='codebody'; // 代码块内多行保持紧凑
    const singleBreak=(isList&&prevList)||continuation||continuationCode; // 同组列表项/续行/代码块行：仅换行不空行
    if(prevKind!==null){
      ed.appendChild(document.createElement('br'));
      if(!singleBreak) ed.appendChild(document.createElement('br'));
    }

    if(b.kind==='heading'){
      const bEl=document.createElement('b');
      const textNodes=b.seg.filter(n=>n.nodeType===3);
      if(textNodes.length){
        textNodes[0].nodeValue='【'+textNodes[0].nodeValue;
        textNodes[textNodes.length-1].nodeValue=textNodes[textNodes.length-1].nodeValue+'】';
      } else {
        bEl.appendChild(document.createTextNode('【】'));
      }
      b.seg.forEach(n=>bEl.appendChild(n));
      ed.appendChild(bEl);
    } else if(b.kind==='ul'){
      attachListNodes(ed,b.seg,'-');
    } else if(b.kind==='ol'){
      attachListNodes(ed,b.seg,null);
    } else {
      // 正文/代码块续行：代码块不缩进；普通段首缩进两格
      if(b.kind==='p' && !isNoIndentLine(b.text)){
        const firstText=b.seg.find(n=>n.nodeType===3 && n.nodeValue);
        if(firstText){ firstText.nodeValue=NOTE_INDENT+firstText.nodeValue.replace(/^[\s\u3000]+/,''); }
        else { ed.appendChild(document.createTextNode(NOTE_INDENT)); }
      }
      b.seg.forEach(n=>ed.appendChild(n));
    }
    if(!continuation) prevKind=b.kind;
    sawBlank=false;
  });
}

// 工具栏「美化排版」：清洗特殊符号 + 规整空格/间距/列表/空行 + 段首缩进分段；保留公式与上下标结构
function beautifyNoteEditor(){
  const ed=getNoteContentEl(); if(!ed) return;
  cleanupMathEditor(ed); unrenderMath(ed);
  splitEditorNewlines(ed); // 先把文本节点残留的 \n 落地成 <br>，再切段判定

  // 按当前树按 <br> 切段；行内元素拆出后需重新切段，避免引用已离树旧节点
  const sliceSegments=()=>{
    const segs=[[]];
    [...ed.childNodes].forEach(node=>{
      if(node.nodeName==='BR') segs.push([]);
      else segs[segs.length-1].push(node);
    });
    return segs;
  };
  const textOf=seg=>seg.map(n=>n.textContent||'').join('');
  const resolveKinds=segs=>{
    let ic=false;
    return segs.map(seg=>{
      let k=noteLineKind(textOf(seg),ic);
      if(k==='fence') ic=!ic;
      return k;
    });
  };

  // 初轮切段判定块类型（标题 # 仍在，保证 heading/列表可被识别），用于代码块保护集
  let segments=sliceSegments();
  let kinds=resolveKinds(segments);

  // 代码块内节点保护集：不剥离标记、不调间距
  const codeNodes=new Set();
  segments.forEach((seg,i)=>{
    if(kinds[i]==='codebody'){
      seg.forEach(n=>{
        codeNodes.add(n);
        if(n.nodeType===1) n.querySelectorAll('*').forEach(x=>codeNodes.add(x));
      });
    }
  });
  const inCodeNode=node=>{ let n=node; while(n){ if(codeNodes.has(n)) return true; n=n.parentNode; } return false; };

  const walker=document.createTreeWalker(ed,NodeFilter.SHOW_TEXT,null);
  const texts=[]; let tn;
  while(tn=walker.nextNode()) texts.push(tn);
  texts.forEach(node=>{
    if(!node.nodeValue) return;
    let v=sanitizeAiText(node.nodeValue);
    const codeNode=inCodeNode(node);
    if(!codeNode){
      if(!v.includes('$')) v=stripMarkdownInline(v); // 公式节点不剥离，避免破坏 LaTeX
      v=padCjkSpacing(v);
    }
    node.nodeValue=v;
    if(!codeNode && !v.includes('$')) renderInlineMarkdown(node); // **加粗**/`代码` 转富文本
  });

  // 行内元素拆出后按当前树刷新节点引用；块类型沿用清洗前判定（# 已剥，不能二次判定）
  segments=sliceSegments();
  if(segments.length!==kinds.length) kinds=resolveKinds(segments);

  formatNoteLines(ed, segments, kinds);
  renderMathIn(ed);
  setDirty(true);
  showMessage('排版已美化','已清洗符号、规整间距列表、段首缩进并分段');
}

// ===== 公式源码弹窗编辑 =====
let mathEditNode=null;
let mathEditDisplay=false;
let mathUndoStack=[];
let mathRedoStack=[];
const MATH_HIST_LIMIT=50;
function refreshFormulaNode(node, tex, display){
  const disp = (display==null) ? node.classList.contains('math-display') : !!display;
  node.classList.toggle('math-display', disp);
  node.setAttribute('data-tex', tex);
  if(window.katex){
    try{ node.innerHTML=window.katex.renderToString(tex,{displayMode:disp,throwOnError:false,strict:false}); return; }catch(e){}
  }
  const w=disp?'$$':'$';
  node.textContent=w+tex+w;
}
function mathTexError(tex, display){
  if(!window.katex || !tex) return '';
  try{ window.katex.renderToString(tex,{displayMode:!!display,throwOnError:true,strict:false}); return ''; }
  catch(e){ return (e && e.message) ? String(e.message).replace(/^KaTeX parse error:\s*/,'') : '公式语法有误'; }
}
function renderEditPreview(){
  const input=$('#mathEditInput'), prev=$('#mathEditPreview'), errEl=$('#mathEditErr');
  if(!input||!prev) return;
  const tex=input.value.trim();
  if(!tex){ prev.innerHTML=''; if(errEl){ errEl.textContent=''; errEl.style.display='none'; } return; }
  if(window.katex){
    try{ prev.innerHTML=window.katex.renderToString(tex,{displayMode:mathEditDisplay,throwOnError:false,strict:false}); }
    catch(e){ prev.textContent='$'+tex+'$'; }
  } else { prev.textContent=(mathEditDisplay?'$$':'$')+tex+(mathEditDisplay?'$$':'$'); }
  const err=mathTexError(tex, mathEditDisplay);
  if(errEl){
    if(err){ errEl.textContent='⚠ '+err; errEl.style.display='block'; }
    else { errEl.textContent=''; errEl.style.display='none'; }
  }
}
// ===== 源码弹窗：撤销/重做历史 + 选中片段框出预览 =====
function mathPushHistory(){
  const input=$('#mathEditInput'); if(!input) return;
  const v=input.value;
  if(mathUndoStack.length && mathUndoStack[mathUndoStack.length-1]===v) return;
  mathUndoStack.push(v);
  if(mathUndoStack.length>MATH_HIST_LIMIT) mathUndoStack.shift();
  mathRedoStack=[];
  refreshMathHistBtns();
}
function refreshMathHistBtns(){
  const u=$('#mathEditUndoBtn'), r=$('#mathEditRedoBtn');
  if(u) u.disabled=mathUndoStack.length<=1;
  if(r) r.disabled=!mathRedoStack.length;
}
function mathUndo(){
  const input=$('#mathEditInput'); if(!input||mathUndoStack.length<=1) return;
  const v=mathUndoStack.pop();
  mathRedoStack.push(v);
  input.value=mathUndoStack[mathUndoStack.length-1];
  renderEditPreview(); refreshSelPreview(); refreshMathHighlight(); refreshMathHistBtns();
}
function mathRedo(){
  const input=$('#mathEditInput'); if(!input||!mathRedoStack.length) return;
  const v=mathRedoStack.pop();
  mathUndoStack.push(v);
  input.value=v;
  renderEditPreview(); refreshSelPreview(); refreshMathHighlight(); refreshMathHistBtns();
}
function refreshSelPreview(){
  const input=$('#mathEditInput'), box=$('#mathEditSelPreview');
  if(!input||!box) return;
  const sel=input.value.slice(input.selectionStart||0, input.selectionEnd||0);
  const full=input.value.length>0 && sel.length===input.value.length;
  if(!sel.trim()||full){ box.style.display='none'; box.innerHTML=''; return; }
  box.style.display='block';
  if(window.katex){
    try{ box.innerHTML=window.katex.renderToString(sel,{displayMode:false,throwOnError:false,strict:false}); }
    catch(e){ box.textContent=sel; }
  } else { box.textContent=sel; }
}
// ===== LaTeX 源码语法高亮（overlay 着色层） =====
function escapeHtmlLatex(s){ return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
function highlightLatex(src){
  let h=escapeHtmlLatex(src);
  h=h.replace(/\\[a-zA-Z@]+/g,'<span class="mk-cmd">$&</span>');
  h=h.replace(/[{}_^]/g,'<span class="mk-op">$&</span>');
  h=h.replace(/\b\d+(?:\.\d+)?\b/g,'<span class="mk-num">$&</span>');
  return h;
}
function refreshMathHighlight(){
  const input=$('#mathEditInput'), hl=$('#mathEditHighlight');
  if(!input||!hl) return;
  hl.innerHTML=highlightLatex(input.value)+'\n';
  hl.scrollTop=input.scrollTop; hl.scrollLeft=input.scrollLeft;
}
function setMathEditDisplay(display){
  mathEditDisplay=!!display;
  const pop=$('#mathEditPop');
  if(pop) pop.querySelectorAll('.math-mode-btn').forEach(b=>{ b.classList.toggle('active', (b.dataset.mode==='block')===mathEditDisplay); });
  renderEditPreview();
}
const MATH_EDIT_TPLS=[
  ['分数','\\frac{}{}'],
  ['根号','\\sqrt{}'],
  ['n次根','\\sqrt[]{}'],
  ['上标','^{}'],
  ['下标','_{}'],
  ['上下标','_{}^{}'],
  ['积分','\\int_{}^{}'],
  ['求和','\\sum_{}^{}'],
  ['连乘','\\prod_{}^{}'],
  ['极限','\\lim_{}'],
  ['对数','\\log_{}'],
  ['矩阵','\\begin{pmatrix} & \\\\ & \\end{pmatrix}'],
  ['分段','\\begin{cases} , & \\\\ , & \\end{cases}'],
  ['分套根','\\frac{\\sqrt{}}{\\sqrt{}}']
];
function insertAtCursor(ed,text,caret){
  if(!ed) return;
  ed.focus();
  const start=ed.selectionStart!=null?ed.selectionStart:ed.value.length;
  const end=ed.selectionEnd!=null?ed.selectionEnd:start;
  ed.value=ed.value.slice(0,start)+text+ed.value.slice(end);
  const pos=caret==null?start+text.length:caret;
  ed.setSelectionRange(pos,pos);
  ed.dispatchEvent(new Event('input',{bubbles:true}));
}
function insertMathTpl(snippet){
  const ed=$('#mathEditInput'); if(!ed) return;
  const start=ed.selectionStart, end=ed.selectionEnd;
  insertAtCursor(ed,snippet,null);
  // 插入后把光标落到第一个空的 {} 里，减少手动挪光标
  const txt=ed.value; const i=txt.indexOf('{}', start);
  if(i>=0){ const pos=i+1; ed.setSelectionRange(pos,pos); }
  renderEditPreview();
}
// 把编辑器里选中的文字转成公式（行内）
function wrapSelectionAsMath(editor, display){
  if(!editor){ showMessage('提示','请先点击正文再操作'); return; }
  editor.focus();
  const sel=window.getSelection();
  if(!sel||!sel.rangeCount||!editor.contains(sel.anchorNode)){ showMessage('提示','请先在正文中选中要转为公式的文字'); return; }
  if(sel.isCollapsed){ showMessage('提示','请先在正文中选中要转为公式的文字'); return; }
  const txt=sel.toString().trim();
  if(!txt){ showMessage('提示','请先在正文中选中要转为公式的文字'); return; }
  const st=sel.getRangeAt(0);
  if(st.startContainer.parentElement && st.startContainer.parentElement.closest && st.startContainer.parentElement.closest('.math-formula')){
    showMessage('提示','选中的内容已经在公式里了，点公式可直接改源码'); return;
  }
  const range=st.cloneRange(); range.deleteContents();
  const span=makeMathSpan(txt, !!display);
  range.insertNode(span);
  const after=document.createRange(); after.setStartAfter(span); after.collapse(true);
  sel.removeAllRanges(); sel.addRange(after);
  editor.dispatchEvent(new Event('input',{bubbles:true}));
  setDirty(true);
}
function bindMathEditTpl(){
  const box=$('#mathEditTpl'); if(!box||box.dataset.bound) return; box.dataset.bound='1';
  MATH_EDIT_TPLS.forEach(([label,snippet])=>{
    const b=document.createElement('button'); b.type='button'; b.className='math-tpl-btn';
    b.textContent=label; b.title=snippet;
    on(b,'mousedown',e=>e.preventDefault());
    on(b,'click',()=>insertMathTpl(snippet));
    box.appendChild(b);
  });
}
function bindMathEditModes(){
  const pop=$('#mathEditPop'); if(!pop) return;
  pop.querySelectorAll('.math-mode-btn').forEach(btn=>{
    on(btn,'mousedown',e=>e.preventDefault());
    on(btn,'click',()=>setMathEditDisplay(btn.dataset.mode==='block'));
  });
}
function openMathEditPop(node){
  mathEditNode=node;
  const pop=$('#mathEditPop'), input=$('#mathEditInput');
  if(!pop||!input) return;
  closeMathSymPanel();
  input.value=node.getAttribute('data-tex')||'';
  mathUndoStack=[input.value]; mathRedoStack=[]; refreshMathHistBtns();
  const selBox=$('#mathEditSelPreview'); if(selBox){ selBox.style.display='none'; selBox.innerHTML=''; }
  refreshMathHighlight();
  mathEditDisplay=node.classList.contains('math-display');
  pop.style.display='block';
  node.classList.add('editing');
  setMathEditDisplay(mathEditDisplay);
  const r=node.getBoundingClientRect();
  let top=r.bottom+8, left=r.left;
  if(top+160>window.innerHeight) top=Math.max(8,r.top-160);
  if(left+320>window.innerWidth) left=window.innerWidth-330;
  pop.style.top=Math.max(8,top)+'px'; pop.style.left=Math.max(8,left)+'px';
  input.focus(); input.select();
}
function closeMathEditPop(commit){
  const pop=$('#mathEditPop'), input=$('#mathEditInput');
  if(mathEditNode) mathEditNode.classList.remove('editing');
  if(commit && mathEditNode && input){
    let tex=input.value.trim().replace(/^\$\$|\$\$$/g,'').replace(/^\$|\$$/g,'');
    const editor=mathEditNode.closest('.note-content');
    if(!tex){
      if(mathEditNode.parentNode) mathEditNode.parentNode.removeChild(mathEditNode);
    } else {
      refreshFormulaNode(mathEditNode, tex, mathEditDisplay);
    }
    if(editor){ editor.dispatchEvent(new Event('input',{bubbles:true})); setDirty(true); }
  }
  mathEditNode=null;
  mathUndoStack=[]; mathRedoStack=[]; refreshMathHistBtns();
  const selBox=$('#mathEditSelPreview'); if(selBox){ selBox.style.display='none'; selBox.innerHTML=''; }
  if(pop) pop.style.display='none';
}

// ===== 选中文字即时翻译 =====
let trSelRange=null, trSelResult='', trSelEditor=null;
function hideTrSel(){ const b=$('#trSelBtn'),p=$('#trSelPop'); if(b)b.style.display='none'; if(p)p.style.display='none'; trSelRange=null; trSelResult=''; }
function currentSelText(ed){
  const sel=window.getSelection();
  if(!sel||!sel.rangeCount||!sel.toString()) return null;
  const node=sel.anchorNode;
  if(!node||!ed.contains(node)) return null;
  if(node.parentElement && node.parentElement.closest && node.parentElement.closest('.math-formula')) return null;
  const txt=sel.toString();
  return txt.trim()? txt : null;
}
function bindSelTranslate(ed){
  if(!ed) return;
  on(ed,'mouseup',()=>{
    setTimeout(()=>{
      const txt=currentSelText(ed);
      const btn=$('#trSelBtn');
      if(!txt){ hideTrSel(); return; }
      trSelEditor=ed;
      const sel=window.getSelection();
      trSelRange=sel.rangeCount?sel.getRangeAt(0).cloneRange():null;
      const r=trSelRange.getBoundingClientRect();
      btn.style.display='block';
      btn.style.left=Math.max(8,r.right-14)+'px';
      btn.style.top=Math.max(8,r.bottom+4)+'px';
    },10);
  });
}
async function translateSel(){
  const btn=$('#trSelBtn'), pop=$('#trSelPop'), txtEl=$('#trSelText'), srcEl=$('#trSelSrc');
  if(!trSelRange){ hideTrSel(); return; }
  const text=trSelRange.toString().trim();
  if(!text){ hideTrSel(); return; }
  const targetLang=$('#targetLang')?$('#targetLang').value:'auto'; const apiKey=getApiKey();
  btn.style.display='none';
  pop.style.display='block';
  txtEl.textContent='翻译中…'; srcEl.textContent='';
  const r=trSelRange.getBoundingClientRect();
  let top=r.bottom+8, left=r.left;
  if(top+120>window.innerHeight) top=Math.max(8,r.top-120);
  if(left+280>window.innerWidth) left=window.innerWidth-290;
  pop.style.top=Math.max(8,top)+'px'; pop.style.left=Math.max(8,left)+'px';
  const res=await api('/api/translate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text,targetLang,apiKey})});
  if(res.ok){ txtEl.textContent=res.text; srcEl.textContent='原文：'+text; trSelResult=res.text; }
  else{ txtEl.textContent='[翻译失败]'; srcEl.textContent=res.message||text; trSelResult=''; }
}
function insertTranslationBelow(){
  if(!trSelRange || !trSelResult || !trSelEditor){ return; }
  const frag=document.createDocumentFragment();
  frag.appendChild(document.createElement('br'));
  frag.appendChild(document.createTextNode(trSelResult));
  const r=trSelRange.cloneRange(); r.collapse(false); r.insertNode(frag);
  trSelEditor.dispatchEvent(new Event('input',{bubbles:true}));
  if(trSelEditor.id==='anchorContent'){ commitAnchorDraft(); } else { setDirty(true); }
  hideTrSel();
}

function refreshNoteDirtyMark(){
  const list=$('#notesList'); if(!list) return;
  const li=list.querySelector(`.note-item[data-id="${activeNoteId}"]`);
  if(!li) return;
  const nameEl=li.querySelector('.note-item-name');
  if(nameEl){ const base=(DATA.notes||[]).find(n=>n.id===activeNoteId); const nm=(base&&base.name)||'未命名'; nameEl.textContent=nm+(noteDirty?' *':''); }
  let mark=li.querySelector('.note-item-dirty');
  if(noteDirty && !mark){ mark=document.createElement('span'); mark.className='note-item-dirty'; li.appendChild(mark); }
  if(!noteDirty && mark) mark.remove();
}
function setDirty(v){
  noteDirty=!!v;
  const st=$('#noteStatus');
  if(st){
    if(noteDirty){ st.textContent='有未保存的修改 · 点「保存」或 Ctrl+S'; st.classList.add('dirty'); }
    else { st.textContent='已保存'; st.classList.remove('dirty'); }
  }
  refreshNoteDirtyMark();
}

function renderNotes(){ 
  const list=$('#notesList'); if(!list) return; list.innerHTML=''; if(!BATCH.mode.notes) clearBatchBar('notes'); let notes=DATA.notes||[]; 
  if(noteSearchQuery){ notes = notes.filter(n => (n.name||'').toLowerCase().includes(noteSearchQuery) || (n.content||'').toLowerCase().includes(noteSearchQuery)); }
  const noteTime=n=>String(n.created_at||n.updated_at||'');
  notes=[...notes].sort((a,b)=> (b.pinned?1:0)-(a.pinned?1:0) || noteTime(a).localeCompare(noteTime(b)));
  const mode=!!BATCH.mode.notes;
  const allIds=notes.map(n=>n.id);
  if(mode) buildBatchBar('notes', list, allIds, {barId:'notesBatchBar', unit:'笔记', refresh:renderNotes, onDelete:async()=>{
    const ids=batchIds('notes');
    for(const id of ids){ await api('/api/notes/'+id,{method:'DELETE'}); }
    DATA.notes=(DATA.notes||[]).filter(x=>!ids.includes(x.id));
    if(activeNoteId && ids.includes(activeNoteId)){ activeNoteId=DATA.notes[0]?DATA.notes[0].id:null; noteDirty=false; }
    BATCH.sel.notes=new Set(); renderNotes(); fillNoteEditor();
  }});
  if(!notes.length){ const li=document.createElement('li'); li.className='notes-empty'; li.textContent=noteSearchQuery ? '没有找到匹配的笔记' : '还没有笔记，点「+ 新建」'; list.appendChild(li); return; }
  notes.forEach(n=>{
    const li=document.createElement('li'); li.className='note-item'+(n.id===activeNoteId?' active':'')+(n.pinned?' pinned':'')+(mode?' batch-item':''); li.dataset.id=n.id; li.title='双击重命名';
    const isDirty=(n.id===activeNoteId&&noteDirty);
    const pin=document.createElement('button'); pin.className='note-item-pin'+(n.pinned?' active':''); pin.title='📌 标记重要，置顶显示'; pin.textContent='📌';
    const nameSpan=document.createElement('span'); nameSpan.className='note-item-name'; nameSpan.textContent=(n.name||'未命名')+(isDirty?' *':'');
    if(mode) li.appendChild(batchCheckbox('notes',n.id));
    li.appendChild(pin); li.appendChild(nameSpan);
    if(isDirty){ const d=document.createElement('span'); d.className='note-item-dirty'; li.appendChild(d); }
    const delBtn=document.createElement('button'); delBtn.className='note-item-del'; delBtn.title='删除'; delBtn.textContent='✕'; if(mode) delBtn.style.display='none'; li.appendChild(delBtn);
    on(li, 'click', async e=>{
      if(e.target.closest('.note-item-pin')||e.target.closest('.batch-check')) return;
      if(mode){ await trySwitchNote(n.id); return; }
      if(e.target.closest('.note-item-del')) return; if(n.id===activeNoteId) return; await trySwitchNote(n.id);
    });
    on(li, 'dblclick', e=>{ if(mode) return; if(e.target.closest('.note-item-del')||e.target.closest('.note-item-pin')) return; startRenameNote(n); });
    on(pin,'click',async e=>{ e.stopPropagation(); await togglePin(n); });
    on(delBtn, 'click', async e=>{
        e.stopPropagation(); confirmDialog('删除笔记',`确定删除笔记「${n.name}」吗？`, async ()=>{
        await api('/api/notes/'+n.id,{method:'DELETE'}); DATA.notes=(DATA.notes||[]).filter(x=>x.id!==n.id);
        if(activeNoteId===n.id){ activeNoteId=DATA.notes[0]?DATA.notes[0].id:null; noteDirty=false; } renderNotes(); fillNoteEditor();
        });
      });
    list.appendChild(li);
  });
}
async function togglePin(n){
  const pinned=!n.pinned;
  const res=await api('/api/notes/'+n.id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({pinned})});
  if(res.ok){ n.pinned=pinned; renderNotes(); } else showMessage('操作失败',res.message||'未知错误');
}

function fillNoteEditor(){ 
  const notes=DATA.notes||[]; let n = activeNoteId ? notes.find(x=>x.id===activeNoteId) : null; 
  if(!n){ activeNoteId = notes[0]?notes[0].id:null; n = activeNoteId ? notes.find(x=>x.id===activeNoteId) : null; } 
  if(!n){ if($('#noteName')) $('#noteName').value=''; setNoteContent(''); anchorNotes={}; setDirty(false); return; }
  if($('#noteName')) $('#noteName').value = n.name || '';
  setNoteContent(n.content || '');
  renderMathIn(getNoteContentEl());
  anchorNotes = {};
  (n.anchors||[]).forEach(a=>{ anchorNotes[a.id]=a.note||''; });
  currentAnchorId = null;
  setDirty(false); 
}
async function trySwitchNote(id){ if(noteDirty){ const ok = await confirmDirty(); if(!ok) return; } activeNoteId = id; noteDraft=null; fillNoteEditor(); renderNotes(); }
function confirmDirty(){ return new Promise(resolve=>{ showMessage('提示','当前笔记有未保存修改，是否放弃？',[{text:'取消',onClick:()=>resolve(false)},{text:'放弃',primary:true,onClick:()=>resolve(true)}]); }); }
function startRenameNote(n){ const v = prompt('输入新的笔记名称：', n.name || '未命名'); if(v==null) return; const name = v.trim() || '未命名'; (async()=>{ await api('/api/notes/'+n.id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({name})}); await refresh(); renderNotes(); if(activeNoteId===n.id) fillNoteEditor(); })(); }
async function saveCurrentNote(){
  if(!activeNoteId || !$('#noteName')){ showMessage('无法保存','当前没有可保存的笔记'); return; }
  const st=$('#noteStatus'); if(st){ st.textContent='保存中…'; }
  const editor = $('#noteContent');
  try{
    const name = $('#noteName').value.trim() || '未命名';
    if(editor){ cleanupMathEditor(editor); unrenderMath(editor); }
    const content = getNoteContent();
    const anchorIds = editor ? [...editor.querySelectorAll('.note-anchor')].map(s=>s.dataset.anchorId) : [];
    const anchors = anchorIds.map(id=>({id, note: anchorNotes[id]||''}));
    const res = await api('/api/notes/'+activeNoteId,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,content,anchors})});
    if(res.ok){
      const local=(DATA.notes||[]).find(n=>n.id===activeNoteId);
      if(local){ local.name=name; local.content=content; local.anchors=anchors; if(res.note&&res.note.updated_at) local.updated_at=res.note.updated_at; }
      anchorNotes = {}; anchors.forEach(a=>{ anchorNotes[a.id]=a.note; });
      noteDraft = null;
      if(editor) renderMathIn(editor);
      noteDirty=false; if(st){ st.textContent='已保存'; st.classList.remove('dirty'); }
      renderNotes();
      showToast('已保存', '备忘录已保存到本地。');
    } else {
      if(editor) renderMathIn(editor);
      showMessage('保存失败',res.message||'未知错误');
      if(st){ st.textContent='保存失败'; st.classList.add('dirty'); }
    }
  } catch(err){
    if(editor) renderMathIn(editor);
    noteDirty=true;
    if(st){ st.textContent='保存失败'; st.classList.add('dirty'); }
    showMessage('保存失败',(err&&err.message)||'网络或数据异常');
  }
}
async function newNote(){ const res = await api('/api/notes',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:'新笔记',content:''})}); if(res.ok&&res.note){ if(!DATA.notes) DATA.notes=[]; DATA.notes.push(res.note); activeNoteId=res.note.id; noteDraft=null; renderNotes(); fillNoteEditor(); } }
async function suspendNote(){
  // 挂起：草稿留在内存暂存，不写文件；再次打开备忘录时恢复
  if(activeNoteId){
    const ed=$('#noteContent'); if(ed){ cleanupMathEditor(ed); unrenderMath(ed); }
    noteDraft = { id: activeNoteId, name: $('#noteName')?$('#noteName').value:'', content: getNoteContent(), anchors: {...anchorNotes} };
  }
  closeModal($('#notesModal'));
}

// ===== 数学符号面板 =====
const MATH_FORMULAS=[
  ['求根公式','x=\\frac{-b\\pm\\sqrt{b^2-4ac}}{2a}'],
  ['两点距离','d=\\sqrt{(x_2-x_1)^2+(y_2-y_1)^2}'],
  ['勾股定理','c=\\sqrt{a^2+b^2}'],
  ['导数定义','f\'(x)=\\lim_{h\\to0}\\frac{f(x+h)-f(x)}{h}'],
  ['定积分','\\int_a^b f(x)\\,dx=F(b)-F(a)'],
  ['分部积分','\\int u\\,dv=uv-\\int v\\,du'],
  ['泰勒展开','f(x)=\\sum_{n=0}^{\\infty}\\frac{f^{(n)}(x_0)}{n!}(x-x_0)^n'],
  ['重要极限','\\lim_{x\\to0}\\frac{\\sin x}{x}=1'],
  ['偏导数','\\frac{\\partial f}{\\partial x}'],
  ['二项式定理','(a+b)^n=\\sum_{k=0}^{n}\\binom{n}{k}a^{n-k}b^k'],
  ['分数套根号','\\frac{\\sqrt{a}+\\sqrt{b}}{2}'],
  ['积分套分数','\\int_{0}^{1} \\frac{x}{1+x^2}\\,dx'],
  ['对数套上下标','\\log_{a^{2}} b_{n}'],
  ['欧拉公式','e^{i\\pi}+1=0'],
  ['全概率公式','P(B)=\\sum_{i=1}^{n}P(A_i)P(B\\mid A_i)'],
  ['正态密度','f(x)=\\frac{1}{\\sqrt{2\\pi}\\,\\sigma}e^{-\\frac{(x-\\mu)^2}{2\\sigma^2}}'],
  ['傅里叶级数','f(x)=a_0+\\sum_{n=1}^{\\infty}\\left(a_n\\cos nx+b_n\\sin nx\\right)'],
  ['拉格朗日中值','f\'(\\xi)=\\frac{f(b)-f(a)}{b-a}'],
  ['克莱姆法则','x_i=\\frac{\\det A_i}{\\det A}'],
  ['二阶行列式','\\begin{vmatrix}a & b\\\\ c & d\\end{vmatrix}=ad-bc'],
  ['矩阵乘法','\\begin{pmatrix}a & b\\\\ c & d\\end{pmatrix}\\begin{pmatrix}x\\\\ y\\end{pmatrix}=\\begin{pmatrix}ax+by\\\\ cx+dy\\end{pmatrix}'],
  ['分段函数','f(x)=\\begin{cases}x^2, & x\\ge 0\\\\ -x, & x<0\\end{cases}'],
  ['方程组','\\begin{cases}2x+y=3\\\\ x-y=0\\end{cases}'],
  ['垂直条件','\\vec{a}\\perp\\vec{b}\\iff \\vec{a}\\cdot\\vec{b}=0'],
  ['向量夹角','\\cos\\theta=\\frac{\\vec{a}\\cdot\\vec{b}}{\\lvert\\vec{a}\\rvert\\,\\lvert\\vec{b}\\rvert}'],
  ['点到直线距离','d=\\frac{\\lvert Ax_0+By_0+C\\rvert}{\\sqrt{A^2+B^2}}'],
  ['等比求和','S_n=\\frac{a_1(1-q^n)}{1-q}\\quad(q\\neq1)'],
  ['排列组合','C_n^m=\\frac{n!}{m!(n-m)!}'],
  ['均值不等式','\\frac{a+b}{2}\\ge\\sqrt{ab}\\quad(a,b>0)']
];
const MATH_LIMITS=[
  ['分数 a/b','\\frac{a}{b}'],
  ['根号 √a','\\sqrt{a}'],
  ['n次根 ⁿ√a','\\sqrt[n]{a}'],
  ['上标 aˣ','a^{x}'],
  ['下标 aₓ','a_{x}'],
  ['上下标 aˣᵧ','a_{y}^{x}'],
  ['代入 |₀¹','\\big|_{0}^{1}'],
  ['定积分 ∫₀¹','\\int_{0}^{1} f(x)\\,dx'],
  ['求和 ∑','\\sum_{n=0}^{\\infty}'],
  ['连乘 ∏','\\prod_{i=1}^{n}'],
  ['极限 limₓ→ₐ','\\lim_{x\\to a}'],
  ['对数 logₐb','\\log_{a} b'],
  ['自然对数 ln','\\ln x'],
  ['常用对数 lg','\\lg x'],
  ['正弦 sin','\\sin x'],
  ['余弦 cos','\\cos x'],
  ['正切 tan','\\tan x'],
  ['绝对值 |x|','\\lvert x\\rvert'],
  ['范数 ‖x‖','\\lVert x\\rVert'],
  ['取整 ⌊x⌋','\\lfloor x\\rfloor'],
  ['上划线 ā','\\overline{a}'],
  ['向量 a⃗','\\vec{a}'],
  ['组合数 C','\\binom{n}{k}'],
  ['导数 f′','f\'(x)'],
  ['二阶导','f\'\'(x)'],
  ['偏导 ∂','\\frac{\\partial z}{\\partial x}'],
  ['梯度 ∇','\\nabla f'],
  ['积分号 ∫','\\int_{a}^{b}'],
  ['二重积分 ∬','\\iint_{D}'],
  ['三重积分 ∭','\\iiint_{\\Omega}'],
  ['曲线积分 ∮','\\oint_{L}'],
  ['连分式','\\cfrac{1}{1+\\cfrac{1}{1+x}}']
];
// 2×2 / 3×3 矩阵与常见结构，插入后直接进源码弹窗继续补内容
const MATH_STRUCTS=[
  ['2×2 矩阵','\\begin{pmatrix}a & b\\\\ c & d\\end{pmatrix}'],
  ['3×3 矩阵','\\begin{pmatrix}a_{11} & a_{12} & a_{13}\\\\ a_{21} & a_{22} & a_{23}\\\\ a_{31} & a_{32} & a_{33}\\end{pmatrix}'],
  ['行列式','\\begin{vmatrix}a & b\\\\ c & d\\end{vmatrix}'],
  ['分段函数','\\begin{cases}x^2, & x\\ge0\\\\ -x, & x<0\\end{cases}'],
  ['对齐多行','\\begin{aligned}a&=b+c\\\\ &=d\\end{aligned}'],
  ['方程组','\\begin{cases}2x+y=3\\\\ x-y=0\\end{cases}'],
  ['上下括号','\\overbrace{a+b+c}^{n}'],
  ['下括号','\\underbrace{a+b+c}_{n}'],
  ['极限下标','\\lim_{n\\to\\infty}a_n'],
  ['大分数','\\dfrac{a}{b}']
];
const MATH_SYMBOLS=[
  {title:'希腊字母', chars:'α β γ δ ε ζ η θ ι κ λ μ ν ξ π ρ σ τ υ φ χ ψ ω Γ Δ Θ Λ Ξ Π Σ Φ Ψ Ω'.split(' ')},
  {title:'运算与关系', chars:'× ÷ ± ∓ · ∝ ≈ ≠ ≡ ≤ ≥ ≪ ≫ √ ∛ ∜ ∞ ‖'.split(' ')},
  {title:'绝对值', action:'abs'},
  {title:'微积分符号', chars:'∫ ∬ ∭ ∮ ∂ ∇ ′ ″'.split(' ')},
  {title:'集合与逻辑', chars:'∈ ∉ ⊂ ⊃ ⊆ ⊇ ∪ ∩ ∅ ∀ ∃ ∴ ∵ ¬ ∧ ∨'.split(' ')},
  {title:'箭头', chars:'→ ← ↔ ↑ ↓ ⇒ ⇔ ↦ ⟶ ⟹'.split(' ')},
  {title:'几何与角度', chars:'∠ ⊥ ∥ ° ⊙ ⌒ △ □ ⇒ ⇌'.split(' ')},
  {title:'常用标注', chars:'± ≈ ≅ ∼ ≡ ≜ △ ∠ ⊿ ° ′ ″ ✔ ✘'.split(' ')},
  {title:'关系补充', chars:'≮ ≯ ≤ ≥ ≠ ≐ ≙ ⊄ ⊅ ∴ ∵'.split(' ')}
];
let mathTarget=null;
let mathRange=null; // 记录正文里的光标范围，防止打开公式面板后插入位置丢失
function mathSymPreview(tex, display, prevEl, errEl){
  if(!prevEl) return;
  const t=(tex||'').trim();
  if(!t){ prevEl.textContent='预览区'; prevEl.classList.add('empty'); if(errEl){ errEl.textContent=''; errEl.style.display='none'; } return; }
  prevEl.classList.remove('empty');
  if(window.katex){
    try{ prevEl.innerHTML=window.katex.renderToString(t,{displayMode:!!display,throwOnError:false,strict:false}); }
    catch(e){ prevEl.textContent=t; }
  } else { prevEl.textContent=(display?'$$':'$')+t+(display?'$$':'$'); }
  if(errEl){
    const err=mathTexError(t, display);
    if(err){ errEl.textContent='⚠ '+err; errEl.style.display='block'; }
    else { errEl.textContent=''; errEl.style.display='none'; }
  }
}
// 把面板里点选的片段写入正文；若目标在公式内则并入源码弹窗
function mathInsert(tex, display){
  const target=mathTarget||$('#noteContent');
  if(!target){ showMessage('提示','请先点击正文再插入公式'); return; }
  insertTextAtEditor(target,(display?'$$':'$')+tex+(display?'$$':'$'));
  mathPushRecent(tex, display);
}
// ===== 最近使用的公式（浏览器本地保存，仅本机可见）=====
const MATH_RECENT_KEY='sf_math_recent';
function mathGetRecent(){
  try{ const v=JSON.parse(localStorage.getItem(MATH_RECENT_KEY)||'[]'); return Array.isArray(v)?v:[]; }
  catch(e){ return []; }
}
function mathPushRecent(tex, display){
  const t=(tex||'').trim();
  if(!t) return;
  try{
    let list=mathGetRecent().filter(x=>x && x.tex!==t);
    list.unshift({tex:t, display:!!display});
    list=list.slice(0,10);
    localStorage.setItem(MATH_RECENT_KEY, JSON.stringify(list));
  }catch(e){}
}
function renderMathSymRecent(){
  const body=$('#mathSymBody'); if(!body) return;
  const list=mathGetRecent(); if(!list.length) return;
  const grp=document.createElement('div'); grp.className='math-sym-group';
  grp.dataset.group='1';
  const t=document.createElement('div'); t.className='math-sym-title'; t.textContent='最近使用'; grp.appendChild(t);
  const grid=document.createElement('div'); grid.className='math-sym-grid math-formula-grid';
  list.forEach(item=>{
    const b=document.createElement('button'); b.type='button';
    b.style.gridColumn='span 4';
    if(window.katex){
      try{ b.innerHTML=window.katex.renderToString(item.tex,{displayMode:false,throwOnError:false,strict:false}); }
      catch(e){ b.textContent=item.tex; }
    } else { b.textContent=item.tex; }
    b.dataset.search=item.tex.toLowerCase();
    b.title=item.tex;
    b.classList.add('math-recent-btn');
    on(b,'mousedown',e=>e.preventDefault());
    on(b,'click',()=>mathInsert(item.tex, item.display));
    grid.appendChild(b);
  });
  grp.appendChild(grid);
  // 保持「输入框 → 搜索框 → 最近使用 → 模板」的顺序
  body.insertBefore(grp, body.children[2] || null);
}
function renderMathSym(){
  const body=$('#mathSymBody'); if(!body) return; body.innerHTML='';
  const head=$('#mathSymHead');
  if(head) head.textContent='公式编辑器（输入 LaTeX 或点选模板与符号，插入后点公式可继续修改）';

  // ---- 自定义公式：输入 + 实时预览 + 语法提示 ----
  const cgrp=document.createElement('div'); cgrp.className='math-sym-group math-custom-group';
  const ct=document.createElement('div'); ct.className='math-sym-title'; ct.textContent='输入 LaTeX（实时预览）'; cgrp.appendChild(ct);
  const cin=document.createElement('textarea'); cin.id='mathCustomInput'; cin.className='math-edit-input'; cin.rows=2;
  cin.spellcheck=false; cin.autocomplete='off'; cin.placeholder='如 \\frac{a}{b}、x^2+y_1、\\int_0^1 f(x)\\,dx';
  cgrp.appendChild(cin);
  const cprev=document.createElement('div'); cprev.className='math-edit-preview math-sym-preview empty'; cprev.textContent='预览区'; cgrp.appendChild(cprev);
  const cerr=document.createElement('div'); cerr.className='math-edit-err'; cerr.style.display='none'; cgrp.appendChild(cerr);
  const insertCustom=(display)=>{
    const tex=(cin.value||'').trim().replace(/^\$+|\$+$/g,'');
    if(!tex){ showMessage('提示','请先输入 LaTeX 公式'); return; }
    mathInsert(tex, display);
    cin.value=''; mathSymPreview('', false, cprev, cerr);
    cin.focus();
  };
  const cgrid=document.createElement('div'); cgrid.className='math-sym-grid';
  const cb1=document.createElement('button'); cb1.type='button'; cb1.textContent='插入行内 $…$'; cb1.style.gridColumn='span 4';
  on(cb1,'mousedown',e=>e.preventDefault());
  on(cb1,'click',()=>insertCustom(false));
  const cb2=document.createElement('button'); cb2.type='button'; cb2.textContent='插入块级 $$…$$'; cb2.style.gridColumn='span 4';
  on(cb2,'mousedown',e=>e.preventDefault());
  on(cb2,'click',()=>insertCustom(true));
  cgrid.appendChild(cb1); cgrid.appendChild(cb2); cgrp.appendChild(cgrid);
  on(cin,'input',()=>mathSymPreview(cin.value,false,cprev,cerr));
  on(cin,'keydown',e=>{ if(e.key==='Enter' && !e.shiftKey){ e.preventDefault(); insertCustom(false); } });
  body.appendChild(cgrp);

  // ---- 搜索过滤 ----
  const sgrp=document.createElement('div'); sgrp.className='math-sym-group';
  const sin=document.createElement('input'); sin.type='text'; sin.id='mathSymSearch'; sin.className='math-edit-input'; sin.spellcheck=false;
  sin.placeholder='搜索公式或符号（如 积分、矩阵、sin、分式）';
  sgrp.appendChild(sin); body.appendChild(sgrp);

  function addGroup(title, items, opts){
    const o=opts||{};
    const grp=document.createElement('div'); grp.className='math-sym-group'; grp.dataset.group='1';
    const t=document.createElement('div'); t.className='math-sym-title'; t.textContent=title; grp.appendChild(t);
    const grid=document.createElement('div'); grid.className='math-sym-grid'+(o.narrow?' math-formula-grid':'');
    items.forEach(it=>{
      const b=document.createElement('button'); b.type='button'; b.textContent=it.label;
      b.dataset.search=(it.label+' '+(it.tex||'').toLowerCase()).toLowerCase();
      if(o.narrow) b.style.gridColumn='span 4';
      if(it.tex) b.title=it.tex;
      on(b,'mousedown',e=>e.preventDefault());
      on(b,'click',()=>{ if(o.onPick) o.onPick(it); else mathInsert(it.tex, false); });
      grid.appendChild(b);
    });
    grp.appendChild(grid); body.appendChild(grp);
    return grp;
  }

  // ---- 结构模板 ----
  addGroup('结构与模板（矩阵 / 分段 / 方程组）', MATH_STRUCTS.map(([label,tex])=>({label,tex})), {
    narrow:true, onPick: it=>mathInsert(it.tex, true)
  });
  // ---- 上下标与常用函数 ----
  addGroup('上下标与常用函数', MATH_LIMITS.map(([label,tex])=>({label,tex})), {narrow:true});
  // ---- 常用公式 ----
  addGroup('常用公式', MATH_FORMULAS.map(([label,tex])=>({label,tex})), {narrow:true});
  // ---- 符号分组 ----
  MATH_SYMBOLS.forEach(g=>{
    if(g.action==='abs'){
      addGroup(g.title, [{label:'| a-b |', tex:'\\lvert a-b\\rvert'},{label:'|x| 行内', tex:'\\lvert x\\rvert'}], {narrow:true});
      return;
    }
    addGroup(g.title, g.chars.map(ch=>({label:ch, tex:ch, raw:true})), {
      onPick: it=>{
        // 单个符号直接以 Unicode 写入正文，纯文本里也能正常显示
        const target=mathTarget||$('#noteContent');
        if(!target) return;
        insertTextAtEditor(target, it.label);
      }
    });
  });

  // 过滤：按标签与 LaTeX 关键词过滤按钮
  on(sin,'input',()=>{
    const q=sin.value.trim().toLowerCase();
    body.querySelectorAll('[data-group]').forEach(grp=>{
      let hit=0;
      grp.querySelectorAll('button').forEach(b=>{
        const ok=!q || (b.dataset.search||'').indexOf(q)>=0;
        b.style.display=ok?'':'none';
        if(ok) hit++;
      });
      grp.style.display=(!q||hit>0)?'':'none';
    });
  });
}
// 把文本节点内残留的 \n 拆成 <br>，让存量连排段落能重新按行分段
function splitEditorNewlines(ed){
  const walker=document.createTreeWalker(ed, NodeFilter.SHOW_TEXT, null);
  const nodes=[]; let n;
  while(n=walker.nextNode()) nodes.push(n);
  nodes.forEach(node=>{
    if(!node.nodeValue || node.nodeValue.indexOf('\n')<0) return;
    if(node.nodeValue.indexOf('$')>=0) return; // 公式源码不拆行，避免破坏 LaTeX
    const parent=node.parentNode; if(!parent) return;
    const parts=node.nodeValue.split('\n');
    parts.forEach((part,i)=>{
      if(i>0) parent.insertBefore(document.createElement('br'), node);
      parent.insertBefore(document.createTextNode(part), node);
    });
    parent.removeChild(node);
  });
}
// 按 \n 拆行插入：文本行 + <br> 序列；range 存在则在光标后插入，否则追加到末尾
function insertMultilineAt(editor, range, text){
  const lines=String(text).split('\n');
  let last=null;
  lines.forEach((line,i)=>{
    if(line){
      const t=document.createTextNode(line);
      if(range){ range.insertNode(t); range.setStartAfter(t); }
      else editor.appendChild(t);
      last=t;
    }
    if(i<lines.length-1){
      const br=document.createElement('br');
      if(range){ range.insertNode(br); range.setStartAfter(br); }
      else editor.appendChild(br);
      last=br;
    }
  });
  return last;
}
function insertTextAtEditor(editor,text){
  if(!editor) return;
  editor.focus();
  let sel=window.getSelection();
  // 之前通过公式面板操作时焦点可能离开正文，这里恢复原光标位置
  const inEditor = sel && sel.rangeCount && sel.anchorNode && editor.contains(sel.anchorNode);
  if(!inEditor){
    if(editor === mathTarget && mathRange && editor.contains(mathRange.startContainer)){
      try{ sel.removeAllRanges(); sel.addRange(mathRange); }catch(e){}
    } else {
      const r=document.createRange();
      r.selectNodeContents(editor); r.collapse(false);
      sel.removeAllRanges(); sel.addRange(r);
    }
  }
  let fNode=null;
  if(sel && sel.rangeCount && sel.anchorNode && editor.contains(sel.anchorNode)){
    const parent=sel.anchorNode.parentElement;
    if(parent && parent.closest && parent.closest('.math-formula')) fNode=parent.closest('.math-formula');
  }
  if(fNode){
    // 光标在公式内：不破坏已渲染结构，把片段并入源码并打开源码弹窗，便于在花括号内嵌套
    const inner=text.replace(/^\$\$?/,'').replace(/\$\$?$/,'');
    const cur=fNode.getAttribute('data-tex')||'';
    openMathEditPop(fNode);
    const input=$('#mathEditInput');
    if(input){ input.value=cur+inner; renderEditPreview(); }
    setDirty(true);
    return;
  } else if(sel && sel.rangeCount && editor.contains(sel.anchorNode)){
    const range=sel.getRangeAt(0);
    range.deleteContents();
    const last=insertMultilineAt(editor, range, text);
    if(last){ range.setStartAfter(last); range.collapse(true); sel.removeAllRanges(); sel.addRange(range); }
  } else {
    const last=insertMultilineAt(editor, null, text);
    if(sel && last){ const r=document.createRange(); r.selectNodeContents(last); r.collapse(false); sel.removeAllRanges(); sel.addRange(r); }
  }
  editor.dispatchEvent(new Event('input',{bubbles:true}));
  if(text.indexOf('$')>=0){
    renderMathIn(editor);
    const spans=editor.querySelectorAll('.math-formula');
    const last=spans[spans.length-1];
    if(last && sel){
      const r=document.createRange(); r.setStartAfter(last); r.collapse(true);
      sel.removeAllRanges(); sel.addRange(r);
    }
  }
  cleanupMathEditor(editor);
  setDirty(true);
}
function applySupSub(editor,kind){
  if(!editor) return;
  editor.focus();
  const sel=window.getSelection();
  if(!sel.rangeCount || sel.isCollapsed || !editor.contains(sel.anchorNode)){
    showMessage('提示','请先选中要设为'+(kind==='sup'?'上标':'下标')+'的文字'); return;
  }
  const anchor=sel.anchorNode;
  const fNode=anchor&&anchor.parentElement&&anchor.parentElement.closest?anchor.parentElement.closest('.math-formula'):null;
  if(fNode){ showMessage('提示','公式内的上下标请在源码弹窗中用 ^{} 或 _{} 编写'); openMathEditPop(fNode); return; }
  document.execCommand(kind==='sup'?'superscript':'subscript', false, null);
  // 结束上下标格式延续：光标移到格式元素之外的普通位置，后续输入不再落在上/下标里
  const sel2=window.getSelection();
  let fmtEl=null;
  if(sel2&&sel2.rangeCount){ const an=sel2.anchorNode; fmtEl=an&&an.parentElement&&an.parentElement.closest?an.parentElement.closest('sup,sub'):null; }
  const anchorNode=document.createTextNode('');
  if(fmtEl&&fmtEl.parentNode){ fmtEl.parentNode.insertBefore(anchorNode,fmtEl.nextSibling); } else { editor.appendChild(anchorNode); }
  const r=document.createRange(); r.setStartAfter(anchorNode); r.collapse(true);
  sel2.removeAllRanges(); sel2.addRange(r);
  cleanupMathEditor(editor);
  editor.dispatchEvent(new Event('input',{bubbles:true}));
  setDirty(true); soundClick();
}
function openMathSymPanel(btn,target){
  mathTarget=target||mathTarget||$('#noteContent');
  renderMathSym(); renderMathSymRecent();
  const panel=$('#mathSymPanel'); panel.style.display='block';
  let top=80, left=Math.max(8,window.innerWidth-380);
  if(btn && typeof btn.getBoundingClientRect==='function'){
    const r=btn.getBoundingClientRect();
    top=r.bottom+8; left=r.left;
    if(top+420>window.innerHeight) top=Math.max(8,r.top-400);
    if(left+380>window.innerWidth) left=window.innerWidth-390;
  }
  panel.style.top=Math.max(8,top)+'px'; panel.style.left=Math.max(8,left)+'px';
  const cin=$('#mathCustomInput');
  if(cin) setTimeout(()=>{ try{ cin.focus(); }catch(e){} },0);
}
function closeMathSymPanel(){ const p=$('#mathSymPanel'); if(p) p.style.display='none'; }

// ===== 锚点批注 =====
function makeAnchorId(){ return Date.now().toString(36) + Math.random().toString(36).slice(2,7); }
function openAnchorModal(id){
  currentAnchorId = id;
  anchorDraft = anchorNotes[id] || '';
  const box = $('#anchorContent'); if(box){ box.innerHTML = anchorDraft; renderMathIn(box); }
  openModal('#anchorModal');
}
function commitAnchorDraft(){
  if(!currentAnchorId) return;
  const box=$('#anchorContent'); if(!box) return;
  unrenderMath(box);
  anchorNotes[currentAnchorId] = box.innerHTML;
  renderMathIn(box);
}
function closeAnchorModal(keepDraft){
  if(keepDraft) commitAnchorDraft();
  closeModal($('#anchorModal'));
  currentAnchorId = null; currentAnchorObj = null; anchorDraft = '';
}
function saveAnchorNote(){ commitAnchorDraft(); setDirty(true); soundClick(); closeAnchorModal(true); }
function insertAnchorAt(clientX, clientY){
  const editor = $('#noteContent'); if(!editor) return;
  const id = makeAnchorId();
  anchorNotes[id] = '';
  const sp = document.createElement('span');
  sp.className = 'note-anchor'; sp.contentEditable = 'false'; sp.dataset.anchorId = id; sp.textContent = '🖊';
  let range = null;
  if(clientX != null){
    try{ range = document.caretRangeFromPoint(clientX, clientY); }catch(e){ range = null; }
  }
  if(!range || !editor.contains(range.commonAncestorContainer)){
    const sel = window.getSelection();
    if(sel && sel.rangeCount && editor.contains(sel.anchorNode)){ range = sel.getRangeAt(0); }
    else { range = document.createRange(); range.selectNodeContents(editor); range.collapse(false); }
  }
  range.collapse(true);
  try{ range.insertNode(sp); }catch(e){ editor.appendChild(sp); }
  setDirty(true); soundClick();
}

function renderTrBilingual(){
  const body = $('#trBody'); if(!body) return;
  const out = window._lastTranslation || [];
  body.innerHTML = '';
  out.forEach(x => {
    if(!x) return;
    if(!(x.src || '').trim() && !(x.dst || '').trim()) return;
    const pair = document.createElement('div'); pair.className = 'tr-pair';
    const src = document.createElement('div'); src.className = 'tr-src';
    src.innerHTML = `<span class="tr-src-tag">【原文】</span><div class="tr-line">${escapeHtml(x.src || '')}</div>`;
    const dst = document.createElement('div'); dst.className = 'tr-dst';
    dst.innerHTML = `<span class="tr-src-tag">【译文】</span><div class="tr-line">${escapeHtml(x.dst || '')}</div>`;
    pair.appendChild(src); pair.appendChild(dst);
    body.appendChild(pair);
  });
}

// 翻译用纯文本：克隆编辑器，先把公式 span 还原为 $tex$ 源码、展开锚点标记，再剥离 HTML，避免公式/标签被切碎误译
function _notePlainTextForTranslate(){
  const el = getNoteContentEl();
  if(!el) return '';
  const clone = el.cloneNode(true);
  clone.querySelectorAll('.math-formula').forEach(sp=>{
    const tex=(sp.getAttribute('data-tex')||'').trim();
    if(!tex){ if(sp.parentNode) sp.parentNode.removeChild(sp); return; }
    const wrap=sp.classList.contains('math-display')?'$$':'$';
    if(sp.parentNode) sp.parentNode.replaceChild(document.createTextNode(wrap+tex+wrap), sp);
  });
  clone.querySelectorAll('.note-anchor').forEach(a=>{
    while(a.firstChild){ a.parentNode.insertBefore(a.firstChild, a); }
    if(a.parentNode) a.parentNode.removeChild(a);
  });
  return (clone.innerHTML||'').replace(/<[^>]+>/g,'\n').replace(/\n+/g,'\n').trim();
}

async function doTranslate(){
  if(translating) return;
  const text = _notePlainTextForTranslate();
  if(!text){ showMessage('提示','笔记内容为空。'); return; }

  const targetLang = $('#targetLang') ? $('#targetLang').value : 'auto'; const apiKey = getApiKey(); const lines = text.split('\n');
  const out = new Array(lines.length); window._lastTranslation = out;
  translating = true; if($('#translateBtn')) { $('#translateBtn').disabled = true; $('#translateBtn').textContent = '翻译中…'; }
  if($('#trTitle')) $('#trTitle').textContent = '翻译（' + (targetLang==='auto'?'自动':targetLang) + '）'; if($('#translateResult')) $('#translateResult').style.display = 'flex';
  const progEl = $('#trProgress');
  const total = lines.filter(l=>l.trim()).length;
  let okCount = 0, failCount = 0, done = 0;
  const renderProgress = () => {
    if(!progEl) return;
    progEl.textContent = translating ? `翻译中 ${done}/${total}` : `完成：成功 ${okCount}，失败 ${failCount}`;
  };
  renderTrBilingual(); renderProgress();
  const jobs = [];
  lines.forEach((line, i) => {
    if(!line.trim()){ out[i] = {src: line, dst: line}; return; }
    jobs.push({line, i});
  });
  let qi = 0;
  async function worker(){
    while(qi < jobs.length){
      const {line, i} = jobs[qi++];
      try{
        const res = await api('/api/translate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:line,targetLang,apiKey})});
        if(res.ok){ out[i] = {src:line, dst:res.text, source:res.source}; okCount++; }
        else{ out[i] = {src:line, dst:'[翻译失败] '+line}; failCount++; }
      }catch(e){ out[i] = {src:line, dst:'[翻译异常] '+line}; failCount++; }
      done++; renderTrBilingual(); renderProgress();
    }
  }
  const CONCURRENCY = 3;
  await Promise.all(Array.from({length: Math.min(CONCURRENCY, jobs.length)}, worker));
  translating = false; if($('#translateBtn')) { $('#translateBtn').disabled = false; $('#translateBtn').textContent = '逐行翻译'; }
  renderProgress();
  if($('#noteStatus')) $('#noteStatus').textContent = `翻译完成：成功 ${okCount} 行，失败 ${failCount} 行`;
}
function trApply(mode){
  const out = window._lastTranslation; if(!out||!out.length) return; 
  const content = getNoteContent();
  const isRich = content.includes('<');

  if (isRich && mode !== 'append') {
    if (!confirm('当前笔记包含格式或颜色标注，替换操作会丢失原有格式。是否继续？')) return;
  }

  if(mode==='pure'){
    setNoteContent(out.map(x=>escapeHtml(x.dst)).join('<br>'));
  } else if(mode==='both'){
    const html = out.map(x=>`【原文】<br>${escapeHtml(x.src)}<br>【译文】<br>${escapeHtml(x.dst)}`).join('<br><br>');
    setNoteContent(html);
  } else if(mode==='append'){
    const txt = out.map(x=>`【原文】<br>${escapeHtml(x.src)}<br>【译文】<br>${escapeHtml(x.dst)}`).join('<br><br>');
    setNoteContent(content + '<br><br>--- 翻译 ---<br>' + txt);
  }
  setDirty(true);
}

// ==================== 进制转化 ====================
function radixHint(){ if(!$('#radixBase') || !$('#radixHint')) return; const base = parseInt($('#radixBase').value,10); const map = {2:'0 1',8:'0 1 2 3 4 5 6 7',10:'0 1 2 3 4 5 6 7 8 9',16:'0-9 A-F'}; $('#radixHint').textContent = '允许字符：' + (map[base]||''); }
function radixConvert(){
  const raw = $('#radixValue') ? $('#radixValue').value.trim() : ''; const base = $('#radixBase') ? parseInt($('#radixBase').value,10) : 10; const box = $('#radixResults'); if(!box) return; box.innerHTML='';
  if(!raw) return;
  let n;
  try{ if(!/^-?[0-9a-fA-F]+$/.test(raw)) throw new Error('非法字符'); n = parseInt(raw, base); if(isNaN(n)) throw new Error('无法解析'); }
  catch(e){ box.innerHTML = `<div class="radix-row"><span class="radix-val" style="color:#f87171;">解析失败：${escapeHtml(e.message)}</span></div>`; return; }
  const rows = [{k:'二进制',v:n.toString(2)},{k:'八进制',v:n.toString(8)},{k:'十进制',v:n.toString(10)},{k:'十六进制',v:n.toString(16).toUpperCase()}];
  box.innerHTML = rows.map(r=>`<div class="radix-row"><span class="radix-key">${r.k}</span><span class="radix-val">${escapeHtml(r.v)}</span></div>`).join('');
}

// ==================== 整合包与右侧 Dock ====================
async function loadSoftware(force) { if (!force && SOFTWARE.length) return SOFTWARE; const res = await api('/api/software/list'); if (res.ok && Array.isArray(res.items)) { SOFTWARE = res.items; SOFT_CATS = res.cats || []; SOFT_HIDDEN = res.hidden || []; } return SOFTWARE; }
function addOpenApp(app) { if (!app || !app.id) return; if (!openApps.find(a => a.id === app.id)) openApps.push(app); if (openApps.length > 8) openApps.shift(); activeAppDockId = app.id; renderRightDock(); }
function removeOpenApp(id) { openApps = openApps.filter(a => a.id !== id); if (activeAppDockId === id) activeAppDockId = openApps.length ? openApps[openApps.length - 1].id : null; renderRightDock(); }
async function syncOpenAppsHealth(){
  const local = openApps.filter(a => a.type === 'exe');
  if (!local.length || syncOpenAppsHealth.busy) return;
  syncOpenAppsHealth.busy = true;
  try {
    const res = await api('/api/software/health', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({ids: local.map(a=>a.id)}) });
    if (res && res.ok && res.alive) local.forEach(a => { if (res.alive[a.id] === false) removeOpenApp(a.id); });
  } finally { syncOpenAppsHealth.busy = false; }
}
async function activateLocalApp(app){
  const f = await api('/api/software/focus', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({id:app.id}) });
  if (f.ok) { showMessage('已切回', `「${app.name}」窗口已前置。`); return; }
  // 检测不到运行窗口：先尝试拉起启动；启动成功保留右栏图标
  await _releaseTopForExternal();
  const l = await api('/api/software/launch', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({id:app.id}) });
  if (l && l.ok) { showMessage('已启动', `「${app.name}」已启动。`); return; }
  // 真正启动失败：再移除图标
  removeOpenApp(app.id);
  if (l && l.message) showMessage('启动失败', l.message);
}
async function activateOpenApp(id) {
  const app = openApps.find(a => a.id === id); if (!app) return; activeAppDockId = id; renderRightDock();
  // 网页条目：打开时自动把网页面板复位到屏幕中间
  if (app.url) { openWebview(app.url, app.name, app.id); return; }
  if (app.type === 'folder') {
    await _releaseTopForExternal();
    const r = await api('/api/software/launch', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({id:app.id}) });
    if (r.ok) showMessage('已打开', `「${app.name}」已在资源管理器打开。`);
    else showMessage('打开失败', r.message || '未知错误');
    return;
  }
  // 本地 exe / bat / cmd 及兜底类型：先切回已运行窗口，检测不到则直接移除图标
  await activateLocalApp(app);
}
// 右栏顶部快捷合集：AI 工作台（预留工作流）/ 桌宠合集 / 便利贴合集
const HUBS=[
  {id:'ai-workflow', icon:'🤖', name:'AI工作台', empty:'AI 工作台为预留入口，后续将接入快速工作流。', match:null},
  {id:'pet', icon:'🐾', name:'桌宠合集', empty:'暂无桌宠 / 挂件条目，可从「整合包软件」扫描导入。', match:/桌宠|宠物|宠伴|shimeji|live2d|pet|挂件|桌面宠物/i},
  {id:'notes', icon:'📝', name:'便利贴合集', empty:'暂无便利贴条目；内置备忘录可在 Tab 快捷轮盘的「备忘录」打开。', match:/便利贴|便签|sticky\s?note|sticky notes/i},
  {id:'office', icon:'💼', name:'办公区', office:true, empty:'', match:null}
];
function hubItems(h){
  if(!DATA||!DATA.apps) return [];
  // 合集只收录手动归属的条目，不再按名称/路径正则自动归类，避免应用扎堆
  return DATA.apps.filter(a=> a.hub===h.id);
}
function ensureHubPop(){ let pop=$('#hubPop'); if(!pop){ pop=document.createElement('div'); pop.id='hubPop'; pop.className='hub-pop'; document.body.appendChild(pop);
    pop.addEventListener('click',e=>{
      const h=HUBS.find(x=>x.id===pop.dataset.hubId); if(!h) return;
      const add=e.target.closest('.hub-pop-add');
      const close=e.target.closest('.hub-pop-close');
      const del=e.target.closest('.hp-del');
      const item=e.target.closest('.hub-pop-item');
      if(add){ e.stopPropagation(); openAddAppForHub(h.id); }
      else if(close){ e.stopPropagation(); closeHubPop(); }
      else if(del){ e.stopPropagation(); removeHubItem(del.dataset.del); }
      else if(item){
        const app=DATA&&DATA.apps.find(a=>a.id===item.dataset.appid); if(!app) return;
        // 合集条目对齐办公区：只拉起软件/网页，不在右栏生成停靠条目
        if(app.type==='url'||app.url){ openWebview(app.url, app.name, app.id); return; }
        e.stopPropagation();
        (async()=>{
          await _releaseTopForExternal();
          const r=await api('/api/software/launch',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:app.id})});
          if(!r.ok) showMessage('启动失败', r.message||'未知错误');
        })();
      }
    });
  } return pop; }
function removeHubItem(appId){
  const app=(DATA&&DATA.apps||[]).find(a=>a.id===appId);
  const label=app?app.name:'该条目';
  confirmDialog('从合集移除',`确定把「${label}」从合集移除吗？`, async ()=>{
    await api('/api/apps/'+appId,{method:'DELETE'});
    await refresh();
    if(activeHubId) openHubPop(activeHubId);
  });
}
function closeHubPop(){ activeHubId=null; const pop=$('#hubPop'); if(pop) pop.classList.remove('show'); renderRightDock(); lowerShell(); }
function openHubPop(id){
  const h=HUBS.find(x=>x.id===id); if(!h) return;
  const pop=ensureHubPop(); const items=hubItems(h);
  const itemsHtml=items.map(it=>{
    const cv=it.cover?` style="background-image:url('${escapeHtml(it.cover)}')"`:'';
    const fallback=it.type==='url'?'🌐':(it.type==='folder'?'📁':(it.type==='exe'?'🖥️':(it.type==='bat'||it.type==='cmd'?'⚙️':'📦')));
    const ic=it.cover?'':escapeHtml(it.icon||fallback);
    return `<div class="hub-pop-item" data-appid="${it.id}"><span class="hp-cover"${cv}>${ic}</span><span class="hp-label">${escapeHtml(it.name)}</span><button type="button" class="hp-del" data-del="${it.id}" title="从合集移除">✕</button></div>`;
  }).join('');
  const emptyHtml=items.length?'':`<div class="hub-pop-empty">${escapeHtml(h.empty)}</div>`;
  pop.innerHTML=`<div class="hub-pop-head"><span class="hub-pop-title">${h.icon} ${escapeHtml(h.name)}</span><button type="button" class="hub-pop-close" id="hubPopClose" title="关闭">✕</button></div><div class="hub-pop-list">${emptyHtml}${itemsHtml}<button type="button" class="hub-pop-add" id="hubPopAdd" title="添加到此合集">＋ 添加</button></div>`;
  pop.dataset.hubId=h.id;
  const btn=document.querySelector(`.hub-btn[data-hub="${id}"]`);
  if(btn){ const r=btn.getBoundingClientRect(); pop.style.top=Math.max(8,r.top-6)+'px'; }
  pop.classList.add('show');
  raiseShell();
}
function openAddAppForHub(hubId){
  pendingHub=hubId;
  closeHubPop();
  tempCoverUrl='';
  if($('#hubAddName')) $('#hubAddName').value='';
  if($('#hubAddPath')) $('#hubAddPath').value='';
  if($('#hubAddType')) $('#hubAddType').value='exe';
  if($('#hubAddHub')) $('#hubAddHub').value=hubId||'';
  const hint=$('#hubAddCoverHint'); if(hint) hint.textContent='未选择封面';
  hubAddBindings();
  openModal('#hubAddModal');
}
function toggleHub(id){
  if(activeHubId===id){ closeHubPop(); return; }
  activeHubId=id; renderRightDock(); openHubPop(id);
}
// ==================== 面板挂起 / 恢复 / 彻底关闭 ====================
const PANEL_META = {
  notesModal:{icon:'📝',title:'备忘录'}, profileModal:{icon:'👤',title:'个人资料'},
  settingsModal:{icon:'⚙️',title:'设置'}, softwareModal:{icon:'📦',title:'软件中心'},
  menuModal:{icon:'🌐',title:'推荐网页'}, musicLibModal:{icon:'🎵',title:'音乐库'},
  officeModal:{icon:'💼',title:'办公区'}, appDetailModal:{icon:'🕹️',title:'应用详情'},
  fsModal:{icon:'📂',title:'文件浏览'}, webviewPanel:{icon:'🌐',title:'网页'},
  aiPanel:{icon:'🤖',title:'AI 工作台'}, anchorModal:{icon:'📌',title:'锚点'}
};
function panelKindOf(el){
  if(!el) return 'modal';
  if(el.id==='webviewPanel') return 'wv';
  if(el.id==='aiPanel') return 'ai';
  if(el.id==='notesModal') return 'note';
  return 'modal';
}
function panelTitleOf(el){
  const meta=PANEL_META[el.id]; if(meta&&meta.title) return meta.title;
  const t=el.querySelector('h2,.notes-side-title,.wv-title,.ai-title');
  return (t&&t.textContent||'').trim()||el.id||'面板';
}
function panelIconOf(el){ return (PANEL_META[el.id]&&PANEL_META[el.id].icon)||'🗔'; }

function suspendPanel(el){
  if(!el) return;
  const kind=panelKindOf(el);
  const key=el.id||('panel-'+Math.random().toString(36).slice(2));
  const existing=suspendedPanels.find(p=>p.key===key);
  if(existing){ suspendedPanels=suspendedPanels.filter(p=>p.key!==key); }
  if(kind==='wv'){ hideWebviewBackground(); }
  else if(kind==='ai'){ closeAiPanel(); }
  else if(kind==='note'){ suspendNote(); }
  else { el.classList.remove('show');
    // 挂起同样释放弹窗内残留焦点与快捷键高亮圈，避免隐藏面板的按钮继续吃回车/空格
    const _ae=document.activeElement;
    if(_ae && _ae !== document.body && el.contains(_ae) && _ae.blur){ try{ _ae.blur(); }catch(_){} }
    el.querySelectorAll('.kb-focus').forEach(x=>x.classList.remove('kb-focus'));
  }
  suspendedPanels.push({key,kind,el,title:panelTitleOf(el),icon:panelIconOf(el)});
  renderRightDock();
}
function resumePanel(key){
  const p=suspendedPanels.find(x=>x.key===key);
  if(!p){ return; }
  if(p.kind==='wv'){
    resetWebviewPanelPos();
    const wv=wvList.find(x=>x.id===activeWvId)||wvList[0];
    if(wv){ activeWvId=wv.id; wvSuspendedAt=0; wvUnloaded=false; const fr=ensureWvFrame(wv); reloadIfBlank(fr,wv.url); showWvFrame(wv.id); if($('#wvAddressInput')) $('#wvAddressInput').value=wv.url; }
    if($('#webviewPanel')){ $('#webviewPanel').classList.add('show'); raiseShell(); if(window.__syncDeckState) window.__syncDeckState(); }
    if($('#restoreWidget')) $('#restoreWidget').classList.remove('show');
    renderWvTabs(); syncOpenAppsHealth();
  } else if(p.kind==='ai'){ openAiPanel(); }
  else if(p.kind==='note'){
    restructureNotesToolbar(); openModal('#notesModal'); renderNotes();
    if(!activeNoteId&&(DATA.notes||[]).length) activeNoteId=DATA.notes[0].id;
    if(noteDraft&&noteDraft.id===activeNoteId){
      if($('#noteName')) $('#noteName').value=noteDraft.name;
      setNoteContent(noteDraft.content); renderMathIn(getNoteContentEl());
      anchorNotes={...noteDraft.anchors};
    } else { fillNoteEditor(); }
  } else {
    openModal(p.el);
  }
  suspendedPanels=suspendedPanels.filter(x=>x.key!==key);
  renderRightDock();
}
function closePanelForReal(el){
  if(!el) return;
  const kind=panelKindOf(el);
  if(kind==='wv'){ closeWebview(); }
  else if(kind==='ai'){ closeAiPanel(); }
  else if(kind==='note'){ noteDraft=null; closeModal(el); }
  else { cleanupCropInstance(el.id); closeModal(el); }
  suspendedPanels=suspendedPanels.filter(p=>p.el!==el);
  renderRightDock();
}
function renderRightDock() {
  const dock = $('#sideDockRight'); if (!dock) return; dock.innerHTML = '';
  const hubs=document.createElement('div'); hubs.className='dock-hubs';
  HUBS.forEach(h=>{
    const b=document.createElement('button'); b.type='button'; b.className='hub-btn'+(activeHubId===h.id?' active':''); b.dataset.hub=h.id;
    // 圆钮只显示内置固定图标，不自动抓取合集 / 办公条目封面；条目自身的自动抽图标保留在条目卡片上
    const inner=`<span class="hub-btn-emoji">${escapeHtml(h.icon)}</span>`;
    b.innerHTML=`${inner}<span class="hub-tip">${escapeHtml(h.name)}</span>`;
    on(b,'click',e=>{ e.stopPropagation(); soundClick(); if(h.office){ openOfficePanel(); } else { toggleHub(h.id); } });
    hubs.appendChild(b);
  });
  dock.appendChild(hubs);
  openApps.forEach(app => {
    const row = document.createElement('div'); row.className = 'app-dock-btn' + (activeAppDockId === app.id ? ' active' : '');
    row.innerHTML = `<span class="ad-icon">${app.icon || '📦'}</span><span class="ad-label">${escapeHtml(app.name)}</span><span class="ad-actions"></span><span class="ad-close" data-id="${app.id}" title="关闭">✕</span>`;
    const acts = row.querySelector('.ad-actions');
    if (app.type === 'url' || app.url) {
      const ext = document.createElement('button'); ext.type = 'button'; ext.className = 'ad-action-btn'; ext.title = '外部浏览器打开'; ext.textContent = '↗';
      on(ext, 'click', e => { e.stopPropagation(); if (app.url) { _releaseTopForExternal(); window.open(app.url, '_blank'); } });
      acts.appendChild(ext);
    }
    on(row, 'click', e => { if (e.target.classList.contains('ad-close') || e.target.closest('.ad-close')) { e.stopPropagation(); removeOpenApp(app.id); return; } e.stopPropagation(); activateOpenApp(app.id); });
    dock.appendChild(row);
  });
  // 右键挂起的七星面板：头像下方独立条目列，单击恢复，✕ 彻底关闭
  const sDock=$('#suspendDock');
  if(sDock){
    sDock.innerHTML='';
    suspendedPanels.forEach(p=>{
      const row=document.createElement('div'); row.className='suspend-item';
      row.innerHTML=`<span class="ad-icon">${p.icon}</span><span class="ad-label">${escapeHtml(p.title)}</span><span class="ad-close" title="彻底关闭">✕</span>`;
      on(row,'click',e=>{ if(e.target.closest('.ad-close')){ e.stopPropagation(); closePanelForReal(p.el); return; } e.stopPropagation(); resumePanel(p.key); });
      sDock.appendChild(row);
    });
  }
}

// ===== 办公区：文档 + 截图暂存（同一页，截图入口为 ☞ 图标） =====
let officeDocs=[], officeShots=[], officeApps=[], officeBound=false, hubAddBound=false;
let officeQuery=''; const officeOpen=new Set();
// 各列表请求序号：只认最后一次请求的结果，避免慢响应回写把新结果覆盖
const officeLoadSeq={docs:0,apps:0,shots:0};
function officeVisible(){ const m=$('#officeModal'); return !!(m && m.classList.contains('show')); }

const DOC_GROUPS=[
  {kind:'文档', label:'Word 文档', icon:'📘'},
  {kind:'演示', label:'演示文稿', icon:'📙'},
  {kind:'表格', label:'表格', icon:'📗'},
  {kind:'PDF',  label:'PDF 文档', icon:'📕'},
  {kind:'文本', label:'文本 / 笔记', icon:'📄'},
];
// 文档各类型大组与同名子组均默认收起（拉起 ▸），点标题展开后保持展开；搜索时自动全展开

async function openOfficePanel(){
  openModal('#officeModal');
  officeBindings();
  // 先用内存里上一次的结果立即渲染（再次打开几乎瞬开），再并行拉最新数据
  if(officeDocs.length || officeApps.length || officeShots.length){
    renderOfficeDocs(); renderOfficeApps(); renderOfficeShots(); renderHubSections();
  } else {
    const dl=$('#officeDocList'); if(dl && !dl.innerHTML.trim()) dl.innerHTML='<div class="office-empty">正在加载文档…</div>';
  }
  // 不串行等待：状态刷新与办公区三路数据并行发出；静默扫描只放后台，扫到新文档再补刷文档列表
  refresh().catch(()=>{});
  const pOffice = refreshOffice();
  api('/api/docs/scan',{method:'POST'}).then(r=>{
    if(r && r.ok && r.added && r.added.length) return loadOfficeDocs();
  }).catch(()=>{});
  await pOffice;
}
async function refreshOffice(){
  await Promise.all([loadOfficeDocs(), loadOfficeApps(), loadOfficeShots()]);
  if(officeVisible()) renderHubSections();
}
// 列表渲染只在办公区可见时进行：面板已关掉时迟到的响应只更新缓存，不再往隐藏 DOM 里灌几百条节点（关闭后卡顿的根因之一）
async function loadOfficeDocs(){
  const seq=++officeLoadSeq.docs;
  const r=await api('/api/docs',{method:'GET'});
  if(seq!==officeLoadSeq.docs) return;
  officeDocs=(r&&r.docs)||[]; if(officeVisible()) renderOfficeDocs();
}
async function loadOfficeApps(){
  const seq=++officeLoadSeq.apps;
  const r=await api('/api/office-apps',{method:'GET'});
  if(seq!==officeLoadSeq.apps) return;
  officeApps=(r&&r.apps)||[]; if(officeVisible()) renderOfficeApps();
}
async function loadOfficeShots(){
  const seq=++officeLoadSeq.shots;
  const r=await api('/api/shots',{method:'GET'});
  if(seq!==officeLoadSeq.shots) return;
  officeShots=(r&&r.shots)||[]; if(officeVisible()) renderOfficeShots();
}

// ===== VPN / 网盘：办公区内分区，条目手动添加本地程序 =====
const HUB_SECTIONS=[
  {hub:'vpn',     list:'#officeVpnList',      add:'#vpnAdd',     inline:'#vpnInline',     path:'#vpnPath',     ok:'#vpnPathOk',     empty:'暂无 VPN 客户端，点「＋添加」加入本地程序。'},
  {hub:'netdisk', list:'#officeNetdiskList', add:'#netdiskAdd', inline:'#netdiskInline', path:'#netdiskPath', ok:'#netdiskPathOk', empty:'暂无网盘客户端，点「＋添加」加入本地程序。'}
];
function hubApps(hub){ return (DATA&&DATA.apps||[]).filter(a=>a.hub===hub); }
function renderHubSections(){
  const q=officeQuery.trim().toLowerCase();
  HUB_SECTIONS.forEach(sec=>{
    const box=$(sec.list); if(!box) return;
    const all=hubApps(sec.hub);
    const list=all.filter(a=>!q||(a.name||'').toLowerCase().includes(q));
    if(!all.length){ box.innerHTML=`<div class="office-empty">${escapeHtml(sec.empty)}</div>`; return; }
    if(!list.length){ box.innerHTML=`<div class="office-empty">未找到匹配「${escapeHtml(officeQuery.trim())}」的条目。</div>`; return; }
    box.innerHTML=list.map(a=>{
      const cv=a.cover?` style="background-image:url('${escapeHtml(a.cover)}')"`:'';
      const ic=a.cover?'':(a.icon||'📦');
      const dirBtn=a.path?`<span class="oa-dir" data-path="${escapeHtml(a.path)}" title="打开所在文件夹">📂</span>`:'';
      return `<div class="office-app" data-id="${a.id}">
        <span class="oa-cover"${cv}>${ic}</span>
        <span class="oa-meta"><span class="oa-name">${escapeHtml(a.name)}</span></span>
        ${dirBtn}
        <span class="oa-del" data-del="${a.id}" title="移除">✕</span>
      </div>`;
    }).join('');
  });
}
async function submitHubApp(sec,path){
  path=(path||'').trim(); if(!path){ showMessage('提示','请粘贴本地程序路径'); return; }
  const ext=path.toLowerCase().split('.').pop();
  const type=['exe','bat','cmd'].includes(ext)?ext:'exe';
  const name=(path.split(/[\\/]/).pop().replace(/\.[^.]+$/,''))||'程序';
  const r=await api('/api/apps',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,path,type,hub:sec.hub})});
  if(!r.ok){ showMessage('添加失败',r.message||'未知错误'); return; }
  const inp=$(sec.path); if(inp) inp.value='';
  const inline=$(sec.inline); if(inline) inline.classList.add('hidden');
  await refresh(); renderHubSections(); showMessage('已加入',`「${name}」已加入。`);
}
async function submitOfficeApp(path){
  path=(path||'').trim(); if(!path){ showMessage('提示','请粘贴本地程序路径'); return; }
  const ext=path.toLowerCase().split('.').pop();
  const type=['exe','bat','cmd'].includes(ext)?ext:'exe';
  const name=(path.split(/[\\/]/).pop().replace(/\.[^.]+$/,''))||'程序';
  const r=await api('/api/apps',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,path,type,zone:'office'})});
  if(!r.ok){ showMessage('添加失败',r.message||'未知错误'); return; }
  const inp=$('#officeAppPath'); if(inp) inp.value='';
  const inline=$('#officeAppInline'); if(inline) inline.classList.add('hidden');
  await loadOfficeApps(); showMessage('已加入',`「${name}」已加入办公软件。`);
}
function docIcon(kind){ return {PDF:'📕',文档:'📘',演示:'📙',表格:'📗',文本:'📄'}[kind]||'📄'; }
function docCard(d){
  const dirBtn=d.path?`<span class="od-dir" data-path="${escapeHtml(d.path)}" title="打开所在文件夹">📂</span>`:'';
  return `
    <div class="office-doc" data-id="${d.id}">
      <span class="od-icon">${docIcon(d.kind)}</span>
      <span class="od-meta"><span class="od-name">${escapeHtml(d.name)}</span><span class="od-sub">${escapeHtml(d.kind||'')}${!d.exists?' · 已失效':(d.openable===false?' · 打不开':'')}</span></span>
      ${dirBtn}
      <span class="od-del" data-del="${d.id}" title="移除">✕</span>
    </div>`;
}
function renderOfficeDocs(){
  const box=$('#officeDocList'); if(!box) return;
  const q=officeQuery.trim().toLowerCase();
  const match=d=>!q || (d.name||'').toLowerCase().includes(q);
  if(!officeDocs.length){ box.innerHTML='<div class="office-empty">暂无文档，点「扫描」检索桌面 / 文档 / 下载，或「＋添加」手动加入。</div>'; return; }
  let html='';
  for(const g of DOC_GROUPS){
    const items=officeDocs.filter(d=>d.kind===g.kind && match(d));
    if(!items.length) continue;
    const gKey='kind:'+g.kind;
    const gCollapsed=!q && !officeOpen.has(gKey);
    // 同名同类聚合：名称相同的多条文档聚成一个同名子组（数据层分组，不在磁盘新建文件夹）
    const byName=new Map();
    items.forEach(d=>{ const k=d.name||''; if(!byName.has(k)) byName.set(k,[]); byName.get(k).push(d); });
    let inner='';
    for(const [nm,list] of byName){
      if(list.length>1){
        const nKey='name:'+g.kind+'::'+nm;
        const nCollapsed=!q && !officeOpen.has(nKey);
        inner+=`<div class="office-name-group${nCollapsed?' collapsed':''}">`
          +`<div class="office-group-title sub" data-toggle-name="${escapeHtml(nKey)}"><span class="og-arrow">${nCollapsed?'▸':'▾'}</span>${escapeHtml(nm)} <span class="office-group-count">×${list.length}</span></div>`
          +`<div class="office-grid"${nCollapsed?' hidden':''}>${list.map(docCard).join('')}</div></div>`;
      } else {
        inner+=docCard(list[0]);
      }
    }
    html+=`<div class="office-doc-group${gCollapsed?' collapsed':''}">`
      +`<div class="office-group-title" data-toggle-kind="${escapeHtml(gKey)}"><span class="og-arrow">${gCollapsed?'▸':'▾'}</span>${g.icon} ${escapeHtml(g.label)}<span class="office-group-count">${items.length}</span></div>`
      +`<div class="office-grid"${gCollapsed?' hidden':''}>${inner}</div></div>`;
  }
  box.innerHTML=html||`<div class="office-empty">${q?'未找到匹配「'+escapeHtml(officeQuery.trim())+'」的文档。':'暂无文档。'}</div>`;
}
function renderOfficeApps(){
  const box=$('#officeAppList'); if(!box) return;
  const q=officeQuery.trim().toLowerCase();
  const list=officeApps.filter(a=>!q || (a.name||'').toLowerCase().includes(q));
  if(!officeApps.length){ box.innerHTML='<div class="office-empty">暂无办公软件，点「🔍 归集软件」从开始菜单 / 桌面扫描办公类程序。</div>'; return; }
  if(!list.length){ box.innerHTML=`<div class="office-empty">未找到匹配「${escapeHtml(officeQuery.trim())}」的软件。</div>`; return; }
  box.innerHTML=list.map(a=>{
    const cv=a.cover?` style="background-image:url('${escapeHtml(a.cover)}')"`:'';
    const ic=a.cover?'':(a.icon||'🧩');
    const dirBtn=a.path?`<span class="oa-dir" data-path="${escapeHtml(a.path)}" title="打开所在文件夹">📂</span>`:'';
    return `<div class="office-app" data-id="${a.id}">
      <span class="oa-cover"${cv}>${ic}</span>
      <span class="oa-meta"><span class="oa-name">${escapeHtml(a.name)}</span><span class="oa-sub">${a.exists?'':' · 已失效'}</span></span>
      ${dirBtn}
      <span class="oa-del" data-del="${a.id}" title="移除">✕</span>
    </div>`;
  }).join('');
}
function renderOfficeShots(){
  const box=$('#officeShotList'); if(!box) return;
  if(!officeShots.length){ box.innerHTML='<div class="office-empty">暂无截图，点 ☞ 选择图片，或直接 Ctrl+V 粘贴。</div>'; return; }
  box.innerHTML=officeShots.map(s=>`
    <div class="office-shot" data-name="${escapeHtml(s.name)}">
      <img src="${escapeHtml(s.url)}" alt="" loading="lazy">
      <span class="os-dir" data-url="${escapeHtml(s.url)}" title="打开所在文件夹">📂</span>
      <span class="os-del" data-del="${escapeHtml(s.name)}" title="删除">✕</span>
    </div>`).join('');
}
async function submitOfficeDoc(path){
  path=(path||'').trim(); if(!path){ showMessage('提示','请粘贴文档路径'); return; }
  const r=await api('/api/docs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({path})});
  if(!r.ok){ showMessage('添加失败',r.message||'未知错误'); return; }
  const inp=$('#officeDocPath'); if(inp) inp.value='';
  const inline=$('#officeDocInline'); if(inline) inline.classList.add('hidden');
  await loadOfficeDocs(); showMessage('已加入','文档已加入办公区。');
}
function officeBindings(){
  if(officeBound) return; officeBound=true;
  const scan=$('#officeDocScan'), deepScan=$('#officeDocDeepScan'), add=$('#officeDocAdd'), inline=$('#officeDocInline'),
        ok=$('#officeDocPathOk'), pathInp=$('#officeDocPath'),
        dirBtn=$('#officeDocDirBtn'), dirInline=$('#officeDocDirInline'),
        dirInp=$('#officeDocDir'), browse=$('#officeDocBrowse'),
        entry=$('#officeShotEntry'), fileInp=$('#officeShotFile'),
        docList=$('#officeDocList'), shotList=$('#officeShotList'),
        appScan=$('#officeAppScan'), appList=$('#officeAppList'), search=$('#officeSearch'), cleanBtn=$('#officeCleanBtn'), modal=$('#officeModal'),
        appAdd=$('#officeAppAdd'), appInline=$('#officeAppInline'), appPath=$('#officeAppPath'), appOk=$('#officeAppPathOk'),
        netdiskScan=$('#netdiskScan');
  const runDocScan=async (mode)=>{
    const dir=dirInp?dirInp.value.trim():'';
    const body=dir?{dir}:(mode?{mode}:{});
    const r=await api('/api/docs/scan',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(r.ok){ await loadOfficeDocs(); showMessage('扫描完成',`新加入 ${r.added?r.added.length:0} 个文档。`); }
  };
  if(scan) on(scan,'click',()=>runDocScan('simple'));
  if(deepScan) on(deepScan,'click',()=>{
    confirmDialog('深度扫描','将深扫整合包根与各盘浅层，范围较大，可能涌入大量软件自带文件与旧文档。确认继续？', async ()=>{ await runDocScan('deep'); },'确认');
  });
  if(dirBtn) on(dirBtn,'click',()=>{ if(dirInline){ dirInline.classList.toggle('hidden'); if(!dirInline.classList.contains('hidden')) docBrowse(dirInp&&dirInp.value||''); } });
  if(browse) on(browse,'click',()=>docBrowse(dirInp&&dirInp.value||''));
  if(dirInp) on(dirInp,'keydown',e=>{ if(e.key==='Enter'){ e.preventDefault(); runDocScan(); } });
  if(search) on(search,'input',()=>{ officeQuery=search.value; renderOfficeDocs(); renderOfficeApps(); renderHubSections(); });
  if(add) on(add,'click',()=>{ if(inline){ inline.classList.toggle('hidden'); if(!inline.classList.contains('hidden')&&pathInp) pathInp.focus(); } });
  if(ok) on(ok,'click',()=>submitOfficeDoc(pathInp&&pathInp.value));
  if(pathInp) on(pathInp,'keydown',e=>{ if(e.key==='Enter') submitOfficeDoc(pathInp.value); });
  if(entry) on(entry,'click',()=>{ if(fileInp) fileInp.click(); });
  if(fileInp) on(fileInp,'change',async e=>{ const f=e.target.files&&e.target.files[0]; if(f){ const url=await uploadFile(f,'shot'); if(url) await loadOfficeShots(); } e.target.value=''; });
  if(docList) on(docList,'click',async e=>{
    const toggle=e.target.closest('[data-toggle-kind]');
    if(toggle){ const k=toggle.dataset.toggleKind; if(officeOpen.has(k)) officeOpen.delete(k); else officeOpen.add(k); renderOfficeDocs(); return; }
    const toggleName=e.target.closest('[data-toggle-name]');
    if(toggleName){ const k=toggleName.dataset.toggleName; if(officeOpen.has(k)) officeOpen.delete(k); else officeOpen.add(k); renderOfficeDocs(); return; }
    const del=e.target.closest('.od-del');
    const dir=e.target.closest('.od-dir');
    const item=e.target.closest('.office-doc'); if(!item) return;
    const id=item.dataset.id;
    const doc=officeDocs.find(x=>x.id===id);
    const missing=doc && doc.exists===false;
    const unopenable=doc && doc.exists!==false && doc.openable===false;
    if(dir){ if(missing){ showMessage('无法打开','该文档路径已找不到，可点顶部「🧹 清理无效」移除。'); return; } openFolderByPath(dir.dataset.path); return; }
    if(del){ await api('/api/docs/'+id,{method:'DELETE'}); await loadOfficeDocs(); return; }
    if(missing){ showMessage('无法打开','该文档路径已找不到，可点顶部「🧹 清理无效」移除。'); return; }
    if(unopenable){ showMessage('无法打开','该文档存在但没有可用的打开程序，可点顶部「🧹 清理无效」移除。'); return; }
    await _releaseTopForExternal();
    const r=await api('/api/docs/open',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id})});
    if(!r.ok) showMessage('打开失败',r.message||'未知错误');
  });
  if(shotList) on(shotList,'click',e=>{
    const del=e.target.closest('.os-del');
    const dir=e.target.closest('.os-dir');
    const item=e.target.closest('.office-shot'); if(!item) return;
    const name=item.dataset.name;
    if(dir){ openFolderByFile(dir.dataset.url); return; }
    if(del){ api('/api/shots/'+encodeURIComponent(name),{method:'DELETE'}).then(loadOfficeShots); return; }
    const s=officeShots.find(x=>x.name===name); if(s){ _releaseTopForExternal(); window.open(s.url,'_blank'); }
  });
  if(appScan) on(appScan,'click',async ()=>{ const r=await api('/api/office-apps/scan',{method:'POST'}); if(r.ok){ await loadOfficeApps(); showMessage('归集完成',`新加入 ${r.added?r.added.length:0} 个办公软件。`); } });
  if(appAdd) on(appAdd,'click',()=>{ if(appInline){ appInline.classList.toggle('hidden'); if(!appInline.classList.contains('hidden')&&appPath) appPath.focus(); } });
  if(appOk) on(appOk,'click',()=>submitOfficeApp(appPath&&appPath.value));
  if(appPath) on(appPath,'keydown',e=>{ if(e.key==='Enter'){ e.preventDefault(); submitOfficeApp(appPath.value); } });
  if(netdiskScan) on(netdiskScan,'click',async ()=>{ const r=await api('/api/netdisk/scan',{method:'POST'}); if(r.ok){ await refresh(); renderHubSections(); showMessage('归集完成',`新加入 ${r.added?r.added.length:0} 个网盘客户端。`); } });
  if(cleanBtn) on(cleanBtn,'click',()=>{ cleanupOffice(); });
  if(appList) on(appList,'click',async e=>{
    const del=e.target.closest('.oa-del');
    const dir=e.target.closest('.oa-dir');
    const item=e.target.closest('.office-app'); if(!item) return;
    const id=item.dataset.id;
    const app=officeApps.find(x=>x.id===id);
    const missing=app && app.exists===false;
    if(dir){ if(missing){ showMessage('无法打开','该软件路径已找不到，可点顶部「🧹 清理无效」移除。'); return; } openFolderByPath(dir.dataset.path); return; }
    if(del){ await api('/api/office-apps/'+id,{method:'DELETE'}); await loadOfficeApps(); return; }
    if(missing){ showMessage('无法打开','该软件路径已找不到，可点顶部「🧹 清理无效」移除。'); return; }
    await _releaseTopForExternal();
    const r=await api('/api/software/launch',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id})});
    if(!r.ok) showMessage('启动失败',r.message||'未知错误');
  });
  HUB_SECTIONS.forEach(sec=>{
    const add=$(sec.add), inline=$(sec.inline), ok=$(sec.ok), pathInp=$(sec.path), list=$(sec.list);
    if(add) on(add,'click',()=>{ if(inline){ inline.classList.toggle('hidden'); if(!inline.classList.contains('hidden')&&pathInp) pathInp.focus(); } });
    if(ok) on(ok,'click',()=>submitHubApp(sec,pathInp&&pathInp.value));
    if(pathInp) on(pathInp,'keydown',e=>{ if(e.key==='Enter'){ e.preventDefault(); submitHubApp(sec,pathInp.value); } });
    if(list) on(list,'click',async e=>{
      const del=e.target.closest('.oa-del');
      const dir=e.target.closest('.oa-dir');
      const item=e.target.closest('.office-app'); if(!item) return;
      const id=item.dataset.id;
      if(dir){ openFolderByPath(dir.dataset.path); return; }
      if(del){ await api('/api/apps/'+id,{method:'DELETE'}); await refresh(); renderHubSections(); return; }
      await _releaseTopForExternal();
      const r=await api('/api/software/launch',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id})});
      if(!r.ok) showMessage('启动失败',r.message||'未知错误');
    });
  });
  if(modal){
    ['dragover','dragenter'].forEach(ev=>on(modal,ev,e=>e.preventDefault()));
    on(modal,'drop',async e=>{
      e.preventDefault();
      const f=e.dataTransfer&&e.dataTransfer.files&&e.dataTransfer.files[0]; if(!f) return;
      if(!/^image\//.test(f.type)){ showMessage('提示','仅支持图片截图'); return; }
      const url=await uploadFile(f,'shot'); if(url) await loadOfficeShots();
    });
  }
  // 仅办公区打开时响应粘贴截图
  document.addEventListener('paste',async e=>{
    if(!modal||!modal.classList.contains('show')) return;
    const items=e.clipboardData&&e.clipboardData.items; if(!items) return;
    for(const it of items){ if(it.type&&it.type.startsWith('image/')){ const f=it.getAsFile(); if(f){ const url=await uploadFile(f,'shot'); if(url) await loadOfficeShots(); } break; } }
  });
}

// ===== 合集独立添加弹窗（不复用旧 #addAppModal） =====
function hubAddBindings(){
  if(hubAddBound) return; hubAddBound=true;
  const name=$('#hubAddName'), path=$('#hubAddPath'), type=$('#hubAddType'), hub=$('#hubAddHub'),
        cover=$('#hubAddCover'), hint=$('#hubAddCoverHint'), drop=$('#hubAddDrop'), confirm=$('#hubAddConfirm'),
        auto=$('#hubAddAutoIcon');
  if(auto) on(auto,'click',()=>showMessage('自动图标','保存应用后将按启动文件 / 站点自动抽取图标；已选手动封面则保留。'));
  if(cover) on(cover,'change',e=>{ const f=e.target.files[0]; if(!f) return; openCropModal(f,1,async url=>{ tempCoverUrl=url; if(hint) hint.textContent='已选封面（裁剪完成）'; }); e.target.value=''; });
  if(drop) on(drop,'drop',async e=>{
    e.preventDefault();
    const f=e.dataTransfer&&e.dataTransfer.files&&e.dataTransfer.files[0]; if(!f) return;
    if(!/\.(exe|bat|cmd|lnk)$/i.test(f.name)){ showMessage('提示','仅支持 exe / bat / cmd / lnk 程序文件'); return; }
    const r=await api('/api/apps/resolve-by-name',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:f.name})});
    if(r.ok){ if(path) path.value=r.path; if(name&&!name.value) name.value=r.name; showMessage('已定位','已找到程序路径，确认后添加'); }
    else if(r.ambiguous){ showMessage('存在多个同名程序','请在路径栏手动浏览选择；候选：'+(r.candidates||[]).map(c=>c.path).join('；')); }
    else { showMessage('未找到',r.message||'请手动浏览选择路径'); }
  });
  if(confirm) on(confirm,'click',async ()=>{
    const t=type?type.value:'exe';
    const nm=name?name.value.trim():'';
    const raw=path?path.value.trim():'';
    if(t==='url'){ if(!/^https?:\/\//i.test(raw)){ showMessage('提示','请输入以 http:// 或 https:// 开头的网址'); return; } }
    else if(!raw){ showMessage('提示',t==='folder'?'请填写文件夹路径':'请填写可执行文件路径'); return; }
    const body={name:nm,hub:hub?hub.value:'',cover:tempCoverUrl,type:t};
    if(t==='url') body.url=raw; else body.path=raw;
    const r=await api('/api/apps',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(!r.ok){ showMessage('添加失败',r.message||'未知错误'); return; }
    // 未选手动封面时，按启动文件 / 站点自动抽取图标
    if(!tempCoverUrl&&r.id){ await api('/api/apps/'+r.id+'/auto-icon',{method:'POST'}); }
    closeModal($('#hubAddModal')); tempCoverUrl=''; pendingHub=null; await refresh();
  });
}

// ===== 通用标记：web 网页 / app 本地应用 / wall 壁纸 =====
function flagStore(domain){ return (DATA && DATA[domain+'_flags']) || {}; }
function getFlag(domain,key){ return flagStore(domain)[key] || {}; }
async function saveFlag(domain,key,patch){
  const r=await api('/api/flags',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.assign({domain,key},patch))});
  if(r.ok){ if(!DATA[domain+'_flags']) DATA[domain+'_flags']={}; DATA[domain+'_flags'][key]=r.flag||{}; }
  return r;
}
async function toggleDomainFlag(domain,key,field){
  const f=getFlag(domain,key);
  const patch={};
  if(field==='starred'){ const starred=!f.starred; patch.starred=starred; if(starred) patch.liked=true; }
  else { patch.liked=!f.liked; }
  const r=await saveFlag(domain,key,patch);
  if(r.ok){ renderSoftware(); renderMenu(); if(domain==='wall') renderWallpaperSettings(); }
  return r;
}
// 网页条目
function webEntries(){
  const recs=(DATA.recommended||[]).map(r=>({source:'rec',id:r.id,name:r.name,desc:r.desc||'',url:r.url}));
  const bms=(DATA.bookmarks||[]).map(b=>({source:'bm',id:b.id,name:b.name,desc:'',url:b.url}));
  return recs.concat(bms);
}
function getWebFlag(url){ return getFlag('web',url); }
function webDisplayName(entry){ const f=getWebFlag(entry.url); return f.name || entry.name || '未命名'; }
function copyPlainText(v){
  v=String(v||'');
  if(!v){ showMessage('提示','没有可复制的内容'); return; }
  const done=()=>showMessage('成功','已复制到剪贴板');
  const fallback=()=>{
    const ta=document.createElement('textarea');
    ta.value=v; ta.style.position='fixed'; ta.style.opacity='0'; ta.style.pointerEvents='none';
    document.body.appendChild(ta); ta.select();
    try{ document.execCommand('copy'); done(); }catch(e){ prompt('复制失败，请手动复制：',v); }
    document.body.removeChild(ta);
  };
  if(navigator.clipboard&&navigator.clipboard.writeText){ navigator.clipboard.writeText(v).then(done).catch(fallback); }
  else { fallback(); }
}
function copyUrlBtn(url){
  const b=document.createElement('button'); b.type='button'; b.className='btn tiny flag-copy'; b.title='复制当前网址'; b.textContent='🚉';
  on(b,'click',ev=>{ ev.stopPropagation(); copyPlainText(url); });
  return b;
}
function flagButtons(domain,key){
  const f=getFlag(domain,key);
  const wrap=document.createElement('span'); wrap.className='flag-btns';
  const like=document.createElement('button'); like.className='btn tiny flag-like'+(f.liked?' active':''); like.type='button'; like.title='喜欢'; like.textContent=f.liked?'❤️':'🤍';
  on(like,'click',ev=>{ ev.stopPropagation(); toggleDomainFlag(domain,key,'liked'); });
  const star=document.createElement('button'); star.className='btn tiny flag-star'+(f.starred?' active':''); star.type='button'; star.title='收藏'; star.textContent=f.starred?'⭐':'☆';
  on(star,'click',ev=>{ ev.stopPropagation(); toggleDomainFlag(domain,key,'starred'); });
  wrap.appendChild(like); wrap.appendChild(star);
  return wrap;
}
function categoryButton(entry){
  const cat=webCategory(entry);
  const sel=document.createElement('select'); sel.className='cat-select-inline'; sel.title='选择网站分类';
  WEB_CATEGORIES.forEach(c=>{ const o=document.createElement('option'); o.value=c.id; o.textContent=c.icon+' '+c.label; sel.appendChild(o); });
  sel.value=cat;
  ['mousedown','click','change'].forEach(ev=>on(sel,ev,e=>e.stopPropagation()));
  on(sel,'change',ev=>{ ev.stopPropagation(); commitWebCategory(entry,sel.value); });
  return sel;
}
async function commitWebCategory(entry,cat){
  await saveFlag('web',entry.url,{category:cat});
  renderMenu(); renderSoftware();
}
function webCatMatch(entry){ return webCat==='all' || webCategory(entry)===webCat; }
function renderCatTabs(container,items){
  if(!container) return;
  const cur=webCat;
  container.innerHTML='';
  const all=document.createElement('option'); all.value='all'; all.textContent='🗂 全部分类'; container.appendChild(all);
  WEB_CATEGORIES.forEach(c=>{
    const o=document.createElement('option'); o.value=c.id; o.textContent=c.icon+' '+c.label; container.appendChild(o);
  });
  container.value=cur;
  if(!container.dataset.bound){
    container.dataset.bound='1';
    on(container,'change',()=>{ webCat=container.value; renderMenu(); });
  }
}
async function commitWebRename(entry,name){
  if(entry.source==='bm'){
    const res=await api('/api/bookmarks/'+entry.id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({name})});
    if(res.ok){ const b=(DATA.bookmarks||[]).find(x=>x.id===entry.id); if(b) b.name=res.bookmark.name; }
    else { showMessage('失败',res.message||'未知错误'); return; }
  } else {
    await saveFlag('web',entry.url,{name});
  }
  renderMenu(); renderSoftware();
}
// 名称就地编辑：点改名后名称处变输入框，回车保存 / Esc 取消，不弹浏览器提示
function makeInlineRename(nameEl,current,onCommit){
  const input=document.createElement('input');
  input.type='text'; input.className='inline-rename-input'; input.value=current||'';
  nameEl.textContent=''; nameEl.appendChild(input);
  input.focus(); input.select();
  let done=false;
  const finish=async(cancel)=>{
    if(done) return; done=true;
    const v=input.value.trim();
    if(!cancel && v && v!==current){ await onCommit(v); }
    if(nameEl.isConnected && !cancel){ nameEl.textContent = v || current; }
    else if(nameEl.isConnected){ nameEl.textContent = current; }
  };
  on(input,'keydown',e=>{
    if(e.key==='Enter'){ e.preventDefault(); finish(false); }
    else if(e.key==='Escape'){ e.preventDefault(); finish(true); }
  });
  on(input,'blur',()=>finish(false));
}
async function fetchSiteTitle(url){
  try{ const r=await api('/api/bookmarks/fetch-title',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url})}); if(r.ok && r.title) return r.title; }catch(e){}
  return '';
}
function fillAddCatSelect(){
  const sel=$('#addBmCat'); if(!sel || sel.dataset.bound) return;
  const auto=document.createElement('option'); auto.value='auto'; auto.textContent='🤖 自动识别'; sel.appendChild(auto);
  WEB_CATEGORIES.forEach(c=>{ const o=document.createElement('option'); o.value=c.id; o.textContent=c.icon+' '+c.label; sel.appendChild(o); });
  sel.dataset.bound='1';
}
function promptAddBookmark(){
  const u=$('#addBmUrl'), n=$('#addBmName'), c=$('#addBmCat');
  if(u) u.value=''; if(n) n.value='';
  fillAddCatSelect();
  if(c) c.value='auto';
  openModal('#addBookmarkModal');
  setTimeout(()=>{ if(u) u.focus(); },50);
}
async function submitAddBookmark(){
  const u=$('#addBmUrl'), n=$('#addBmName'), c=$('#addBmCat');
  if(!u) return;
  const url=normalizeSiteUrl(u.value);
  if(!url){ showMessage('提示','网址格式无法识别，请检查后重试。'); return; }
  const exist=(DATA.bookmarks||[]).find(b=>normalizeSiteUrl(b.url)===url);
  if(exist && !confirm(`该网址已在收藏中（${exist.name}），仍要重复添加吗？`)) return;
  let name=(n&&n.value||'').trim();
  if(!name){ const t=await fetchSiteTitle(url); name=t; }
  const cat=c?c.value:'auto';
  const res=await api('/api/bookmarks',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:name.trim(),url})});
  if(res.ok){
    if(!DATA.bookmarks) DATA.bookmarks=[];
    if(res.bookmark && !DATA.bookmarks.find(b=>b.id===res.bookmark.id)) DATA.bookmarks.push(res.bookmark);
    if(cat && cat!=='auto'){ await saveFlag('web',url,{category:cat}); }
    closeModal($('#addBookmarkModal'));
    renderSoftware(); renderMenu();
  } else showMessage('失败',res.message||'未知错误');
}
function parseBatchBookmarks(text){
  const items=[];
  String(text||'').split(/\r?\n/).forEach(line=>{
    line=line.trim(); if(!line) return;
    let name='', url=line;
    const sep=line.split(/[|｜\t]/);
    if(sep.length>=2){ name=sep[0].trim(); url=sep.slice(1).join('|').trim(); }
    url=normalizeSiteUrl(url);
    if(url) items.push({name,url});
  });
  return items;
}
function openBatchBookmark(){
  const ta=$('#batchBookmarkInput'); if(ta) ta.value='';
  openModal('#batchBookmarkModal');
}
async function submitBatchBookmark(){
  const ta=$('#batchBookmarkInput'); if(!ta) return;
  const items=parseBatchBookmarks(ta.value);
  if(!items.length){ showMessage('提示','没有可添加的有效网址。'); return; }
  const res=await api('/api/bookmarks/batch',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({items})});
  if(!res.ok){ showMessage('失败',res.message||'未知错误'); return; }
  if(!DATA.bookmarks) DATA.bookmarks=[];
  (res.added||[]).forEach(b=>{ if(!DATA.bookmarks.find(x=>x.id===b.id)) DATA.bookmarks.push(b); });
  closeModal($('#batchBookmarkModal'));
  showMessage('完成', `已添加 ${(res.added||[]).length} 个，跳过重复/无效 ${res.skipped||0} 个。`);
  renderSoftware(); renderMenu();
}
function renderSoftware() {
  const box = $('#softwareList'); if (!box) return;
  if(!BATCH.mode.software) clearBatchBar('software');
  const webView = softwareCat === 'like' || softwareCat === 'star';
  const mainSearch=$('#swMainSearch');
  if(mainSearch) mainSearch.style.display = webView ? 'none' : '';
  if (webView) {
    const oldKw=($('#swWebSearch')&&$('#swWebSearch').value)||'';
    const kw=oldKw.toLowerCase().trim();
    const wantLike=softwareCat==='like';
    const matched=SOFTWARE.filter(s=>{ const f=getFlag('app',s.id); return wantLike?f.liked:f.starred; });
    const head=document.createElement('div'); head.className='toolbar';
    head.style.marginBottom='12px'; head.style.gap='8px';
    const searchInput=document.createElement('input'); searchInput.type='text'; searchInput.id='swWebSearch'; searchInput.className='sw-search-input'; searchInput.placeholder='搜索应用 / 项目 / 网页'; searchInput.value=oldKw;
    on(searchInput,'input',renderSoftware);
    head.appendChild(searchInput);
    box.innerHTML=''; box.appendChild(head);
    let list=matched;
    if(kw) list=list.filter(s=>[s.name,s.desc,s.url,s.path].some(v=>(v||'').toLowerCase().includes(kw)));
    if (!list.length) {
      const empty=document.createElement('div'); empty.className='site-empty';
      empty.textContent = wantLike ? '还没有喜欢的应用或项目，点卡片上的 ❤️ 标记喜欢' : '还没有收藏的应用或项目，点卡片上的 ⭐ 收藏';
      box.appendChild(empty); return;
    }
    const grid = document.createElement('div'); grid.className = 'site-card-grid';
    list.forEach(s=>{
      const opened = openApps.find(a => a.id === s.id);
      const card = document.createElement('div'); card.className = 'site-card' + (opened ? ' open' : '');
      const nameRow=document.createElement('div'); nameRow.className='sc-name-row';
      const nameSpan=document.createElement('span'); nameSpan.className='sc-name-text'; nameSpan.textContent=s.name; nameSpan.title=s.name;
      nameRow.appendChild(nameSpan);
      if(s.type!=='url' && s.path) nameRow.insertBefore(dirIconBtn(s.path), nameSpan.nextSibling);
      nameRow.appendChild(flagButtons('app',s.id));
      const desc=document.createElement('div'); desc.className='sc-desc'; desc.textContent=s.desc||'';
      const acts=document.createElement('div'); acts.className='sc-actions';
      const launchApp=async()=>{
        soundClick();
        if(s.type==='url'){ addOpenApp({id:s.id,name:s.name,icon:'🌐',type:'url',url:s.url}); openWebview(s.url,s.name,s.id); return; }
        await _releaseTopForExternal();
        const r=await api('/api/software/launch',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:s.id})});
        if(!r.ok){ showMessage('启动失败',r.message||'未知错误'); return; }
        showMessage('已启动',r.message||'');
        addOpenApp({id:s.id,name:s.name,icon:s.type==='exe'?'🖥️':(s.type==='folder'?'📁':'⚙️'),type:s.type,url:s.url||''});
      };
      const primaryLabel=s.type==='folder'?'打开文件夹':(s.type==='bat'?'启动服务':(s.type==='url'?'打开网页':'启动'));
      const primary=document.createElement('button'); primary.className='btn tiny primary'; primary.textContent=primaryLabel;
      on(primary,'click',ev=>{ ev.stopPropagation(); launchApp(); });
      acts.appendChild(primary);
      card.appendChild(nameRow); card.appendChild(desc); card.appendChild(acts);
      on(card,'click',()=>{ if(opened){ activateOpenApp(s.id); return; } launchApp(); });
      grid.appendChild(card);
    });
    box.appendChild(grid);
    return;
  }
  
  renderSoftCatTabs();
  const mkw=(mainSearch&&mainSearch.value||'').toLowerCase().trim();
  let list=SOFTWARE.filter(s => softwareCat === 'all' || s.cat === softwareCat);
  if(mkw) list=list.filter(s=>[s.name,s.desc,s.url,s.path].some(v=>(v||'').toLowerCase().includes(mkw)));
  if (!list.length) { box.innerHTML = `<div class="site-empty">${mkw ? '没有匹配的软件' : '该分类暂无软件'}</div>`; return; }
  const mode=!!BATCH.mode.software;
  if(mode) buildBatchBar('software', box, list.map(s=>s.id), {barId:'swBatchBar', unit:'应用', refresh:renderSoftware, onDelete:async()=>{
    const ids=batchIds('software'); const byId=Object.fromEntries(SOFTWARE.map(s=>[s.id,s]));
    for(const id of ids){ const s=byId[id]; if(!s) continue;
      if(s.builtin){ await api('/api/software/hide',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id})}); }
      else { await api('/api/software/custom/'+id,{method:'DELETE'}); }
    }
    BATCH.sel.software=new Set(); await loadSoftware(true); renderSoftware();
  }});
  const grid = document.createElement('div'); grid.className = 'site-card-grid';
  list.forEach(s => {
    const opened = openApps.find(a => a.id === s.id);
    const card = document.createElement('div'); card.className = 'site-card' + (opened ? ' open' : '') + (mode?' batch-item':'');
    const statusHtml = (s.type === 'url') ? '' : `<div style="font-size:11px;color:${s.exists ? '#4ade80' : '#f87171'};">${s.exists ? '✅ 已就绪' : '❌ 路径不存在'}</div>`;
    card.innerHTML = `<div class="sc-name-row"><span class="sc-name-text" title="${escapeHtml(s.name)}">${escapeHtml(s.name)}</span></div><div class="sc-desc">${escapeHtml(s.desc || '')}</div>${statusHtml}<div class="sc-actions"></div>`;
    const nameRow = card.querySelector('.sc-name-row');
    const acts = card.querySelector('.sc-actions');
    const addBtn = (label, cls, fn) => { const b = document.createElement('button'); b.className = 'btn tiny ' + cls; b.textContent = label; on(b, 'click', e => { e.stopPropagation(); fn(e); }); acts.appendChild(b); return b; };
    const openWeb = () => { soundClick(); addOpenApp({ id: s.id, name: s.name, icon: '🌐', type: 'url', url: s.url }); openWebview(s.url, s.name, s.id); };
    const launch = async (btn) => {
      if (btn && btn.disabled) return; soundClick(); let old = '';
      if (btn) { btn.disabled = true; old = btn.textContent; btn.textContent = '启动中…'; }
      await _releaseTopForExternal();
      const r = await api('/api/software/launch', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({id: s.id}) });
      if (btn) { btn.textContent = old; btn.disabled = false; }
      if (!r.ok) { showMessage('启动失败', r.message || '未知错误'); }
      else { if (s.type === 'bat' || s.type === 'cmd') { if (btn) { btn.textContent = '已启动 ✓'; setTimeout(() => { btn.textContent = old; }, 1500); } } else { showMessage('已启动', r.message || ''); } addOpenApp({ id: s.id, name: s.name, icon: s.type === 'exe' ? '🖥️' : (s.type === 'folder' ? '📁' : '⚙️'), type: s.type, url: s.url || '' }); }
      await loadSoftware(true); renderSoftware();
    };
    let primaryBtn = null;
    if (s.type === 'bat' || s.type === 'cmd') { primaryBtn = addBtn('启动服务', 'primary', e => launch(e.currentTarget)); if (s.url) addBtn('打开网页', 'ghost', () => openWeb()); }
    else if (s.type === 'exe') { primaryBtn = addBtn('启动', 'primary', e => launch(e.currentTarget)); }
    else if (s.type === 'folder') { primaryBtn = addBtn('打开文件夹', 'primary', e => launch(e.currentTarget)); }
    else if (s.type === 'url') { primaryBtn = addBtn('打开网页', 'primary', () => openWeb()); }
    if (s.type !== 'url' && s.path) nameRow.insertBefore(dirIconBtn(s.path), nameRow.firstChild.nextSibling);
    if (mode) card.prepend(batchCheckbox('software', s.id));
    nameRow.appendChild(flagButtons('app', s.id));
    if (s.builtin) {
      addBtn('🗑 移除', 'danger', () => {
        confirmDialog('移除应用',`确定从中心移除「${s.name}」吗？可在「已隐藏」中恢复。`, async () => {
        soundClick();
        const r = await api('/api/software/hide', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({id: s.id}) });
        if (r.ok) { await loadSoftware(true); renderSoftware(); } else showMessage('移除失败', r.message || '');
        });
      });
    } else {
      addBtn('✏️ 编辑', 'ghost', () => openSwEditor(s));
      addBtn('🗑 删除', 'danger', () => {
        confirmDialog('删除应用',`确定删除「${s.name}」吗？`, async () => {
        soundClick();
        const r = await api('/api/software/custom/' + s.id, { method: 'DELETE' });
        if (r.ok) { await loadSoftware(true); renderSoftware(); } else showMessage('删除失败', r.message || '');
        });
      });
    }
    on(card, 'click', () => {
      if (mode) { const cb=card.querySelector('.batch-check'); if(cb){ cb.checked=!cb.checked; cb.onchange(); } return; }
      if (opened) { activateOpenApp(s.id); return; }
      if (s.type === 'url' || (s.type === 'bat' && s.url)) { openWeb(); return; }
      if (primaryBtn) primaryBtn.click();
    });
    grid.appendChild(card);
  });
  box.innerHTML = ''; box.appendChild(grid);
  renderHiddenPanel();
}
function renderHiddenPanel() {
  const panel = $('#swHiddenPanel'), count = $('#swHiddenCount');
  if (!panel) return;
  if (count) count.textContent = SOFT_HIDDEN.length;
  if (!SOFT_HIDDEN.length) { panel.style.display = 'none'; panel.innerHTML = ''; return; }
  panel.innerHTML = '<div class="sw-hidden-head">已隐藏的应用（可随时恢复）：</div>';
  SOFT_HIDDEN.forEach(h => {
    const row = document.createElement('div'); row.className = 'sw-hidden-row';
    row.innerHTML = `<span class="sw-hidden-name">${escapeHtml(h.name)}</span><span class="sw-hidden-kind">${h.builtin ? '内置' : '自定义'}</span>`;
    const rb = document.createElement('button'); rb.className = 'btn ghost tiny'; rb.textContent = '恢复';
    on(rb, 'click', async () => {
      soundClick();
      const r = await api('/api/software/hide/' + h.id, { method: 'DELETE' });
      if (r.ok) { await loadSoftware(true); renderSoftware(); renderHiddenPanel(); } else showMessage('恢复失败', r.message || '');
    });
    row.appendChild(rb); panel.appendChild(row);
  });
}
function renderSoftCatTabs() {
  const tabs = $('#swCatTabs'); const mineTabs = $('#swMineTabs');
  if (!tabs) return; tabs.innerHTML = ''; if (mineTabs) mineTabs.innerHTML = '';
  const mk = (container, id, label, active, builtin, cat) => {
    const b = document.createElement('button'); b.className = 'tab' + (active ? ' active' : ''); b.dataset.fcat = id;
    b.innerHTML = `<span>${escapeHtml(label)}</span>`;
    if (!builtin) {
      const del = document.createElement('span'); del.className = 'tab-del'; del.textContent = '✕'; del.title = '删除分类';
      on(del, 'click', e => {
        e.stopPropagation();
        confirmDialog('删除分类',`确定删除分类「${label}」吗？该分类下的软件会归入「其他」。`, async () => {
        const r = await api('/api/software/cats/' + id, { method: 'DELETE' });
        if (r.ok) { SOFT_CATS = SOFT_CATS.filter(c => c.id !== id); if (softwareCat === id) softwareCat = 'all'; await loadSoftware(true); renderSoftware(); }
        else showMessage('删除失败', r.message || '');
        });
      });
      b.appendChild(del);
    }
    on(b, 'click', (ev) => { $$('#swCatTabs .tab, #swMineTabs .tab').forEach(t => t.classList.remove('active')); b.classList.add('active'); softwareCat = id; renderSoftware(); soundClick();
      // 鼠标点分类 tab 时退出快捷键导航态：清掉卡片高亮与旧索引，避免之后按回车又启动列表里的某张卡片
      if(ev && ev.isTrusted && ev.detail>0){ kbArea['software']='tabs'; delete kbFocusIdx['software']; delete kbFocusIdx['sw-cat']; delete kbFocusIdx['sw-mine']; const sm=$('#softwareModal'); if(sm) sm.querySelectorAll('.kb-focus').forEach(x=>x.classList.remove('kb-focus')); }
    });
    container.appendChild(b);
  };
  mk(tabs, 'all', '全部', softwareCat === 'all', true);
  SOFT_CATS.forEach(c => mk(tabs, c.id, c.name, softwareCat === c.id, !!c.builtin, c));
  if (mineTabs) {
    mk(mineTabs, 'like', '❤️ 喜欢', softwareCat === 'like', true);
    mk(mineTabs, 'star', '⭐ 收藏', softwareCat === 'star', true);
  }
}
function bindSoftwareCatTabs() { renderSoftCatTabs(); }

let swEditingId = null;
function swFillCatSelect(sel, current) {
  sel.innerHTML = '';
  SOFT_CATS.forEach(c => { const o = document.createElement('option'); o.value = c.id; o.textContent = c.name; if (c.id === current) o.selected = true; sel.appendChild(o); });
  const nw = document.createElement('option'); nw.value = '__new__'; nw.textContent = '＋ 新建分类…'; sel.appendChild(nw);
}
function openSwEditor(item) {
  swEditingId = item ? item.id : null;
  $('#swEditTitle').textContent = item ? '编辑软件' : '添加软件';
  $('#swEditName').value = item ? item.name : '';
  $('#swEditDesc').value = item ? (item.desc || '') : '';
  $('#swEditType').value = item ? (item.type || 'exe') : 'exe';
  $('#swEditPath').value = item ? (item.path || '') : '';
  $('#swEditUrl').value = item ? (item.url || '') : '';
  $('#swEditIcon').value = item ? (item.icon || '') : '';
  swFillCatSelect($('#swEditCat'), item ? item.cat : 'tool');
  openModal('#swEditModal');
}
// 输入路径时按扩展名自动切换类型
function swAutoType(){
  const inp = $('#swEditPath'), sel = $('#swEditType');
  if(!inp || !sel) return;
  const v = inp.value.trim().toLowerCase();
  if(v.endsWith('.cmd')) sel.value = 'cmd';
  else if(v.endsWith('.bat')) sel.value = 'bat';
  else if(v.endsWith('.exe')) sel.value = 'exe';
}
async function saveSwEditor() {
  const body = {
    name: $('#swEditName').value.trim(),
    desc: $('#swEditDesc').value.trim(),
    type: $('#swEditType').value,
    path: $('#swEditPath').value.trim(),
    url: $('#swEditUrl').value.trim(),
    icon: $('#swEditIcon').value.trim(),
    cat: $('#swEditCat').value,
  };
  if (body.cat === '__new__') {
    const cname = prompt('新分类名称：'); if (cname == null) return;
    const r = await api('/api/software/cats', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({name: cname.trim()}) });
    if (!r.ok) { showMessage('失败', r.message || ''); return; }
    SOFT_CATS.push(r.cat); body.cat = r.cat.id;
  }
  if (!body.name) { showMessage('提示', '请填写名称'); return; }
  const r = swEditingId
    ? await api('/api/software/custom/' + swEditingId, { method:'PUT', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body) })
    : await api('/api/software/custom', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body) });
  if (!r.ok) { showMessage('保存失败', r.message || ''); return; }
  closeModal($('#swEditModal'));
  await loadSoftware(true); renderSoftware();
}

let swScanItems = [];
async function swBrowse(dir) {
  const r = await api('/api/software/browse', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({dir: dir || ''}) });
  const pick = $('#swScanPick'); if (!pick) return;
  if (!r.ok) { pick.innerHTML = `<div class="sw-scan-empty">${escapeHtml(r.message || '无法读取目录')}</div>`; return; }
  $('#swScanDir').value = r.dir;
  let quickHtml = '';
  if (r.quick && r.quick.length) {
    quickHtml = '<div class="sw-quick">' + r.quick.map(q => `<button class="sw-quick-item" data-quick="${escapeHtml(q.dir)}">${escapeHtml(q.label)}</button>`).join('') + '</div>';
  }
  let driveHtml = '';
  if (r.drives && r.drives.length) {
    driveHtml = '<div class="sw-quick">' + r.drives.map(d => `<button class="sw-quick-item sw-drive" data-quick="${escapeHtml(d.dir)}">${escapeHtml(d.label)}</button>`).join('') + '</div>';
  }
  let html = quickHtml + driveHtml + `<div class="sw-breadcrumb">📁 ${escapeHtml(r.dir)}</div><div class="sw-dir-grid">`;
  if (r.parent) html += `<button class="sw-dir-item" data-up="1">⬆️ 上级目录</button>`;
  if (!r.dirs.length) html += `<span class="sw-dir-empty">无子目录</span>`;
  r.dirs.forEach(d => { html += `<button class="sw-dir-item" data-dir="${escapeHtml(d)}">📂 ${escapeHtml(d)}</button>`; });
  html += '</div>';
  pick.innerHTML = html;
  const join = (base, sub) => base.replace(/[\\/]+$/, '') + '\\' + sub;
  pick.querySelectorAll('[data-dir]').forEach(b => on(b, 'click', () => swBrowse(join(r.dir, b.dataset.dir))));
  pick.querySelectorAll('[data-quick]').forEach(b => on(b, 'click', () => swBrowse(b.dataset.quick)));
  const up = pick.querySelector('[data-up]'); if (up) on(up, 'click', () => swBrowse(r.parent));
}
async function docBrowse(dir) {
  const r = await api('/api/software/browse', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({dir: dir || ''}) });
  const pick = $('#officeDocPick'); if (!pick) return;
  if (!r.ok) { pick.innerHTML = `<div class="sw-dir-empty">${escapeHtml(r.message || '无法读取目录')}</div>`; return; }
  const dirInp = $('#officeDocDir');
  if (dirInp) dirInp.value = r.dir;
  let quickHtml = '';
  if (r.quick && r.quick.length) {
    quickHtml = '<div class="sw-quick">' + r.quick.map(q => `<button class="sw-quick-item" data-quick="${escapeHtml(q.dir)}">${escapeHtml(q.label)}</button>`).join('') + '</div>';
  }
  let driveHtml = '';
  if (r.drives && r.drives.length) {
    driveHtml = '<div class="sw-quick">' + r.drives.map(d => `<button class="sw-quick-item sw-drive" data-quick="${escapeHtml(d.dir)}">${escapeHtml(d.label)}</button>`).join('') + '</div>';
  }
  let html = quickHtml + driveHtml + `<div class="sw-breadcrumb">📁 ${escapeHtml(r.dir)}</div><div class="sw-dir-grid">`;
  if (r.parent) html += `<button class="sw-dir-item" data-up="1">⬆️ 上级目录</button>`;
  if (!r.dirs.length) html += `<span class="sw-dir-empty">无子目录</span>`;
  r.dirs.forEach(d => { html += `<button class="sw-dir-item" data-dir="${escapeHtml(d)}">📂 ${escapeHtml(d)}</button>`; });
  html += '</div>';
  pick.innerHTML = html;
  const join = (base, sub) => base.replace(/[\\/]+$/, '') + '\\' + sub;
  pick.querySelectorAll('[data-dir]').forEach(b => on(b, 'click', () => docBrowse(join(r.dir, b.dataset.dir))));
  pick.querySelectorAll('[data-quick]').forEach(b => on(b, 'click', () => docBrowse(b.dataset.quick)));
  const up = pick.querySelector('[data-up]'); if (up) on(up, 'click', () => docBrowse(r.parent));
}
function swRenderScanRows() {
  const box = $('#swScanList'); if (!box) return;
  const bar = $('#swScanBar'), all = $('#swScanAll'), count = $('#swScanCount');
  box.innerHTML = '';
  const visible = swScanItems.map((it, idx) => ({ it, idx })).filter(x => !x.it._excluded);
  if (!visible.length) { if (bar) bar.style.display = 'none'; box.innerHTML = '<div class="site-empty">无可添加项</div>'; return; }
  if (bar) bar.style.display = 'flex';
  if (count) count.textContent = `已选 ${visible.length} / ${swScanItems.length}`;
  if (all) all.checked = true;
  visible.forEach(({ it, idx }) => {
    const isMain = it.main !== false;
    const row = document.createElement('div'); row.className = 'sw-scan-row' + (isMain ? '' : ' aux');
    row.innerHTML = `<label class="sw-scan-check"><input type="checkbox" ${isMain ? 'checked' : ''} data-idx="${idx}"></label>
      <div class="sw-scan-main">
        <div class="sw-scan-top"><input class="sw-scan-name" type="text" value="${escapeHtml(it.name)}"><span class="sw-scan-kind">${it.type === 'bat' ? '⚙️ 服务型' : '🖥️ 程序'}${isMain ? '' : ' · 附属'}</span></div>
        <div class="sw-scan-path" title="${escapeHtml(it.path)}">${escapeHtml(it.path)}</div>
      </div>
      <select class="sw-scan-cat"></select>
      <button class="sw-row-del" title="排除此项" type="button">✕</button>`;
    const sel = row.querySelector('.sw-scan-cat');
    SOFT_CATS.forEach(c => { const o = document.createElement('option'); o.value = c.id; o.textContent = c.name; sel.appendChild(o); });
    sel.value = it.type === 'bat' ? 'service' : 'tool';
    on(row.querySelector('.sw-row-del'), 'click', () => { it._excluded = true; swRenderScanRows(); });
    box.appendChild(row);
  });
}
async function swScanGo() {
  const dir = $('#swScanDir').value.trim();
  if (!dir) { showMessage('提示', '请先选择或粘贴目录'); return; }
  const r = await api('/api/software/scan-dir', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({dir}) });
  const box = $('#swScanList'); if (!box) return;
  if (!r.ok) { const bar = $('#swScanBar'); if (bar) bar.style.display = 'none'; box.innerHTML = `<div class="site-empty">${escapeHtml(r.message || '扫描失败')}</div>`; return; }
  swScanItems = (r.items || []).map(it => ({ ...it, _excluded: false }));
  swRenderScanRows();
}
async function swScanLnk(){
  const r=await api('/api/lnk/scan',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
  const box=$('#swScanList'); if(!box) return;
  if(!r.ok){ const bar=$('#swScanBar'); if(bar) bar.style.display='none'; box.innerHTML=`<div class="site-empty">${escapeHtml(r.message||'扫描失败')}</div>`; return; }
  swScanItems=(r.items||[]).map(it=>({...it,type:'lnk',main:true,_excluded:false}));
  swRenderScanRows();
}
async function swScanConfirm() {
  const rows = [...document.querySelectorAll('#swScanList .sw-scan-row')];
  let added = 0, fail = 0;
  for (const row of rows) {
    const cb = row.querySelector('input[type=checkbox]'); if (!cb.checked) continue;
    const it = swScanItems[+cb.dataset.idx]; if (!it || it._excluded) continue;
    const body = {
      name: row.querySelector('.sw-scan-name').value.trim() || it.name,
      desc: it.desc || '',
      type: it.type,
      path: it.path,
      url: '',
      cat: row.querySelector('.sw-scan-cat').value,
      icon: '',
    };
    const r = await api('/api/software/custom', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body) });
    if (r.ok) added++; else fail++;
  }
  closeModal($('#swScanModal'));
  await loadSoftware(true); renderSoftware();
  showMessage('完成', `已添加 ${added} 个${fail ? `，失败 ${fail} 个` : ''}。`);
}

// ==================== 设置面板与拖拽 ====================
function renderSettings(){ renderAppSortList(); renderWallpaperSettings(); renderDesktop(); }
// ==================== 桌面页签：自启 / 体检 / 文件夹 / 系统入口 ====================
function _deskSettings(){ return (DATA && DATA.settings) || {}; }

async function renderDesktop(){
  const s=_deskSettings();
  const at=$('#autostartToggle'); if(at) at.checked=!!s.autostart;
  // 自启以注册表真实状态为准，异步回填
  try{ const r=await api('/api/autostart'); if(r&&r.ok && at) at.checked=!!r.enabled; }catch(e){}
  renderFolderList(); renderSysEntries(); renderClipboard(); renderReminders(); refreshIconPreview(); refreshAnimPreview(); bindDesktopOnce();
}

function bindDesktopOnce(){
  const root=$('#tab-desktop'); if(!root || root.dataset.bound) return; root.dataset.bound='1';
  const at=$('#autostartToggle'); if(at) on(at,'change',async()=>{
    const r=await api('/api/autostart',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({enabled:at.checked})});
    if(r&&r.ok){ at.checked=!!r.enabled; showMessage('成功', at.checked?'已开启开机自启':'已关闭开机自启'); } else showMessage('失败', r.message||'操作失败');
  });
  const hb=$('#healthCheckBtn'); if(hb) on(hb,'click',runHealthCheck);
  const ub=$('#updateCheckBtn'); if(ub) on(ub,'click',checkUpdate);
  const db=$('#diagReportBtn'); if(db) on(db,'click',genDiagReport);
  fetchVersion();
  const fb=$('#folderAddBtn'); if(fb) on(fb,'click',addFolder);
  const fl=$('#folderList'); if(fl) on(fl,'click',e=>{
    const li=e.target.closest('.sort-item'); if(!li) return;
    const id=li.dataset.id, act=e.target.dataset.act;
    if(act==='open'){ openFolderByPath(li.dataset.path); }
    else if(act==='del'){ confirmDialog('删除文件夹',`确定移除「${li.dataset.name}」吗？`, async ()=>{ await api('/api/folders/'+id,{method:'DELETE'}); await refresh(); }); }
  });
  const sg=$('#sysEntryGrid'); if(sg) on(sg,'click',async e=>{
    const b=e.target.closest('.sys-entry'); if(!b) return;
    await _releaseTopForExternal();
    const r=await api('/api/system/open',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:b.dataset.id})});
    if(!r.ok) showMessage('打开失败', r.message||'未知错误');
  });
  const cc=$('#clipClearBtn'); if(cc) on(cc,'click',async ()=>{
    await api('/api/clipboard',{method:'DELETE'}); renderClipboard();
  });
  const cl=$('#clipList'); if(cl) on(cl,'click',async e=>{
    const li=e.target.closest('.sort-item'); if(!li) return;
    const act=e.target.dataset.act, id=li.dataset.id;
    if(act==='copy'){ copyPlainText(li.dataset.text); }
    else if(act==='del'){ await api('/api/clipboard/'+id,{method:'DELETE'}); renderClipboard(); }
  });
  const ra=$('#remAddBtn'); if(ra) on(ra,'click',addReminder);
  const rl=$('#remList'); if(rl) on(rl,'click',async e=>{
    const li=e.target.closest('.sort-item'); if(!li) return;
    const act=e.target.dataset.act, id=li.dataset.id;
    if(act==='done'){ await api('/api/reminders/'+id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({done:true})}); renderReminders(); }
    else if(act==='del'){ await api('/api/reminders/'+id,{method:'DELETE'}); renderReminders(); }
  });
  const upBtn=$('#iconUploadBtn'), upFile=$('#iconUploadFile');
  if(upBtn&&upFile) on(upBtn,'click',()=>upFile.click());
  const iconPick=$('#iconPickBtn');
  if(iconPick) on(iconPick,'click',()=>fsOpen('icon_library',{types:'image', pickOnly:true, title:'选择启动器图标', onDone: (urls,items)=>{ if(urls&&urls[0]) openIconCropSrc(urls[0], items&&items[0]&&items[0].name); }}));
  if(upFile) on(upFile,'change',e=>{
    const f=e.target.files[0]; if(!f) return;
    const rd=new FileReader();
    rd.onload=()=>openIconCropSrc(rd.result);
    rd.readAsDataURL(f);
    e.target.value='';
  });
  const icConfirm=$('#iconCropConfirmBtn'), icCancel=$('#iconCropCancelBtn');
  if(icConfirm) on(icConfirm,'click',()=>{
    if(typeof Cropper==='undefined'||!iconCropper){ closeModal($('#iconCropModal')); return; }
    iconCropper.getCroppedCanvas({width:256,height:256,imageSmoothingEnabled:true,imageSmoothingQuality:'high'}).toBlob(async blob=>{
      closeModal($('#iconCropModal'));
      if(iconCropper){ iconCropper.destroy(); iconCropper=null; }
      if(blob) applyIconBlob(blob);
    },'image/png');
  });
  if(icCancel) on(icCancel,'click',()=>{ closeModal($('#iconCropModal')); if(iconCropper){ iconCropper.destroy(); iconCropper=null; } });

  const animUpBtn=$('#animUploadBtn'), animUpFile=$('#animUploadFile');
  if(animUpBtn&&animUpFile) on(animUpBtn,'click',()=>animUpFile.click());
  const animPick=$('#animPickBtn');
  if(animPick) on(animPick,'click',()=>fsOpen('anim',{types:'media', pickOnly:true, title:'选择品牌动画', onDone: (urls,items)=>{ const it=items&&items[0]; if(it&&urls&&urls[0]) openAnimCrop(animItemFromEntry(it,urls[0])); else if(urls&&urls[0]) openAnimCrop(fsAnimItemFromUrl(urls[0])); }}));
  if(animUpFile) on(animUpFile,'change',async e=>{
    const f=e.target.files[0]; if(!f) return;
    const fd=new FormData(); fd.append('file',f);
    const r=await api('/api/anim-icon/upload',{method:'POST',body:fd});
    e.target.value='';
    if(r&&r.ok&&r.item){ if(r.reused) showMessage('提示','库内已有相同动画，已直接选用'); openAnimCrop(r.item); } else showMessage('失败',(r&&r.message)||'上传动画失败');
  });
  const animReset=$('#animResetBtn');
  if(animReset) on(animReset,'click',async ()=>{
    const r=await api('/api/anim-icon/reset',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
    if(r&&r.ok){ showMessage('成功','已恢复默认线标'); renderBrandAnim(); refreshAnimPreview(); }
  });
  const iconHist=$('#iconHistoryBtn');
  if(iconHist) on(iconHist,'click',()=>fsOpen('icon_history',{types:'image', pickOnly:true, title:'历史图标', onDone:(urls,items)=>{ if(urls&&urls[0]) openIconCropSrc(urls[0], items&&items[0]&&items[0].name); }}));
  const iconReset=$('#iconResetBtn');
  if(iconReset) on(iconReset,'click',async ()=>{
    const r=await api('/api/icon/reset',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
    if(r&&r.ok){ showMessage('成功','已恢复默认图标'); refreshIconPreview(); if(window.shellAPI&&window.shellAPI.setIcon) window.shellAPI.setIcon(); }
    else showMessage('失败',(r&&r.message)||'恢复默认图标失败');
  });
  const animHist=$('#animHistoryBtn');
  if(animHist) on(animHist,'click',()=>fsOpen('anim_history',{types:'media', pickOnly:true, title:'历史动画', onDone:(urls,items)=>{ if(urls&&urls[0]) openAnimCrop(fsAnimItemFromUrl(urls[0])); }}));
  const acConfirm=$('#animCropConfirmBtn'), acCancel=$('#animCropCancelBtn');
  if(acConfirm) on(acConfirm,'click',()=>animCropConfirm());
  if(acCancel) on(acCancel,'click',()=>{ closeModal($('#animCropModal')); if(animCropper){ animCropper.destroy(); animCropper=null; } });
}

async function fetchVersion(){
  const label=$('#appVersionLabel'); if(!label) return;
  try{ const r=await api('/api/update/check',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}); if(r&&r.version) label.textContent=r.version; }catch(e){}
}

async function checkUpdate(){
  const r=await api('/api/update/check',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
  if(r&&r.version){ const label=$('#appVersionLabel'); if(label) label.textContent=r.version; }
  if(!r||!r.ok){ showMessage('检查更新', (r&&r.message)||'请求失败'); return; }
  if(!r.configured){ showMessage('检查更新', '未配置更新地址，当前版本 '+(r.version||'?')); return; }
  if(r.update){ showMessage('发现新版本', `当前 ${r.version} → 最新 ${r.remote_version}${r.notes?'：'+r.notes:''}`); }
  else showMessage('检查更新', '已是最新版本（'+(r.version||'?')+'）');
}

async function genDiagReport(){
  const r=await api('/api/diag/report',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
  if(!r||!r.ok){ showMessage('诊断失败', (r&&r.message)||'未知错误'); return; }
  const s=(r.report&&r.report.summary)||{};
  showMessage('诊断完成', `✅${s.ok||0} ⚠️${s.warn||0} ❌${s.fail||0}；报告已保存：${r.txt||''}`);
}

async function runHealthCheck(){
  const list=$('#healthList'); if(!list) return;
  const r=await api('/api/health-check',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
  list.innerHTML='';
  if(!r||!r.ok){ showMessage('体检失败', (r&&r.message)||'未知错误'); return; }
  const items=r.items||[];
  if(!items.length){ list.innerHTML='<li class="hint">暂无本地应用 / 软件条目</li>'; return; }
  items.forEach(it=>{
    const li=document.createElement('li'); li.className='sort-item'+(it.exists?'':' broken');
    li.dataset.id=it.id; li.dataset.path=it.path||''; li.dataset.name=it.name||'?';
    const tag=it.kind==='custom'?'自定义':(it.type||'app');
    li.innerHTML=`<span class="he-name">${escapeHtml(it.name||'?')}</span><span class="he-tag">${escapeHtml(tag)}</span>`+
      `<span class="he-path">${escapeHtml(it.path||'（无路径）')}</span>`+
      `<span class="he-act">${it.exists?'✅ 正常':'❌ 失效'}</span>`;
    list.appendChild(li);
  });
  const broken=(r.broken||[]).length;
  showMessage('体检完成', broken?`发现 ${broken} 个失效条目，已在列表中标红。`:'所有本地条目路径均有效。');
}

function renderFolderList(){
  const list=$('#folderList'); if(!list) return; list.innerHTML='';
  const folders=DATA.folders||[];
  if(!folders.length){ list.innerHTML='<li class="hint">还没有常用文件夹，添加后可在此快速打开</li>'; return; }
  folders.forEach(f=>{
    const li=document.createElement('li'); li.className='sort-item';
    li.dataset.id=f.id; li.dataset.path=f.path||''; li.dataset.name=f.name||'?';
    li.innerHTML=`<span class="he-name">${escapeHtml(f.name||'?')}</span><span class="he-path">${escapeHtml(f.path||'')}</span>`+
      `<span class="he-act"><button class="btn ghost tiny" data-act="open">打开</button> <button class="btn ghost tiny" data-act="del">移除</button></span>`;
    list.appendChild(li);
  });
}

async function addFolder(){
  const name=$('#folderNameInput'), path=$('#folderPathInput');
  if(!name||!path) return;
  const nm=name.value.trim(), p=path.value.trim();
  if(!nm||!p){ showMessage('提示','请填写名称与路径'); return; }
  const r=await api('/api/folders',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:nm,path:p})});
  if(!r.ok){ showMessage('添加失败', r.message||'未知错误'); return; }
  name.value=''; path.value='';
  await refresh();
}

async function renderSysEntries(){
  const grid=$('#sysEntryGrid'); if(!grid) return; grid.innerHTML='';
  let entries=[];
  try{ const r=await api('/api/system/entries'); if(r&&r.ok) entries=r.entries||[]; }catch(e){}
  entries.forEach(en=>{
    const b=document.createElement('button'); b.type='button'; b.className='sys-entry'; b.dataset.id=en.id;
    b.innerHTML=`<span class="sys-icon">${en.icon}</span><span class="sys-name">${escapeHtml(en.name)}</span>`;
    grid.appendChild(b);
  });
}

async function refreshIconPreview(){
  let cur={png:false};
  try{ const r=await api('/api/icon/current'); if(r&&r.ok) cur=r; }catch(e){}
  const html=cur.png?`<img src="/static/ico/icon.png?t=${Date.now()}" alt="当前图标">`:'<span class="icon-preview-default">☁</span>';
  const box=$('#iconSwitchPreview'); if(box) box.innerHTML=html;
  renderBrandAnim();
  refreshFavicon();
}

// 标签页 / 窗口 favicon 跟随当前启动器图标；无自定义图标时回退浏览器默认。
async function refreshFavicon(){
  let cur={png:false};
  try{ const r=await api('/api/icon/current'); if(r&&r.ok) cur=r; }catch(e){}
  let link=document.querySelector('link[rel="icon"]');
  if(cur.png){
    if(!link){ link=document.createElement('link'); link.rel='icon'; document.head.appendChild(link); }
    link.href='/static/ico/icon.ico';
  } else if(link){
    link.href='';
  }
}

// 素材底色 -> 显示层混合模式：白底 multiply 去白，黑底 screen 去黑，其余正常叠加
function _bgBlendClass(bg){
  if(bg==='white') return 'blend-multiply';
  if(bg==='black') return 'blend-screen';
  return '';
}
// 开场遮盖底色类：白素材配浅纸底，黑素材配深底，普通用中性底
function _bgShadeClass(bg){
  if(bg==='white') return 'bg-light';
  if(bg==='black') return 'bg-dark';
  return '';
}

// 爱心异形轮廓：归一化(0~1)贝塞尔路径；clipPath 用心形闭合轮廓，根茎叶仅作描边装饰。
// 心形整体上移居中，避免图标在按键内偏下；顶部留出茎与叶片空间。
const _HEART_FRUIT_D =
  'M0.50 0.89 C0.20 0.67 0.08 0.46 0.14 0.31 C0.20 0.17 0.39 0.16 0.50 0.31 ' +
  'C0.61 0.16 0.80 0.17 0.86 0.31 C0.92 0.46 0.80 0.67 0.50 0.89 Z';
// 茎先向左挺立一小段，再向右明显拱弯，柳叶接在茎顶朝右展开，悬于心形上方不搭主体。
const _HEART_VINE_D =
  'M0.50 0.31 C0.47 0.26 0.44 0.20 0.45 0.15 C0.48 0.10 0.58 0.07 0.66 0.06 ' +
  'M0.66 0.06 C0.74 0.02 0.86 0.03 0.90 0.09 C0.92 0.14 0.84 0.17 0.77 0.14 C0.70 0.11 0.67 0.08 0.66 0.06';

// 注入全局隐藏 SVG clipPath，供素材元素定格后保持爱心异形轮廓。
function _ensureBrandClip(){
  let svg=document.getElementById('brandClipDef');
  if(svg) return svg;
  const ns='http://www.w3.org/2000/svg';
  svg=document.createElementNS(ns,'svg');
  svg.id='brandClipDef'; svg.setAttribute('width','0'); svg.setAttribute('height','0');
  svg.style.position='absolute'; svg.style.pointerEvents='none'; svg.style.opacity='0';
  const defs=document.createElementNS(ns,'defs');
  const cp=document.createElementNS(ns,'clipPath'); cp.id='brandBlobClip';
  cp.setAttribute('clipPathUnits','objectBoundingBox');
  const fruit=document.createElementNS(ns,'path');
  fruit.setAttribute('d',_HEART_FRUIT_D);
  cp.appendChild(fruit); defs.appendChild(cp); svg.appendChild(defs);
  document.body.appendChild(svg);
  return svg;
}

// 开场转场：先沿爱心轮廓描边勾勒边框，再在心形轮廓内把素材由小弹性放大；定格由 clipPath 维持异形。
// wrap: 品牌键容器；source: video/img；done 在结束后回调。
function _playBrandWipe(wrap, source, crop, done){
  const ns='http://www.w3.org/2000/svg';
  const svg=document.createElementNS(ns,'svg');
  svg.setAttribute('viewBox','0 0 1 1');
  svg.setAttribute('preserveAspectRatio','none');
  svg.style.position='absolute'; svg.style.inset='0'; svg.style.zIndex='2';
  svg.style.width='100%'; svg.style.height='100%'; svg.style.pointerEvents='none';
  const fruit=document.createElementNS(ns,'path');
  fruit.setAttribute('d',_HEART_FRUIT_D);
  fruit.setAttribute('fill','none');
  fruit.setAttribute('stroke','rgba(245,185,60,.95)');
  fruit.setAttribute('stroke-width','0.03');
  fruit.setAttribute('stroke-linejoin','round');
  const vine=document.createElementNS(ns,'path');
  vine.setAttribute('d',_HEART_VINE_D);
  vine.setAttribute('fill','none');
  vine.setAttribute('stroke','rgba(245,185,60,.95)');
  vine.setAttribute('stroke-width','0.024');
  vine.setAttribute('stroke-linecap','round');
  svg.appendChild(fruit); svg.appendChild(vine);
  wrap.appendChild(svg);

  let fLen=1, vLen=1;
  try{ fLen=fruit.getTotalLength(); }catch(_){}
  try{ vLen=vine.getTotalLength(); }catch(_){}
  fruit.style.strokeDasharray=fLen; fruit.style.strokeDashoffset=fLen;
  vine.style.strokeDasharray=vLen; vine.style.strokeDashoffset=vLen;

  // 描边段先把素材严格隐藏（visibility 压住 video 解码合成层），轮廓成型后再渐显放大。
  source.style.opacity='0';
  source.style.visibility='hidden';
  source.style.transform='scale(0.55)';

  const T1=700, T2=1100, TOTAL=T1+T2, P1=T1/TOTAL;
  const c1=1.70158, c3=c1+1; // easeOutBack 回弹系数
  let start=null;
  function frame(){
    const now=Date.now(); if(start===null) start=now;
    const p=Math.min(1,(now-start)/TOTAL);
    // 描边段：心形与根茎叶逐段勾勒，素材保持隐藏
    if(p<P1){
      const q=p/P1;
      fruit.style.strokeDashoffset=fLen*(1-q);
      vine.style.strokeDashoffset=vLen*(1-q);
      source.style.visibility='hidden';
    } else {
      fruit.style.strokeDashoffset=0; vine.style.strokeDashoffset=0;
    }
    // 放大段：素材在心形轮廓内由小弹性放大并渐显充满
    if(p>P1){
      const r=(p-P1)/(1-P1);
      const back=1+c3*Math.pow(r-1,3)+c1*Math.pow(r-1,2);
      source.style.visibility='visible';
      source.style.opacity=Math.min(1,r*1.25).toFixed(3);
      source.style.transform='scale('+(0.55+0.45*back).toFixed(3)+')';
    }
    if(p<1){ setTimeout(frame,16); }
    else{
      source.style.visibility='visible';
      source.style.transform='scale(1)';
      source.style.opacity='1';
      done&&done();
    }
  }
  setTimeout(frame,16);
}

// 释放特效时重播品牌图标矢量动画：复用当前素材，重跑描边勾勒+弹性放大，不重建素材、不重新拉取接口。
function replayBrandWipe(){
  const btn=$('#sunIcon'); if(!btn) return;
  const wrap=btn.querySelector('.brand-anim')||btn.querySelector('.brand-icon');
  if(!wrap) return;
  wrap.querySelectorAll('svg').forEach(s=>s.remove());
  const source=wrap.querySelector('video')||wrap.querySelector('img');
  if(!source) return;
  _playBrandWipe(wrap, source, {}, ()=>{
    source.classList.remove('media-hidden');
    const v=wrap.querySelector('video'); if(v){ const p=v.play(); if(p&&p.catch) p.catch(()=>{}); }
  });
}

// 浏览器可能不自动触发插入后的 muted video，渲染后显式 play() 兜底循环
function _autoplayVideos(scope){
  (scope||document).querySelectorAll('video').forEach(v=>{
    v.muted = true;
    const p = v.play();
    if(p && p.catch) p.catch(()=>{});
  });
}

// 品牌键（启动器自身）显示优先级：品牌动画 > 自定义静态图标 > 默认七星线标。应用条目 DOCK 不受影响。
// 入场为圆形弹性放大，揭完后素材定格循环。
async function renderBrandAnim(){
  const btn=$('#sunIcon'); if(!btn) return;
  const svg=btn.querySelector('svg.brand-mark');
  let anim={active:false};
  try{ const r=await api('/api/anim-icon/current'); if(r&&r.ok) anim=r; }catch(e){}
  let icon={png:false};
  try{ const r=await api('/api/icon/current'); if(r&&r.ok) icon=r; }catch(e){}
  let box=btn.querySelector('.brand-anim');
  let iconEl=btn.querySelector('.brand-icon');
  if(anim.active && anim.url){
    const crop=anim.crop||{};
    const x=+crop.x||0, y=+crop.y||0, w=+crop.w||1, h=+crop.h||1;
    const iw=w>0?1/w:1, ih=h>0?1/h:1;
    const l=x/w*100, t=y/h*100;
    if(!box){ box=document.createElement('span'); btn.appendChild(box); }
    const blend=_bgBlendClass(anim.bg);
    box.className='brand-anim '+_bgShadeClass(anim.bg);
    _ensureBrandClip();
    const tag=anim.kind==='gif'?'img':'video';
    const clip='style="clip-path:url(#brandBlobClip)"';
    const media=tag==='video'
      ? `<video class="brand-anim-media media-hidden ${blend}" ${clip} src="${anim.url}" loop muted playsinline></video>`
      : `<img class="brand-anim-media media-hidden ${blend}" ${clip} src="${anim.url}" alt="">`;
    box.innerHTML=`<span class="brand-anim-inner" style="width:${(iw*100).toFixed(2)}%;height:${(ih*100).toFixed(2)}%;left:${(-l).toFixed(2)}%;top:${(-t).toFixed(2)}%;">${media}</span>`;
    box.hidden=false; box.style.display='';
    const v=box.querySelector('video');
    if(iconEl){ iconEl.hidden=true; iconEl.style.display='none'; }
    if(svg){ svg.hidden=true; svg.style.display='none'; }
    const source=v||box.querySelector('img');
    const startWipe=()=>_playBrandWipe(box, source, crop, ()=>{
      source.classList.remove('media-hidden');
      if(v){ const p=v.play(); if(p&&p.catch) p.catch(()=>{}); }
    });
    if(source.tagName==='IMG'){ if(source.complete) startWipe(); else source.onload=startWipe; }
    else if(v.readyState>=2){ startWipe(); }
    else { v.addEventListener('loadeddata', startWipe, {once:true}); }
    clearTimeout(btn._brandWipeTimer);
    btn._brandWipeTimer=setTimeout(()=>{
      source.classList.remove('media-hidden');
      if(v){ const p=v.play(); if(p&&p.catch) p.catch(()=>{}); }
    },2200);
  } else {
    if(box){ box.hidden=true; box.style.display='none'; box.innerHTML=''; }
    clearTimeout(btn._brandWipeTimer);
    if(icon.png){
      _ensureBrandClip();
      if(!iconEl){ iconEl=document.createElement('span'); iconEl.className='brand-icon'; btn.appendChild(iconEl); }
      iconEl.innerHTML=`<img class="media-hidden" style="clip-path:url(#brandBlobClip)" src="/static/ico/icon.png?t=${Date.now()}" alt="">`;
      iconEl.hidden=false; iconEl.style.display='';
      if(svg){ svg.hidden=true; svg.style.display='none'; }
      const img=iconEl.querySelector('img');
      const startWipe=()=>_playBrandWipe(iconEl, img, {}, ()=>{ img.classList.remove('media-hidden'); });
      if(img.complete) startWipe(); else img.onload=startWipe;
      btn._brandWipeTimer=setTimeout(()=>{
        img.classList.remove('media-hidden');
      },2200);
    } else {
      if(iconEl){ iconEl.hidden=true; iconEl.style.display='none'; iconEl.innerHTML=''; }
      if(svg){ svg.hidden=false; svg.style.display=''; }
    }
  }
}

function openIconCropSrc(src, sourceName){
  iconCropSource = sourceName || '';
  const img=$('#iconCropImage'); if(!img) return;
  img.src=src; openModal('#iconCropModal'); if(iconCropper){ iconCropper.destroy(); iconCropper=null; }
  img.onload=()=>{ try{ if(typeof Cropper!=='undefined'){ iconCropper=new Cropper(img,{aspectRatio:1,viewMode:1,background:false,autoCropArea:.9}); } }catch(_){ iconCropper=null; } };
}

async function applyIconBlob(blob){
  const fd=new FormData(); fd.append('file',blob,'icon.png');
  if(iconCropSource) fd.append('source', iconCropSource);
  const r=await api('/api/icon/apply',{method:'POST',body:fd});
  if(r&&r.ok){ showMessage('成功','启动器图标已切换'); refreshIconPreview(); if(window.shellAPI&&window.shellAPI.setIcon) window.shellAPI.setIcon(); } else showMessage('失败',(r&&r.message)||'应用图标失败');
}

// ===== 品牌动画图标 =====
async function refreshAnimPreview(){
  let cur={active:false};
  try{ const c=await api('/api/anim-icon/current'); if(c&&c.ok) cur=c; }catch(e){}
  const pv=$('#animSwitchPreview');
  if(pv){
    const pblend=_bgBlendClass(cur.bg);
    if(cur.active){
      pv.innerHTML = cur.kind==='gif'
        ? `<img class="${pblend}" src="${cur.url}?t=${Date.now()}" alt="">`
        : `<video class="${pblend}" src="${cur.url}" loop muted autoplay playsinline></video>`;
      _autoplayVideos(pv);
    } else pv.innerHTML='<span class="icon-preview-default">☁</span>';
  }
}

// 由文件浏览弹窗选中的本地文件 URL 构造动画条目对象，供裁剪弹窗使用。
function fsAnimItemFromUrl(url){
  let local='';
  if(url && url.includes('/api/fs/preview?path=')){ local=decodeURIComponent(url.split('path=')[1]||''); }
  const name=String(local.split(/[\\/]/).pop()||'动画');
  const ext=name.includes('.')?name.split('.').pop().toLowerCase():'';
  return {name, url, cover:'', kind: ext==='gif'?'gif':'video', bg:''};
}

// 由文件浏览器选中的条目构造动画裁剪对象；封面取库内 cover 子目录同名 png。
function animItemFromEntry(it, url){
  const name=String(it.name||'动画');
  const ext=(it.ext||(name.includes('.')?name.split('.').pop():'')||'').toLowerCase();
  const stem=name.slice(0, Math.max(0, name.length-ext.length-1));
  return {name, url, cover:`/static/ico/anim/cover/${stem}.png`, kind: ext==='gif'?'gif':'video', bg:''};
}


function openAnimCrop(item){
  animCurItem=item;
  const img=$('#animCropImage'); if(!img) return;
  if(animCropper){ animCropper.destroy(); animCropper=null; }
  img.src=item.cover||item.url;
  img.onerror=()=>{ if(img.src!==item.url) img.src=item.url; };
  const pv=$('#animCropPreview');
  const cblend=_bgBlendClass(item.bg);
  if(pv){
    pv.innerHTML = item.kind==='gif'
      ? `<span class="anim-preview-thumb"><img class="${cblend}" src="${item.url}" alt=""></span><span class="hint">GIF 循环预览</span>`
      : `<span class="anim-preview-thumb"><video class="${cblend}" src="${item.url}" loop muted autoplay playsinline></video></span><span class="hint">视频循环预览</span>`;
    _autoplayVideos(pv);
  }
  openModal('#animCropModal');
  img.onload=()=>{ try{ if(typeof Cropper!=='undefined'){ animCropper=new Cropper(img,{aspectRatio:1,viewMode:1,background:false,autoCropArea:.9}); } }catch(_){ animCropper=null; } };
}

async function animCropConfirm(){
  if(!animCurItem){ closeModal($('#animCropModal')); return; }
  let crop={x:0,y:0,w:1,h:1};
  if(animCropper){
    const d=animCropper.getData();
    const nw=+d.naturalWidth||d.width||1, nh=+d.naturalHeight||d.height||1;
    crop={x:+(d.x/nw).toFixed(4), y:+(d.y/nh).toFixed(4), w:+(d.width/nw).toFixed(4), h:+(d.height/nh).toFixed(4)};
  }
  const r=await api('/api/anim-icon/apply',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:animCurItem.name,crop})});
  closeModal($('#animCropModal'));
  if(animCropper){ animCropper.destroy(); animCropper=null; }
  if(r&&r.ok){ showMessage('成功','品牌动画已应用'); renderBrandAnim(); refreshAnimPreview(); }
  else showMessage('失败',(r&&r.message)||'应用动画失败');
}

function fmtRemTime(iso){
  try{ const d=new Date(iso); if(isNaN(d)) return iso;
    const p=n=>String(n).padStart(2,'0');
    return `${d.getMonth()+1}/${d.getDate()} ${p(d.getHours())}:${p(d.getMinutes())}`; }
  catch(e){ return iso; }
}

async function renderClipboard(){
  const list=$('#clipList'); if(!list) return; list.innerHTML='';
  let items=[];
  try{ const r=await api('/api/clipboard'); if(r&&r.ok) items=r.items||[]; }catch(e){}
  if(!items.length){ list.innerHTML='<li class="hint">暂无剪贴板记录</li>'; return; }
  items.forEach(c=>{
    const li=document.createElement('li'); li.className='sort-item'; li.dataset.id=c.id; li.dataset.text=c.text||'';
    const short=(c.text||'').replace(/\s+/g,' ').slice(0,80);
    li.innerHTML=`<span class="he-path">${escapeHtml(short)}</span><span class="he-act"><button class="btn ghost tiny" data-act="copy">复制</button> <button class="btn ghost tiny" data-act="del">删除</button></span>`;
    list.appendChild(li);
  });
}

async function renderReminders(){
  const list=$('#remList'); if(!list) return; list.innerHTML='';
  let items=[];
  try{ const r=await api('/api/reminders'); if(r&&r.ok) items=r.reminders||[]; }catch(e){}
  if(!items.length){ list.innerHTML='<li class="hint">暂无提醒事项</li>'; return; }
  items.sort((a,b)=>String(a.time).localeCompare(String(b.time)));
  items.forEach(r=>{
    const li=document.createElement('li'); li.className='sort-item'+(r.done?'':''); li.dataset.id=r.id;
    li.innerHTML=`<span class="he-name">${escapeHtml(r.title||'?')}</span><span class="he-tag">${fmtRemTime(r.time)}</span><span class="he-path">${escapeHtml(r.note||'')}</span>`+
      `<span class="he-act">${r.done?'✅ 已完成':`<button class="btn ghost tiny" data-act="done">完成</button>`} <button class="btn ghost tiny" data-act="del">删除</button></span>`;
    list.appendChild(li);
  });
}

async function addReminder(){
  const ti=$('#remTitleInput'), tm=$('#remTimeInput'); if(!ti||!tm) return;
  const title=ti.value.trim(), time=tm.value.trim();
  if(!title||!time){ showMessage('提示','请填写提醒内容与时间'); return; }
  const r=await api('/api/reminders',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({title,time})});
  if(!r.ok){ showMessage('添加失败', r.message||'未知错误'); return; }
  ti.value=''; tm.value=''; renderReminders();
}

// ---- 到期提醒轮询 ----
let _remTimer=null;
async function pollReminders(){
  try{
    const r=await api('/api/reminders/due'); if(!r||!r.ok) return;
    for(const it of (r.due||[])){
      showMessage('⏰ 提醒', `${escapeHtml(it.title||'')}${it.note?' — '+escapeHtml(it.note):''}`);
      await api('/api/reminders/'+it.id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({notified:true})});
    }
  }catch(e){}
}
function startReminderPoll(){ if(_remTimer) return; pollReminders(); _remTimer=setInterval(pollReminders,30000); }

function renderAppSortList(){
  const appList=$('#appSortList'); if(!appList) return; appList.innerHTML=''; 
  (DATA.apps||[]).filter(a=>!a.hub && !a.zone).forEach(app=>{
    const li=document.createElement('li'); li.className='sort-item'; li.draggable=true; li.dataset.id=app.id;
    const bg=app.cover?` style="background-image:url('${app.cover}')"`:''; const cat=catDef(categorize(app)); 
    li.innerHTML=`<span class="drag-handle">⋮⋮</span><span class="mini-cover"${bg}>${app.cover?'':escapeHtml((app.name||'?').slice(0,1))}</span><span class="sort-name">${escapeHtml(app.name)}</span><span class="hint" style="margin:0;">${cat?cat.icon+' '+cat.name:''}</span>`; appList.appendChild(li); 
  }); 
  enableDragSort(appList,async ids=>{ await api('/api/apps/reorder',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids})}); await refresh(); }); 
}
function repaintSettingsFocus(list){
  if(kbArea['settings']!=='items'||!list) return;
  const items=[...list.querySelectorAll('li.sort-item')].filter(el=>el.offsetParent);
  if(!items.length){ kbArea['settings']='filter'; delete kbFocusIdx['settings-items']; return; }
  let i=kbFocusIdx['settings-items']; if(i===undefined||i<0||i>=items.length) i=0;
  kbFocusIdx['settings-items']=i;
  items.forEach((el,idx)=>el.classList.toggle('kb-focus',idx===i));
}
function renderWallpaperSettings(){ const m=(DATA.settings&&DATA.settings.wallpaper_mode)||'single'; $$('.mode-btn').forEach(b=>b.classList.toggle('active',b.dataset.mode===m)); if($('#singlePanel')) $('#singlePanel').classList.toggle('hidden',m!=='single'); if($('#groupPanel')) $('#groupPanel').classList.toggle('hidden',m!=='group'); if(m==='single') renderSinglePanel(); else renderGroupPanel(); }
function makeWallItem(w,opts){ 
  opts=opts||{}; const mode=!!BATCH.mode.wall; const li=document.createElement('li'); li.className='sort-item'+(opts.clickable?' clickable':'')+(opts.selected?' active':'')+(mode?' batch-item':''); li.draggable=!mode; li.dataset.id=w.id; 
  const isV=/\.(mp4|webm)(\?|$)/i.test(w.url);
  const disp=w.cover||w.url;
  const needCover=isRemoteUrl(w.url) && !w.cover;
  let thumb;
  if(isV){ thumb=`<span class="mini-cover" style="background-color:var(--accent);color:#fff;font-size:10px;font-weight:bold;">视频</span>`; }
  else if(w.cover){ thumb=`<span class="mini-cover" style="background-image:url('${wallSrc(w.cover)}')"></span>`; }
  else if(!isRemoteUrl(disp)||_isMediaStr(disp)){ thumb=`<span class="mini-cover" style="background-image:url('${wallSrc(w.url)}')"></span>`; }
  else { thumb=`<span class="mini-cover" style="background:var(--surface-2);color:var(--text-3);font-size:16px;">🌐</span>`; }
  const dup=!!(w.url&&DUP_URLS.has(w.url));
  if(dup) thumb=thumb.replace('</span>', '<i class="dup-badge">重</i></span>');
  const coverBtn=needCover?`<button class="btn tiny ghost" data-cover-wall="${w.id}" title="上传封面">🖼</button>`:'';
  const dirWall=!isRemoteUrl(w.url)?`<button type="button" class="sc-dir-icon" data-dir-wall="${w.id}" title="打开所在文件夹">📖</button>`:'<span class="sc-dir-icon sc-dir-placeholder"></span>';
  const renameWall=`<button type="button" class="icon-rename" data-rename-wall="${w.id}" title="重命名">✏️</button>`;
  const groupTag=`<span class="wall-group-tag">${opts.groupLabel?escapeHtml(opts.groupLabel):''}</span>`;
  const scope=opts.scope||'single';
  const rate=wallRateOf(w,scope);
  const rateCtrl=isV?`<span class="wall-rate-row"><input type="range" class="wall-rate-range" min="0.1" max="3" step="0.1" value="${rate}" data-rate-wall="${w.id}" title="该壁纸倍速 0.1–3"><span class="wall-rate-num-wrap"><input type="number" class="wall-rate-num" min="0.1" max="3" step="0.1" value="${rate.toFixed(1)}" data-rate-num="${w.id}" title="输入倍速 0.1–3"><span class="wall-rate-x">×</span></span></span>`:'';
  li.innerHTML=`<span class="drag-handle">⋮⋮</span>${thumb}<span class="sort-name">${escapeHtml(w.name)}</span>${groupTag}${rateCtrl}${dirWall}${renameWall}${coverBtn}${mode?'':'<button class="btn tiny danger" data-del-wall="'+w.id+'">删除</button>'}`;
  const delWall=li.querySelector('[data-del-wall]');
  if(delWall) on(delWall, 'click', e=>{ e.stopPropagation(); confirmDialog('删除壁纸','确定删除这张壁纸吗？', async ()=>{ soundClick(); await api('/api/wallpapers/'+w.id,{method:'DELETE'}); await refresh(); }); });
  const rateRange=li.querySelector('[data-rate-wall]');
  const rateNum=li.querySelector('[data-rate-num]');
  if(rateRange){
    const rateKey=scope==='group'?'rate_group':'rate_single';
    const syncNum=r=>{ if(rateNum) rateNum.value=r.toFixed(1); };
    const commit=async r=>{
      if(!(r>=0.1&&r<=3)) r=1;
      rateRange.value=String(r); syncNum(r);
      await api('/api/wallpapers/'+w.id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({[rateKey]:r})});
      if(DATA&&DATA.wallpapers){ const it=DATA.wallpapers.find(x=>x.id===w.id); if(it) it[rateKey]=r; }
      const vd=$('#wallpaperVideo'); const cur=(DATA.settings&&DATA.settings.default_wallpaper)||'';
      if(vd && (cur===w.id || vd.dataset.currentUrl===w.url)) vd.playbackRate=r;
    };
    on(rateRange,'input', e=>{ e.stopPropagation(); syncNum(Number(rateRange.value)); });
    on(rateRange,'change', e=>{ e.stopPropagation(); commit(Number(rateRange.value)); });
    if(rateNum){
      on(rateNum,'input', e=>{ e.stopPropagation(); });
      on(rateNum,'change', e=>{ e.stopPropagation(); commit(Number(rateNum.value)); });
      on(rateNum,'keydown', e=>{ if(e.key==='Enter'){ e.stopPropagation(); rateNum.blur(); } });
    }
  }
  const coverBtnEl=li.querySelector('[data-cover-wall]');
  if(coverBtnEl) on(coverBtnEl, 'click', e=>{ e.stopPropagation(); pickWallCover(w.id); });
  const dirWallEl=li.querySelector('[data-dir-wall]');
  if(dirWallEl) on(dirWallEl, 'click', e=>{ e.stopPropagation(); openFolderByFile(w.url); });
  const renameWallEl=li.querySelector('[data-rename-wall]');
  if(renameWallEl) on(renameWallEl, 'click', e=>{ e.stopPropagation(); openRename({kind:'wallpaper', id:w.id, url:w.url, name:stripExt(w.name), title:'重命名壁纸'}); });
  li.appendChild(flagButtons('wall', w.id));
  if(mode) li.prepend(batchCheckbox('wall', w.id));
  if(opts.clickable){ on(li, 'click', async e=>{
    if(mode){ const cb=li.querySelector('.batch-check'); if(cb){ cb.checked=!cb.checked; cb.onchange(); } return; }
    if(e.target.closest('[data-del-wall]')||e.target.closest('[data-dir-wall]')||e.target.closest('[data-rename-wall]')||e.target.closest('.flag-btns')||e.target.closest('.wall-rate-row')||li.classList.contains('active')) return; soundClick(); await api('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({default_wallpaper:w.id})}); await refresh(); }); }
  return li;
}
function wallTabMatch(w){ const f=getFlag('wall',w.id); if(wallTab==='like') return !!f.liked; if(wallTab==='star') return !!f.starred; return true; }
async function batchDeleteWall(){
  const ids=batchIds('wall');
  for(const id of ids){ await api('/api/wallpapers/'+id,{method:'DELETE'}); }
  BATCH.sel.wall=new Set(); await refresh();
}
function renderSinglePanel(){ const list=$('#wallSortList'); if(!list) return; list.innerHTML=''; if(!BATCH.mode.wall) clearBatchBar('wall'); const kw=($('#wallSearchSingle')&&$('#wallSearchSingle').value||'').toLowerCase().trim(); const all=singlePool(); let pool=all.filter(w=>wallTabMatch(w)); if(kw) pool=pool.filter(w=>(w.name||'').toLowerCase().includes(kw)); const cur=(DATA.settings&&DATA.settings.default_wallpaper)||''; if(!all.length){ const li=document.createElement('li'); li.className='hint'; li.style.padding='8px 4px'; li.textContent='还没有单张壁纸，先上传或添加 URL 吧。'; list.appendChild(li); } else if(!pool.length){ const li=document.createElement('li'); li.className='hint'; li.style.padding='8px 4px'; li.textContent='没有匹配的壁纸。'; list.appendChild(li); } if(BATCH.mode.wall) buildBatchBar('wall', list, pool.map(w=>w.id), {barId:'wallBatchBar', unit:'壁纸', refresh:renderSinglePanel, onDelete:batchDeleteWall});
pool.forEach(w=>{ list.appendChild(makeWallItem(w,{clickable:true,selected:w.id===cur,groupLabel:wallGroupIds(w).map(groupNameOf).filter(Boolean).join('、'),scope:'single'})); }); enableDragSort(list,async ids=>{ await api('/api/wallpapers/reorder',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids})}); await refresh(); }); repaintSettingsFocus(list); }
function renderGroupPanel(){ const groups=DATA.wallpaper_groups||[]; let activeId=(DATA.settings&&DATA.settings.active_group_id)||''; if(!groups.find(g=>g.id===activeId)) activeId=groups[0]?groups[0].id:''; const chips=$('#groupChips'); if(chips) { chips.innerHTML=''; groups.forEach(g=>{ const count=groupPool(g.id).length; const btn=document.createElement('button'); btn.type='button'; btn.className='group-chip'+(g.id===activeId?' active':''); btn.innerHTML=`<span>${escapeHtml(g.name)}</span><span class="chip-count">${count}</span>`; on(btn, 'click', async()=>{ if(g.id===activeId) return; soundClick(); await api('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({active_group_id:g.id})}); await refresh(); }); chips.appendChild(btn); }); }
  const group=groups.find(g=>g.id===activeId); const list=$('#groupWallList'); if(list) { list.innerHTML=''; if(!BATCH.mode.wall) clearBatchBar('wall'); if(!group){ if($('#groupEditor')) $('#groupEditor').classList.add('hidden'); return; } if($('#groupEditor')) $('#groupEditor').classList.remove('hidden'); if($('#groupNameInput')) $('#groupNameInput').value=group.name||''; if($('#groupIntervalInput')) $('#groupIntervalInput').value=group.interval??30; const gkw=($('#wallSearchGroup')&&$('#wallSearchGroup').value||'').toLowerCase().trim(); const gtotal=groupPool(group.id).length; let gpool=groupPool(group.id).filter(w=>wallTabMatch(w)); if(gkw) gpool=gpool.filter(w=>(w.name||'').toLowerCase().includes(gkw)); if(!gpool.length){ const li=document.createElement('li'); li.className='hint'; li.style.padding='8px 4px'; li.textContent=(gtotal===0&&wallTab==='all'&&!gkw)?'本分组暂无壁纸；未分组的壁纸可在上方「单个」视图查看。':'没有匹配的壁纸。'; list.appendChild(li); } if(BATCH.mode.wall) buildBatchBar('wall', list, gpool.map(w=>w.id), {barId:'wallBatchBar', unit:'壁纸', refresh:renderGroupPanel, onDelete:batchDeleteWall}); gpool.forEach(w=>list.appendChild(makeWallItem(w,{clickable:true,scope:'group'}))); enableDragSort(list,async ids=>{ await api('/api/wallpapers/reorder',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids})}); await refresh(); }); repaintSettingsFocus(list); } }
function enableDragSort(listEl,onOrder){ if(!listEl) return; if(listEl._dragCleanup) listEl._dragCleanup(); let dragged=null; listEl.querySelectorAll('.sort-item').forEach(item=>{ on(item, 'dragstart', e=>{ dragged=item; item.classList.add('dragging'); e.dataTransfer.effectAllowed='move'; try{ e.dataTransfer.setData('text/plain',item.dataset.id); }catch(_){} }); on(item, 'dragend', ()=>{ item.classList.remove('dragging'); dragged=null; const ids=Array.from(listEl.children).filter(li=>li.dataset&&li.dataset.id).map(li=>li.dataset.id); onOrder(ids); }); }); const over=e=>{ e.preventDefault(); if(!dragged) return; const after=getDragAfterElement(listEl,e.clientY); if(after==null) listEl.appendChild(dragged); else listEl.insertBefore(dragged,after); }; on(listEl, 'dragover', over); listEl._dragCleanup=()=>listEl.removeEventListener('dragover',over); }
function getDragAfterElement(container,y){ const els=[...container.querySelectorAll('.sort-item:not(.dragging)')].filter(el=>el.dataset.id); return els.reduce((closest,child)=>{ const box=child.getBoundingClientRect(); const offset=y-box.top-box.height/2; if(offset<0&&offset>closest.offset) return {offset,element:child}; return closest; },{offset:Number.NEGATIVE_INFINITY,element:null}).element; }

// ==================== 导入与文件相关 ====================
function normalizeSiteUrl(raw){
  let s=(raw||'').trim().replace(/^["'“”]|["'“”]$/g,''); if(!s) return '';
  if(/^(https?:|\/static\/|\/uploads\/|data:|about:|file:)/i.test(s)) return s;
  if(/^[\w-]+(\.[\w-]+)+(:\d+)?([\/?#].*)?$/.test(s)) return 'https://'+s;
  if(/^localhost(:\d+)?([\/?#].*)?$/i.test(s)) return 'http://'+s;
  if(/^\d{1,3}(\.\d{1,3}){3}(:\d+)?([\/?#].*)?$/.test(s)) return 'http://'+s;
  return s;
}
function isRemoteUrl(u){ return /^https?:\/\//i.test(u||''); }
// 禁止第三方内嵌、需直接用系统浏览器打开的站点域名（含其子域）：iframe 直连会被其框架限制/frame-busting 拦成空白
const EXTERNAL_ONLY_HOSTS = ['bilibili.com'];
function isExternalOnlyUrl(u){
  if(!isRemoteUrl(u)) return false;
  try{ const h=(new URL(u).hostname||'').toLowerCase(); return EXTERNAL_ONLY_HOSTS.some(d=>h===d||h.endsWith('.'+d)); }catch(e){ return false; }
}
// 远程图片/视频走本地代理，规避防盗链与 Referer 限制；本地/上传资源原样返回
function wallSrc(u){ if(isRemoteUrl(u)) return '/api/media-proxy?url='+encodeURIComponent(u); return u; }
async function pickWallCover(wid){
  const inp=document.createElement('input');
  inp.type='file'; inp.accept='image/*';
  inp.onchange=async ()=>{
    const f=inp.files[0]; if(!f) return;
    const url=await uploadFile(f, 'avatar'); if(!url) return;
    const r=await api('/api/wallpapers/'+wid,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({cover:url})});
    if(r.ok){ await refresh(); showMessage('成功','封面已更新'); }
    else showMessage('更新失败',r.message||'未知错误');
  };
  inp.click();
}
function _isMediaStr(u){ return /\.(png|jpe?g|gif|webp|bmp|mp4|webm)(\?|#|$)/i.test(u||''); }
// 内嵌路由：被 X-Frame-Options 拒绝的站点走本地网页代理，其余直连
function embedUrl(u){
  if(!isRemoteUrl(u)) return u;
  try{ const host=(new URL(u).hostname||'').toLowerCase();
    if(host.includes('bing.com') || host.includes('google.com') || host.includes('tstrs.me') || host.includes('music.163.com')) return '/api/web-proxy?url='+encodeURIComponent(u);
  }catch(e){}
  return u;
}

async function uploadWallpaperFile(file, groupId, opts){
  opts=opts||{};
  const isV=/\.(mp4|webm)$/i.test(file.name) || (file.type||'').startsWith('video/');
  const isI=/\.(png|jpe?g|gif|webp|bmp)$/i.test(file.name) || (file.type||'').startsWith('image/');
  let u=null;
  if(isV){ u=await uploadFile(file, 'wallpaper'); }
  else if(isI){
    if(opts.skipCrop || typeof Cropper==='undefined' || /\.gif$/i.test(file.name)){ u=await uploadFile(file, 'wallpaper'); }
    else {
      u=await new Promise(resolve=>{ openCropModal(file,16/9,async x=>{ resolve(x); }); });
    }
  } else { return false; }
  if(!u) return false;
  const res=await api('/api/wallpapers',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url:u,name:file.name,group_id:groupId||''})});
  if(!res.ok){ showMessage('添加失败',res.message||'未知错误'); return false; }
  if(!groupId){ const pool=singlePool(); const last=pool[pool.length-1]; if(last){ await api('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({default_wallpaper:last.id})}); } }
  return true;
}
// 拖拽条目递归收集：拖入文件夹时 DataTransfer.files 为空，需经 webkitGetAsEntry 遍历子目录取文件
// 通用素材拖放区：外部文件拖入指定元素后回调文件列表，带高亮反馈；幂等，重复绑定不会叠加
function bindAssetDrop(el, onFiles){
  if(!el || el.dataset.dropBound) return;
  el.dataset.dropBound='1';
  ['dragover','dragenter'].forEach(ev=>on(el,ev,e=>{
    e.preventDefault();
    if(e.dataTransfer) e.dataTransfer.dropEffect='copy';
    el.classList.add('over');
  }));
  on(el,'dragleave',e=>{ if(!el.contains(e.relatedTarget)) el.classList.remove('over'); });
  on(el,'drop',e=>{
    e.preventDefault(); e.stopPropagation(); el.classList.remove('over');
    const fs=e.dataTransfer && e.dataTransfer.files;
    if(fs && fs.length) onFiles(fs);
  });
}

function collectDropFiles(dt){
  return new Promise(resolve=>{
    if(!dt){ resolve([]); return; }
    const entries=(dt.items?Array.from(dt.items):[]).map(it=>it.webkitGetAsEntry&&it.webkitGetAsEntry()).filter(Boolean);
    if(!entries.length){ resolve(dt.files?Array.from(dt.files):[]); return; }
    const out=[]; let pending=0;
    const done=()=>{ if(--pending<=0) resolve(out); };
    const walk=entry=>{
      pending++;
      if(entry.isFile){ entry.file(f=>{ out.push(f); done(); }, done); }
      else if(entry.isDirectory){
        const reader=entry.createReader();
        const readBatch=()=>reader.readEntries(batch=>{
          if(!batch.length){ done(); return; }
          batch.forEach(walk); readBatch();
        }, done);
        readBatch();
      } else done();
    };
    entries.forEach(walk);
  });
}

async function handleWallUploadFiles(fileList, groupId){
  const files=Array.from(fileList||[]).filter(f=>/\.(png|jpe?g|gif|webp|bmp|mp4|webm)$/i.test(f.name)||(f.type||'').startsWith('image/')||(f.type||'').startsWith('video/'));
  if(!files.length){ showMessage('提示','所选内容里没有可作为壁纸的图片或视频。若为 Wallpaper Engine 工程（scene.pkg/shaders），场景需用 Wallpaper Engine 本体渲染，这里仅导入其中的预览图。'); return; }
  // 预览图/封面优先：preview、cover、封面 命名排在前面
  files.sort((a,b)=>{ const pa=/preview|cover|封面|poster/i.test(a.name)?0:1; const pb=/preview|cover|封面|poster/i.test(b.name)?0:1; return pa-pb; });
  if(files.length>1 || files.some(f=>/\.(mp4|webm)$/i.test(f.name)||(f.type||'').startsWith('video/')))
    showMessage('导入中', `正在上传 ${files.length} 个文件；视频体积较大时会慢一些，请勿关闭窗口…`);
  let ok=0, fail=0;
  for(const f of files){ if(await uploadWallpaperFile(f, groupId, {skipCrop:true})) ok++; else fail++; }
  await refresh();
  showMessage('完成', `已导入 ${ok} 个壁纸素材。${fail?`另有 ${fail} 个失败。`:''}`);
}

// 应用内浏览面板导入壁纸：快捷直达壁纸/头像目录，可逐级进入内部子文件夹、多选；选中后回调入库。
function pickWallpaperFromPanel(groupId, source){
  const isWe = source==='we';
  fsOpen('wallpaper', {types:'media', multi:true, dir:isWe?'__we__':'', fromWe:isWe, title:isWe?'选择 WE 工坊素材':'选择壁纸素材', onDone: async urls=>{
    if(!urls || !urls.length) return;
    let ok=0;
    for(const u of urls){
      let name='壁纸';
      try{
        if(u.includes('/api/fs/preview?path=')){
          const p=decodeURIComponent(u.split('path=')[1]||'');
          name=(p.split(/[\\/]/).pop()||'壁纸');
        } else { name=decodeURIComponent(u.split('/').pop()||'')||'壁纸'; }
      }catch(_){ name='壁纸'; }
      const r=await api('/api/wallpapers',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url:u,name,group_id:groupId||'',source:isWe?'we':''})});
      if(r.ok) ok++;
    }
    await refresh();
    if(!groupId){ const pool=singlePool(); const last=pool[pool.length-1]; if(last){ await api('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({default_wallpaper:last.id})}); await refresh(); } }
    showMessage('完成', `已导入 ${ok} 个壁纸素材。`);
  }});
}

// ==================== API 密钥与日志 ====================
function getApiKey(){ return localStorage.getItem('sf_api_key') || ''; }
function checkApiRedDot() { const wrap = $('#apiTipWrap'), dot = $('#apiRedDot'); if(!wrap || !dot) return; if(!getApiKey()) { wrap.classList.add('show-tip'); dot.classList.add('show'); } else { wrap.classList.remove('show-tip'); dot.classList.remove('show'); } }
async function renderApiLogs(){
  const res = await api('/api/api-logs'); const tbody = $('#apiLogTable tbody'); if(!tbody) return; tbody.innerHTML = '';
  if(!res.ok || !res.logs || !res.logs.length){ tbody.innerHTML = '<tr><td colspan="4" style="text-align:center;color:var(--text-3);">暂无记录</td></tr>'; return; }
  res.logs.forEach(l => { const tr = document.createElement('tr'); tr.innerHTML = `<td>${escapeHtml(l.time)}</td><td>${escapeHtml(l.source)}</td><td>${l.text_len}</td><td>${l.success ? '✅' : '❌'}</td>`; tbody.appendChild(tr); });
}

function checkScrollTip() { const dock = $('#sideDock'), tip = $('#scrollTip'); if(!dock || !tip) return; if (dock.scrollHeight > dock.clientHeight) { if (dock.scrollTop + dock.clientHeight < dock.scrollHeight - 5) tip.classList.add('show'); else tip.classList.remove('show'); } else tip.classList.remove('show'); }

// ==================== 动态重构 DOM 以适应旧版 HTML ====================
function ensureDomForNewFeatures() {
    // 1. 强制注入网页多开标签栏
    if (!document.getElementById('wvTabs')) {
        const head = document.querySelector('.wv-head');
        if (head) {
            const tabs = document.createElement('div');
            tabs.id = 'wvTabs';
            tabs.style.cssText = 'display:flex; gap:6px; overflow-x:auto; flex:1; margin-right:10px; align-items:center;';
            head.insertBefore(tabs, head.firstChild);
        }
    }
    
    // 2. 强制注入右下角数字角标
    const w = document.getElementById('restoreWidget');
    if (w && !document.getElementById('restoreCount')) {
        const span = document.createElement('span');
        span.id = 'restoreCount';
        span.style.cssText = 'font-size:10px;position:absolute;top:-5px;right:-5px;background:var(--danger);color:#fff;border-radius:50%;padding:1px 5px;display:none;';
        w.appendChild(span);
        w.title = '点击恢复挂起的网页，图标上的数字表示后台数量';
    }

    // 4. 备忘录输入框升级为富文本 & 重排布局
    const content = document.getElementById('noteContent');
    if (content && content.tagName === 'TEXTAREA') {
        const div = document.createElement('div');
        div.id = 'noteContent';
        div.className = content.className;
        div.contentEditable = 'true';
        div.style.cssText = 'outline:none;overflow-y:auto;flex:1;padding:12px;background:var(--surface-1);border-radius:var(--r-sm);border:1px solid var(--border);min-height:200px;font-size:14px;line-height:1.6;color:var(--text-1);';
        div.innerText = content.value || '';
        content.parentNode.replaceChild(div, content);
        on(div, 'input', () => setDirty(true));
    }
}

function restructureNotesToolbar() {
    const tb = document.querySelector('.notes-toolbar');
    if (!tb || tb.dataset.rebuilt) return;
    tb.dataset.rebuilt = "true";
    
    const noteName = document.getElementById('noteName');
    const targetLang = document.getElementById('targetLang');
    const translateBtn = document.getElementById('translateBtn');
    const saveBtn = document.getElementById('saveBtn');
    const radixBtn = document.getElementById('radixBtn');
    const suspendBtn = document.getElementById('suspendBtn');
    const undoBtn = document.getElementById('undoBtn');
    const supBtn = document.getElementById('supBtn');
    const subBtn = document.getElementById('subBtn');
    const fracBtn = document.getElementById('fracBtn');
    const sqrtBtn = document.getElementById('sqrtBtn');
    const limitBtn = document.getElementById('limitBtn');
    const intBtn = document.getElementById('intBtn');
    const closeBtn = tb.querySelector('[data-close]');
    
    tb.innerHTML = '';
    tb.style.display = 'grid';
    tb.style.gridTemplateColumns = '1fr 1fr';
    tb.style.gap = '10px';
    tb.style.marginBottom = '12px';
    
    [noteName, targetLang].forEach(el => {
        if(el) {
            el.style.width = '100%'; el.style.height = '34px'; el.style.margin = '0';
            el.style.boxSizing = 'border-box'; el.style.padding = '0 10px';
            el.style.borderRadius = 'var(--r-sm)'; el.style.background = 'var(--surface-1)';
            el.style.border = '1px solid var(--border)'; el.style.color = 'var(--text-1)';
            el.style.fontSize = '14px'; el.style.outline = 'none';
        }
    });
    if (targetLang) { targetLang.style.appearance = 'none'; targetLang.style.webkitAppearance = 'none'; }
    
    [translateBtn, saveBtn, radixBtn, suspendBtn, undoBtn, closeBtn].forEach(el => {
        if(el) {
            el.style.width = '100%'; el.style.height = '34px'; el.style.margin = '0';
            el.style.boxSizing = 'border-box'; el.style.fontSize = '14px';
            el.className = 'btn tiny ' + (el.id === 'saveBtn' ? 'primary' : 'ghost');
        }
    });
    [supBtn, subBtn, fracBtn, sqrtBtn, limitBtn, intBtn].forEach(el => {
        if(el) {
            el.style.width = 'auto'; el.style.height = '30px'; el.style.margin = '0';
            el.style.boxSizing = 'border-box'; el.style.padding = '0 10px'; el.style.fontSize = '13px';
            el.className = 'btn tiny ghost';
        }
    });
    if (closeBtn) closeBtn.setAttribute('data-close', '');

    tb.appendChild(noteName);       // 名称
    tb.appendChild(targetLang);     // 自动
    tb.appendChild(translateBtn);   // 逐行翻译
    tb.appendChild(saveBtn);        // 保存
    tb.appendChild(radixBtn);       // 进制转化
    tb.appendChild(suspendBtn);     // 挂起
    const undoRow=document.createElement('div');
    undoRow.style.display='flex'; undoRow.style.gap='10px'; undoRow.style.gridColumn='1 / -1';
    if(undoBtn){ undoBtn.style.flex='1'; undoRow.appendChild(undoBtn); }
    if(closeBtn){ closeBtn.style.flex='1'; undoRow.appendChild(closeBtn); }
    tb.appendChild(undoRow);

    // 标注工具条
    const markDiv = document.createElement('div');
    markDiv.className = 'note-mark-tools';
    markDiv.style.gridColumn = '1 / -1';
    markDiv.style.display = 'flex'; markDiv.style.gap = '8px'; markDiv.style.flexWrap = 'wrap'; markDiv.style.alignItems = 'center';
    markDiv.innerHTML = `
        <span style="font-size:12px;color:var(--text-3);">重点标注：</span>
        <button type="button" class="btn tiny ghost" data-mark="yellow" style="background:rgba(253,224,71,.2);border-color:rgba(253,224,71,.5);color:#fde047;">黄框</button>
        <button type="button" class="btn tiny ghost" data-mark="red" style="color:#f87171;border-color:rgba(248,113,113,.3);">红字</button>
        <button type="button" class="btn tiny ghost" data-mark="blue" style="color:#60a5fa;border-color:rgba(96,165,250,.3);">蓝字</button>
        <button type="button" class="btn tiny ghost" data-mark="clear">清除格式</button>
        <button type="button" class="btn tiny ghost" id="anchorPenBtn" draggable="true" title="拖到正文插入批注锚点" style="color:var(--accent-soft);border-color:rgba(147,197,253,.35);">🖊 批注</button>
        <span style="display:inline-flex;align-items:center;gap:6px;white-space:nowrap;">
          <span style="color:var(--text-3);">|</span>
          <button type="button" class="btn tiny ghost" id="noteMathBtn" title="打开公式与符号面板" style="color:var(--accent-soft);border-color:rgba(59,130,246,.35);padding:5px 10px;">Ω ƒ 公式</button>
        </span>
        <span id="noteQuickWrap" style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap;"></span>
    `;
    tb.appendChild(markDiv);
    const quickWrap = markDiv.querySelector('#noteQuickWrap');
    [supBtn, subBtn, fracBtn, sqrtBtn, limitBtn, intBtn].forEach(el => { if(el && quickWrap) quickWrap.appendChild(el); });
    // 选中文字一键转公式 / 矩阵 / 分段
    if(quickWrap){
      const mkQuick=(id,label,title,fn)=>{
        const b=document.createElement('button');
        b.type='button'; b.id=id; b.className='btn tiny ghost'; b.textContent=label; b.title=title;
        b.style.padding='0 10px'; b.style.fontSize='13px'; b.style.height='30px';
        on(b,'mousedown',e=>e.preventDefault());
        on(b,'click',fn);
        quickWrap.appendChild(b);
      };
      mkQuick('wrapMathBtn','选中→公式','选中正文文字，一键转成行内公式',()=>wrapSelectionAsMath($('#noteContent'),false));
      mkQuick('matrixBtn','矩阵','插入 2×2 矩阵',()=>mathInsert('\\begin{pmatrix}a & b\\\\ c & d\\end{pmatrix}',true));
      mkQuick('casesBtn','分段','插入分段函数',()=>mathInsert('\\begin{cases}x^2, & x\\ge0\\\\ -x, & x<0\\end{cases}',true));
      mkQuick('beautifyBtn','✨ 美化','清洗特殊符号并规整空格/间距/列表/空行、剥离 Markdown 标记',()=>beautifyNoteEditor());
    }
    
    markDiv.querySelectorAll('[data-mark]').forEach(btn => {
        on(btn, 'click', (e) => {
            e.preventDefault();
            const type = btn.dataset.mark;
            const sel = window.getSelection();
            if (!sel.rangeCount || sel.isCollapsed) {
                showMessage('提示', '请先选择要标注的文字'); return;
            }
            if (!document.getElementById('noteContent').contains(sel.anchorNode)) return;
            if (type === 'yellow') document.execCommand('hiliteColor', false, 'rgba(253, 224, 71, 0.4)');
            else if (type === 'red') document.execCommand('foreColor', false, '#f87171');
            else if (type === 'blue') document.execCommand('foreColor', false, '#60a5fa');
            else if (type === 'clear') document.execCommand('removeFormat');
            setDirty(true); soundClick();
        });
    });

    // 🖊 拖拽锚点：拖到正文指定位置插入批注锚点
    const penBtn = markDiv.querySelector('#anchorPenBtn');
    if(penBtn){
      penBtn.addEventListener('dragstart', e => { e.dataTransfer.setData('text/anchor-pen','1'); e.dataTransfer.effectAllowed='copy'; });
      on(penBtn, 'click', () => { insertAnchorAt(); });
    }
    const noteMathBtn = markDiv.querySelector('#noteMathBtn');
    if(noteMathBtn) on(noteMathBtn, 'click', e => { e.stopPropagation(); openMathSymPanel(noteMathBtn, $('#noteContent')); });
    const anchorEditor = $('#noteContent');
    if(anchorEditor){
      anchorEditor.addEventListener('dragover', e => { e.preventDefault(); e.dataTransfer.dropEffect='copy'; });
      anchorEditor.addEventListener('drop', e => {
        e.preventDefault();
        if(e.dataTransfer.getData('text/anchor-pen')) insertAnchorAt(e.clientX, e.clientY);
      });
      anchorEditor.addEventListener('click', e => {
        const anchor = e.target.closest('.note-anchor');
        if(anchor) openAnchorModal(anchor.dataset.anchorId);
      });
    }

    // 批注弹窗：重点标注 + 保存/挂起
    const anchorBox = $('#anchorContent');
    document.querySelectorAll('#anchorModal [data-amark]').forEach(btn => {
      on(btn, 'click', () => {
        const type = btn.dataset.amark;
        const sel = window.getSelection();
        if(!sel.rangeCount || sel.isCollapsed){ showMessage('提示','请先选择要标注的文字'); return; }
        if(!anchorBox || !anchorBox.contains(sel.anchorNode)) return;
        if(type==='yellow') document.execCommand('hiliteColor', false, 'rgba(253,224,71,0.4)');
        else if(type==='red') document.execCommand('foreColor', false, '#f87171');
        else if(type==='blue') document.execCommand('foreColor', false, '#60a5fa');
        else if(type==='clear') document.execCommand('removeFormat');
      });
    });
    const aSave = $('#anchorSaveBtn'), aSusp = $('#anchorSuspendBtn'), aClose = $('#anchorCloseBtn');
    if(aSave) on(aSave, 'click', saveAnchorNote);
    if(aSusp) on(aSusp, 'click', ()=>closeAnchorModal(true));
    if(aClose) on(aClose, 'click', ()=>closeAnchorModal(false));
}

// ==================== 自动挂起逻辑 ====================
// 裁剪弹窗被遮罩点击 / ESC 关闭时，先销毁对应 Cropper 实例，避免图片缓冲残留
function cleanupCropInstance(modalId){
  try{
    if(modalId==='cropModal' && cropper){ cropper.destroy(); cropper=null; }
    else if(modalId==='iconCropModal' && iconCropper){ iconCropper.destroy(); iconCropper=null; }
    else if(modalId==='animCropModal' && animCropper){ animCropper.destroy(); animCropper=null; }
  }catch(_){}
}
// 弹窗标题栏拖动：按住标题整体移动；5px 阈值内不拦截点击；位移用 transform，允许部分拖出屏幕
let _modalDrag=null;
function bindModalHeadDrag(modal){
  const box=modal.querySelector('.modal-box'); if(!box||box.dataset.dragBound) return;
  const head=box.querySelector('h2') || box.querySelector('.notes-side-title') || box.querySelector('.menu-main-tabs'); if(!head) return;
  box.dataset.dragBound='1'; head.style.cursor='grab'; head.style.userSelect='none';
  head.addEventListener('mousedown',e=>{
    if(e.button!==0) return;
    const m=/translate\(\s*(-?[\d.]+)px,\s*(-?[\d.]+)px\)/.exec(box.style.transform||'');
    const dx=m?+m[1]:0, dy=m?+m[2]:0;
    const r=box.getBoundingClientRect();
    _modalDrag={box,head,sx:e.clientX,sy:e.clientY,dx,dy,started:false,
      baseLeft:r.left-dx, baseTop:r.top-dy, w:r.width, h:r.height};
    e.preventDefault();
  });
}
document.addEventListener('mousemove',e=>{
  const d=_modalDrag; if(!d) return;
  if(e.buttons===0){ _modalDrag=null; d.head.style.cursor='grab'; return; }
  if(!d.started){
    if(Math.abs(e.clientX-d.sx)<5&&Math.abs(e.clientY-d.sy)<5) return;
    d.started=true; d.head.style.cursor='grabbing';
  }
  const nx=d.dx+(e.clientX-d.sx), ny=d.dy+(e.clientY-d.sy);
  const grabX=16, grabTop=38, grabBottom=16;
  const minX=grabX-d.baseLeft, maxX=window.innerWidth-grabX-d.baseLeft-d.w;
  const minY=grabTop-d.baseTop, maxY=window.innerHeight-grabBottom-d.baseTop-d.h;
  const cx=Math.min(Math.max(nx,minX),maxX), cy=Math.min(Math.max(ny,minY),maxY);
  d.box.style.transform=`translate(${Math.round(cx)}px,${Math.round(cy)}px)`;
});
document.addEventListener('mouseup',()=>{ if(_modalDrag){ _modalDrag.head.style.cursor='grab'; _modalDrag=null; } });

function setupClickOutside() {
  // 鼠标点击按钮 / 链接后释放焦点（键盘 Tab 聚焦的 click 事件 detail 为 0，不受影响）：
  // 避免焦点残留在按钮上，之后按回车 / 空格重复激活已点过的按钮，或与全局快捷键叠加
  document.addEventListener('click', function(e){
    if(!e.detail) return;
    // 鼠标在软件中心里操作（点卡片 / 按钮 / 分类）即退出快捷键导航态：清掉卡片高亮与索引，
    // 避免"点完按钮再按回车/方向键"时又叠上快捷键动作、误启后台列表里的某张卡片
    const sw = e.target && e.target.closest && e.target.closest('#softwareModal');
    if(sw && e.isTrusted){
      kbArea['software']='tabs'; delete kbFocusIdx['software']; delete kbFocusIdx['sw-cat']; delete kbFocusIdx['sw-mine'];
      sw.querySelectorAll('.kb-focus').forEach(x=>x.classList.remove('kb-focus'));
    }
    const ctrl = e.target && e.target.closest && e.target.closest('button, a[href], summary, [role="button"]');
    if(!ctrl) return;
    setTimeout(()=>{ try{ if(document.activeElement === ctrl) ctrl.blur(); }catch(_){} }, 0);
  }, true);
  // notes / anchor 有各自的挂起与关闭入口，不走通用遮罩；点遮罩空白处改为挂起（保留状态进右栏）
  const special = new Set(['notesModal', 'anchorModal']);
  $$('.modal').forEach(el => {
    if(!el || special.has(el.id)) return;
    on(el, 'click', function(e){ if(e.target === this){ suspendPanel(this); } });
  });
  const notesModal = $('#notesModal');
  if(notesModal){ on(notesModal, 'click', function(e){ if(e.target === this) suspendPanel(notesModal); }); }
  const anchorModal = $('#anchorModal');
  if(anchorModal){ on(anchorModal, 'click', function(e){ if(e.target === this) closeAnchorModal(true); }); }
  // 点面板外的壁纸空白：挂起当前栈顶面板（保留状态进右栏）；点面板内、主界面控件、右栏条目不触发
  on(document, 'click', function(e){
    const top=topOpenPanel(); if(!top) return;
    const tgt=e.target;
    // 点击目标在本次点击处理中已被重渲染摘出 DOM（如软件中心点分类 tab 后立即重建标签行）：
    // 此时 closest 找不到所在弹窗，不能再按"点了空白"处理，否则会误把整个面板挂起关掉
    if(tgt && tgt.nodeType===1 && tgt.isConnected===false) return;
    // 来自任意弹窗（含刚被关闭的子弹窗，如添加软件 / 目录扫描的关闭、取消按钮）或网页面板内部：不算点空白
    if(tgt && tgt.closest && tgt.closest('.modal,#webviewPanel,#aiPanel,#radialWheel')) return;
    if(tgt.closest('.topbar,.side-dock,.side-dock-right,.suspend-dock,.top-actions,.search-bar-wrap,.site-card,.rec-item,.sort-item,.note-item,.dock-btn,.app-dock-btn,.suspend-item,.hub-btn,.sun-menu,.ctx-menu,.user-tip,.hub-pop,#restoreWidget,.math-sym-panel,#searchResults,#messageModal,#shortcutsBtn,.card')) return;
    suspendPanel(top);
  });
  on(document, 'click', function(e){
    if(!activeHubId) return;
    if(e.target.closest('#hubPop') || e.target.closest('.side-dock-right') || e.target.closest('.suspend-dock')) return;
    closeHubPop();
  });
  // 主界面点击空白（非控件、无浮层）时取消卡片选中高亮；点卡片/控件本身不清除
  on(document, 'click', function(e){
    if(anyModalOpen()) return;
    if($('#radialWheel') && $('#radialWheel').classList.contains('show')) return;
    if($('#webviewPanel') && $('#webviewPanel').classList.contains('show')) return;
    if($('#aiPanel') && $('#aiPanel').classList.contains('show')) return;
    if(e.target.closest('.card,.side-dock,.side-dock-right,.topbar,.top-actions,.search-bar-wrap,.sun-menu,.ctx-menu,.user-tip,.site-card,.rec-item,.sort-item,.note-item,.dock-btn,.app-dock-btn,.suspend-item,.restore-widget,.math-sym-panel,.webview-panel,.ai-panel,.modal.show,.hub-pop,.hub-btn')) return;
    clearSelection();
  });
  // 右键：把当前打开的七星面板挂起到右栏（已有专门右键菜单的控件、输入框除外）
  on(document,'contextmenu',function(e){
    if(e.target.closest('#radialWheel')){ if(RW_OPEN) e.preventDefault(); return; }
    if(e.target.closest('input,textarea,[contenteditable="true"]')){ return; }
    let el=e.target.closest('.modal.show,#webviewPanel,#aiPanel');
    if(!el){
      // 遮罩不拦截：右键落在面板空白处会穿透到 body。未点主界面控件时回退关闭栈顶面板。
      const onChrome=e.target.closest('.card,.side-dock,.side-dock-right,.suspend-dock,.topbar,.top-actions,.search-bar-wrap,.site-card,.rec-item,.sort-item,.note-item,.dock-btn,.app-dock-btn,.suspend-item,.hub-btn,.sun-menu,.ctx-menu');
      if(!onChrome && /^(BODY|HTML)$/.test(e.target.tagName)) el=topOpenPanel();
    }
    if(el){
      // 面板内自带交互的标签 / 条目保留排除，避免误关闭打断其自身右键、选中或删除操作
      const ex=e.target.closest('.wv-tab,.note-item,.office-doc,.office-shot,.office-app,.hub-pop-item,.ctx-menu,#sunMenu,#cardCtxMenu,.fs-item');
      if(ex){ return; }
      e.preventDefault(); e.stopPropagation(); closePanelForReal(el);
      return;
    }
    // 主界面：卡片 / dock / 菜单等有自身右键操作的控件不进入挂起分派
    if(e.target.closest('.card,#cardCtxMenu,.app-dock-btn,.suspend-item,.dock-btn,.site-card,.rec-item,.sort-item,.ctx-menu,#sunMenu,.hub-pop-item,.fs-item')) return;
  });
}

// ==================== 初始化 ====================
// 定期回收无效生成内存：卸载超时挂起的网页 iframe、清理未使用的临时封面/Cropper 引用；
// 只释放已脱离使用态的缓冲，不删除 wvList 数据、不重载当前打开的面板。
function reclaimIdleMemory(){
  try{
    const panel=$('#webviewPanel');
    const panelOpen = !!(panel && panel.classList.contains('show'));
    // 1) 挂起网页超时卸载：面板隐藏超过阈值后，把驻留解码的 iframe 置 about:blank；
    //    wvList 保留 url，重新打开/切标签时现有逻辑会重新赋 src 自动重载。
    if(!panelOpen && wvList.length && wvSuspendedAt && !wvUnloaded && Date.now()-wvSuspendedAt >= WV_UNLOAD_AFTER){
      const stage=wvStage();
      if(stage) stage.querySelectorAll('iframe.wv-frame').forEach(fr=>{
        if(fr.src && !/about:blank/i.test(fr.src)){ fr.src='about:blank'; }
      });
      wvUnloaded=true;
    }
    // 2) 裁剪弹窗/添加应用弹窗都未打开时，销毁残留 Cropper 实例，释放封面图片引用
    const cropOpen = !!($('#cropModal') && $('#cropModal').classList.contains('show'));
    const addOpen = !!($('#addAppModal') && $('#addAppModal').classList.contains('show'));
    if(!cropOpen && !addOpen && cropper){ try{ cropper.destroy(); }catch(_){} cropper=null; }
    // 3) 无浮层、无活跃网页时触发一次 JS GC（仅主进程暴露 window.gc 时存在，防御调用）
    if(!anyModalOpen() && !panelOpen && typeof window.gc==='function'){ try{ window.gc(); }catch(_){} }
  }catch(_){}
}

document.addEventListener('DOMContentLoaded', () => {
  try{
  ensureDomForNewFeatures();
  initAudio(); initMusicPlayer(); initWallSound(); initAnimToggle(); initSunFeature(); initShellFeature(); bindSoftwareCatTabs(); setupClickOutside(); startReminderPoll(); initHofClock(); initRadialWheel();
  // 各弹窗标题栏可整体拖动（备忘录侧栏标题、菜单标签行同样生效）
  $$('.modal').forEach(bindModalHeadDrag);

  // 设置面板素材区整页拖拽：外部文件直接落到对应素材类型；落点取整张卡片/整行，而非仅预览小圆
  const _zone=(sel,wrap)=>{ const el=$(sel); return el ? (el.closest(wrap)||el) : null; };
  bindAssetDrop(_zone('#iconSwitchPreview','.icon-switch-box'), files => {
    const f=[...files].find(x=>/\.(png|jpe?g|gif|webp|bmp)$/i.test(x.name)||(x.type||'').startsWith('image/'));
    if(!f){ showMessage('提示','请拖入图片文件'); return; }
    const rd=new FileReader(); rd.onload=()=>openIconCropSrc(rd.result); rd.readAsDataURL(f);
  });
  bindAssetDrop(_zone('#animSwitchPreview','.icon-switch-box'), async files => {
    const f=[...files].find(x=>/\.(mp4|webm|gif)$/i.test(x.name)||(x.type||'').startsWith('video/'));
    if(!f){ showMessage('提示','请拖入 mp4 / webm / gif 动画'); return; }
    const fd=new FormData(); fd.append('file',f);
    const r=await api('/api/anim-icon/upload',{method:'POST',body:fd});
    if(r&&r.ok&&r.item){ openAnimCrop(r.item); } else showMessage('失败',(r&&r.message)||'上传动画失败');
  });
  bindAssetDrop(_zone('#profileAvatarPreview','.avatar-row'), async files => {
    const f=[...files].find(x=>/\.(png|jpe?g|gif|webp|bmp)$/i.test(x.name)||(x.type||'').startsWith('image/'));
    if(!f){ showMessage('提示','请拖入图片文件'); return; }
    const url=await uploadFile(f,'avatar');
    if(!url) return;
    await api('/api/profile',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({avatar:url})});
    await refresh(); showMessage('成功','头像已更新');
  });
  bindAssetDrop($('#tab-wallpaper'), files => handleWallUploadFiles(files,''));
  healthTimer=setInterval(syncOpenAppsHealth, 8000);
  setInterval(reclaimIdleMemory, 60*1000);

  // 卡片行：滚轮转横向 + 按住拖拽横滑（rAF 缓冲同步映射，跟手）；悬停由 mouseenter→applySelection 选中并居中。
  (function initRowScroll(){
    const row=$('#appRow'); if(!row) return;
    let drag=null, suppressClick=false;
    let rafId=0, pendingDx=0, pendingWheel=0, scrollTimer=null;
    const flush=()=>{
      rafId=0;
      if(drag){ row.scrollLeft=drag.sl-pendingDx; }
      else if(pendingWheel){ row.scrollLeft+=pendingWheel; }
      pendingDx=0; pendingWheel=0;
    };
    const markScrolling=()=>{
      row.classList.add('row-scrolling');
      if(scrollTimer) clearTimeout(scrollTimer);
      scrollTimer=setTimeout(()=>row.classList.remove('row-scrolling'),120);
    };
    row.addEventListener('wheel',e=>{
      if(Math.abs(e.deltaY)>Math.abs(e.deltaX)){
        pendingWheel+=e.deltaY; markScrolling(); e.preventDefault();
        if(!rafId) rafId=requestAnimationFrame(flush);
      }
    },{passive:false});
    row.addEventListener('pointerdown',e=>{ drag={x:e.clientX, sl:row.scrollLeft, moved:false}; });
    row.addEventListener('pointermove',e=>{
      if(!drag) return;
      const dx=e.clientX-drag.x;
      if(drag.moved||Math.abs(dx)>4){ drag.moved=true; pendingDx=dx; markScrolling(); if(!rafId) rafId=requestAnimationFrame(flush); }
    });
    const endDrag=()=>{ if(drag&&drag.moved) suppressClick=true; drag=null; };
    row.addEventListener('pointerup',endDrag);
    row.addEventListener('pointercancel',endDrag);
    row.addEventListener('pointerleave',endDrag);
    row.addEventListener('click',e=>{
      if(suppressClick){ e.stopPropagation(); e.preventDefault(); suppressClick=false; }
    },true);
    // 指针离开卡片行 / 壳失焦即取消选中高亮，避免 selected 残留表现为卡片莫名抬高
    const clearRowSelection=()=>{ clearSelection(); };
    row.addEventListener('mouseleave',clearRowSelection);
    row.addEventListener('pointerleave',clearRowSelection);
    window.addEventListener('blur',clearRowSelection);
  })();

  // 未捕获异常 / 未处理 Promise 拒绝落盘，定位渲染中断点
  try{
    const _pd=(m)=>{ try{ if(window.shellAPI&&window.shellAPI.diag) window.shellAPI.diag(m); }catch(e){} };
    window.addEventListener('error',ev=>_pd('JSERROR '+(ev.message||'')+' @ '+(ev.filename||'')+':'+(ev.lineno||'')));
    window.addEventListener('unhandledrejection',ev=>{ const r=ev.reason; _pd('JSPROMISE '+(r&&(r.stack||r.message)||String(r))); });
  }catch(e){}

  const searchInput = $('#searchInput'), searchEngine = $('#searchEngine');
  if(searchInput && searchEngine) {
    on(searchInput, 'input', () => {
      clearTimeout(searchTimeout); const q = searchInput.value.trim();
      if(!q){ if($('#searchResults')) $('#searchResults').classList.remove('show'); return; }
      searchTimeout = setTimeout(() => {
        const engine = searchEngine.value;
        if(engine === 'local') performSearch(q);
        else {
          const urlMap = {baidu:'https://www.baidu.com/s?wd=',bing:'https://cn.bing.com/search?q=',google:'https://www.google.com/search?q='};
          if($('#searchResults')) {
            $('#searchResults').innerHTML = `<div class="search-item" onclick="openWebview('${urlMap[engine]}${encodeURIComponent(q)}','搜索: ${escapeHtml(q)}')"><span class="type-tag">搜索</span><span>${escapeHtml(q)}</span></div>`;
            $('#searchResults').classList.add('show');
          }
        }
      }, 180);
    });
    on(searchInput, 'keydown', e => {
      if(e.key === 'Enter'){
        const q = searchInput.value.trim(); if(!q) return; const engine = searchEngine.value;
        if(engine === 'local'){ const first = document.querySelector('#searchResults .search-item'); if(first) first.click(); }
        else { const urlMap = {baidu:'https://www.baidu.com/s?wd=',bing:'https://cn.bing.com/search?q=',google:'https://www.google.com/search?q='}; openWebview(urlMap[engine]+encodeURIComponent(q), '搜索: '+q); if($('#searchResults')) $('#searchResults').classList.remove('show'); }
      }
    });
    on(document, 'click', e => { if(!e.target.closest('.search-bar-wrap') && $('#searchResults')) $('#searchResults').classList.remove('show'); });
  }

  on($('#freeSitesBtn'), 'click', async () => { await loadSoftware(); bindSoftwareCatTabs(); renderSoftware(); renderHiddenPanel(); kbArea['software']='tabs'; delete kbFocusIdx['software']; openModal('#softwareModal'); });
  on($('#swHiddenBtn'), 'click', () => { const p = $('#swHiddenPanel'); if (!p) return; p.style.display = p.style.display === 'none' ? 'block' : 'none'; soundClick(); });
  on($('#swBatchBtn'), 'click', () => { batchToggle('software'); renderSoftware(); });
  on($('#swCleanBtn'), 'click', () => { cleanupSoftware(); });
  on($('#swAddBtn'), 'click', () => openSwEditor(null));
  on($('#swScanBtn'), 'click', () => { const root = (DATA && DATA.pkg_root) || ''; $('#swScanDir').value = root; $('#swScanList').innerHTML = ''; swBrowse(root); openModal('#swScanModal'); });
  const mainSwSearch=$('#swMainSearch'); if(mainSwSearch) on(mainSwSearch,'input',renderSoftware);
  on($('#swEditConfirm'), 'click', saveSwEditor);
  on($('#swEditPath'), 'input', swAutoType);
  on($('#swEditPath'), 'change', swAutoType);
  on($('#swScanDir'), 'keydown', e => { if (e.key === 'Enter') { e.preventDefault(); swScanGo(); } });
  on($('#swScanAll'), 'change', () => { const all = $('#swScanAll').checked; $$('#swScanList .sw-scan-check input').forEach(cb => cb.checked = all); });
  on($('#swScanGo'), 'click', swScanGo);
  on($('#swScanLnkBtn'), 'click', swScanLnk);
  on($('#swScanConfirm'), 'click', swScanConfirm);
  // 顶栏 📝 备忘录按钮已移除：备忘录入口统一走 Tab 快捷轮盘（WHEEL_ITEMS 的 openNotesPanel）
  on($('#menuBtn'), 'click', () => { openModal('#menuModal'); switchMenuTab('rec'); });
  function openSettingsPanel(){
    if(document.activeElement) document.activeElement.blur();
    kbArea['settings']='tabs';
    delete kbFocusIdx['settings']; delete kbFocusIdx['settings-filter']; delete kbFocusIdx['settings-items']; delete kbFocusIdx['settings-grp']; delete kbFocusIdx['settings-groups'];
    openModal('#settingsModal'); renderSettings(); paintSettingsInit();
  }
  on($('#settingsBtn'), 'click', openSettingsPanel);
  // 左上角「网页版」图标已移除：网页版入口改由 Tab 快捷轮盘 / 顶栏侧提供，openWebApp 保留复用

  on($('#userBtn'), 'click', () => {
    const p = DATA.profile || {};
    if($('#profileNick')) $('#profileNick').value = p.nickname || ''; if($('#profileBirthday')) $('#profileBirthday').value = p.birthday || ''; if($('#profileAge')) $('#profileAge').value = p.age || ''; if($('#profileSign')) $('#profileSign').value = p.signature || '';
    const av = $('#profileAvatarPreview');
    if(av) { if(p.avatar){ av.style.backgroundImage = `url("${p.avatar}")`; av.textContent = ''; } else { av.style.backgroundImage = ''; av.textContent = (p.nickname||'玩家').slice(0,1); } }
    openModal('#profileModal');
  });
  on($('#profileSave'), 'click', async () => {
    const body = { nickname: $('#profileNick') ? $('#profileNick').value.trim() || '玩家' : '玩家', birthday: $('#profileBirthday') ? $('#profileBirthday').value : '', signature: $('#profileSign') ? $('#profileSign').value : '' };
    const av = $('#profileAvatarPreview');
    if(av && av.style.backgroundImage){ const m = av.style.backgroundImage.match(/url\("?([^"]+)"?\)/); if(m) body.avatar = m[1]; }
    await api('/api/profile',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    closeModal($('#profileModal')); await refresh();
  });
  on($('#profileBirthday'), 'change', () => { if($('#profileAge')) $('#profileAge').value = calcAge($('#profileBirthday').value); });
  
  on($('#changeAvatarBtn'), 'click', () => {
    fsOpen('avatar', {types:'image', title:'选择头像图片', onDone: async urls => {
      if(!urls.length) return;
      await api('/api/profile',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({avatar:urls[0]})});
      await refresh(); showMessage('成功','头像已更新（旧头像已存入历史头像文件夹）');
    }});
  });
  // 历史头像：程序内弹窗展示，点击即换回，即时响应（不再弹外部资源管理器）
  function renderAvatarHistory(){
    const list=$('#avatarHistoryList'); if(!list) return;
    const hist=assetHistory('avatar');
    const cur=(DATA.profile&&DATA.profile.avatar)||'';
    list.innerHTML='';
    if(!hist.length){ list.innerHTML='<li class="hint">还没有历史头像。更换头像后，旧头像会自动保存在这里。</li>'; return; }
    hist.forEach(url=>{
      const li=document.createElement('li');
      const btn=document.createElement('button');
      btn.className='btn hist-btn'+(url===cur?' active':'');
      const thumb=document.createElement('span');
      thumb.className='hist-thumb'; thumb.style.backgroundImage=`url("${url}")`;
      const name=document.createElement('span'); name.textContent=assetBaseName(url);
      btn.appendChild(thumb); btn.appendChild(name);
      const renameBtn=document.createElement('button'); renameBtn.type='button'; renameBtn.className='hist-rename'; renameBtn.title='重命名'; renameBtn.textContent='✏️';
      renameBtn.onclick=e=>{ e.stopPropagation(); openRename({kind:'avatar', url, name:stripExt(assetBaseName(url)), title:'重命名头像', onDone:()=>renderAvatarHistory()}); };
      btn.appendChild(renameBtn);
      if(DUP_URLS.has(url)){ const b=document.createElement('i'); b.className='dup-badge'; b.title='与其他头像内容重复'; b.textContent='重'; thumb.appendChild(b); }
      btn.onclick=async ()=>{
        await api('/api/profile',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({avatar:url})});
        await refresh(); renderAvatarHistory();
        const av=$('#profileAvatarPreview');
        if(av){ av.style.backgroundImage=`url("${url}")`; av.textContent=''; }
      };
      li.appendChild(btn); list.appendChild(li);
    });
  }
  on($('#openAvatarHistoryBtn'), 'click', () => { renderAvatarHistory(); openModal('#avatarHistoryModal'); });
  on($('#avatarDirBtn'), 'click', () => fsBrowse('avatar',{types:'image',title:'头像'}));
  on($('#avatarHistoryDirBtn'), 'click', () => fsBrowse('avatar_history',{types:'image',title:'历史头像'}));
  on($('#avatarDupBtn'), 'click', () => openDedupModal('avatar'));

  // ---- 封面 / 头像：放大预览 + 下载 + 历史空间 ----
  const _pAv = $('#profileAvatarPreview');
  if(_pAv) on(_pAv, 'click', () => {
    const p = (DATA && DATA.profile) || {};
    const url = p.avatar || assetHistory('avatar')[0] || '';
    if(url) openImagePreview(url);
  });
  const _dCv = $('#detailCover');
  if(_dCv) on(_dCv, 'click', () => {
    const app = (DATA.apps || []).find(a => a.id === activeAppId);
    if(app && app.cover) openImagePreview(app.cover);
  });
  on($('#imgPreviewDownload'), 'click', () => { if(_previewUrl) downloadAsset(_previewUrl, _previewName); });
  on($('#imgPreviewImg'), 'dblclick', () => { if(_previewUrl) downloadAsset(_previewUrl, _previewName); });
  // ---- 整理图片（重复清理）----
  on($('#organizeUploadsBtn'), 'click', () => openDedupModal());
  on($('#dedupRescan'), 'click', () => openDedupModal(dedupKind));
  on($('#dedupRun'), 'click', async () => {
    const body=dedupKind?JSON.stringify({kind:dedupKind}):'{}';
    const r = await api('/api/uploads/dedup', {method:'POST', headers:{'Content-Type':'application/json'}, body:body});
    if(!r.ok){ showMessage('清理失败', r.message || '未知错误'); return; }
    if(!r.moved){ showMessage('无需清理', r.message || '没有可清理的重复文件。'); return; }
    showMessage('清理完成', `已移走 ${r.moved} 个重复文件，释放约 ${(r.saved/1048576).toFixed(2)} MB${r.fixed ? ('，并修正了 ' + r.fixed + ' 处引用') : ''}。\n文件存放在 backup\\duplicates 内，可随时恢复。`);
    await refresh(); openDedupModal(dedupKind);
  });

  on($('#detailLaunchBtn'), 'click', async () => { if(!activeAppId) return; await _releaseTopForExternal(); const r = await api('/api/apps/'+activeAppId+'/launch',{method:'POST'}); if(!r.ok) showMessage('启动失败',r.message||'未知错误'); });
  on($('#detailFolderBtn'), 'click', () => { const app=(DATA.apps||[]).find(a=>a.id===activeAppId); if(app) openFolderByPath(app.path); });  on($('#detailCategorySave'), 'click', async () => {
    if(!activeAppId) return; const category = $('#detailCategory') ? $('#detailCategory').value : '';
    const r = await api('/api/apps/'+activeAppId,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({category})});
    if(r.ok){ await refresh(); await openAppDetail(activeAppId); showMessage('成功','分类已更新'); } else showMessage('失败', r.message || '保存失败');
  });
  // 历史封面：打开该应用专属封面目录（独立接口），从用过的封面里挑
  on($('#historyCoverBtn'), 'click', () => {
    if(!activeAppId) return;
    fsOpen('cover_app', {appId:activeAppId, types:'image', title:'历史封面', pickOnly:true,
    onDone: async (urls, items) => {
      const u = (items && items[0] && items[0].url) ? items[0].url : (urls && urls[0]);
      if(!u) return;
      // 历史封面选中后先进入裁剪，裁剪完成再回写为当前封面
      try {
        const resp = await fetch(u);
        if(!resp.ok) throw new Error('fetch cover');
        const blob = await resp.blob();
        const file = new File([blob], 'cover.png', {type: blob.type || 'image/png'});
        openCropModal(file, 1, async cropped => {
          if(!cropped) return;
          await api('/api/apps/' + activeAppId, {method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify({cover:cropped})});
          await refresh(); await openAppDetail(activeAppId); showMessage('成功','封面已更新');
        });
      } catch(e){ showMessage('失败','无法读取历史封面'); }
    }});
  });
  // 从文件夹选择：应用内文件浏览器，默认定位到 cover 目录
  on($('#pickCoverFromUploads'), 'click', () => {
    if(!activeAppId) return;
    fsOpen('cover', {types:'image', title:'选择封面图片', askName:true,
    nameDefault: (DATA.apps.find(a=>a.id===activeAppId)||{}).name || '',
    onDone: async urls => {
      if(!urls.length) return;
      await api('/api/apps/' + activeAppId, {method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify({cover:urls[0]})});
      await refresh(); await openAppDetail(activeAppId); showMessage('成功','封面已更新');
    }});
  });
  on($('#detailDeleteBtn'), 'click', () => { if(!activeAppId) return; confirmDialog('删除应用','确定删除该应用吗？', async ()=>{ await api('/api/apps/'+activeAppId,{method:'DELETE'}); closeModal($('#appDetailModal')); await refresh(); }); });
  const resolveBtn=$('#detailResolveBtn'); if(resolveBtn) on(resolveBtn,'click',()=>{ if(activeAppId) resolveAppCandidates(activeAppId); });
  on($('#detailRenameBtn'), 'click', () => { const app = DATA.apps.find(a=>a.id===activeAppId); if(!app) return; openRename({kind:'app', id:app.id, name:app.name, title:'修改应用名称'}); });
  on($('#renameConfirmBtn'), 'click', async () => {
    const name = $('#renameInput') ? $('#renameInput').value.trim() : ''; if(!name) return;
    if(!renameCtx){ closeModal($('#renameModal')); return; }
    if(renameCtx.kind==='app'){
      await api('/api/apps/'+renameCtx.id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({name})});
      closeModal($('#renameModal')); await refresh(); if(activeAppId) await openAppDetail(activeAppId);
    } else {
      const r=await api('/api/assets/rename',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:renameCtx.id||'',url:renameCtx.url||'',path:renameCtx.path||'',name,kind:renameCtx.kind})});
      if(!r.ok){ showMessage('重命名失败',r.message||'未知错误'); return; }
      closeModal($('#renameModal')); await refresh(); if(renameCtx.onDone) renameCtx.onDone();
    }
  });

  on($('#addAppCover'), 'change', e => { const f = e.target.files[0]; if(!f) return; openCropModal(f,1, async url => { tempCoverUrl = url; const hint=$('#addAppCoverHint'); if(hint) hint.textContent='已选封面（裁剪完成）'; showMessage('已选封面','裁剪完成，保存应用后生效。'); }); e.target.value = ''; });
  on($('#addAppConfirm'), 'click', async () => {
    const name = $('#addAppName') ? $('#addAppName').value.trim() : ''; const path = $('#addAppPath') ? $('#addAppPath').value.trim() : '';
    if(!path){ showMessage('提示','请填写可执行文件路径。'); return; }
    const hub = pendingHub || '';
    const r = await api('/api/apps',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,path,cover:tempCoverUrl,hub})});
    if(!r.ok){ showMessage('添加失败',r.message||'未知错误'); return; } closeModal($('#addAppModal')); tempCoverUrl=''; pendingHub=null; await refresh();
  });

  const appDrop=$('#appDropZone');
  if(appDrop){
    ['dragover','dragenter'].forEach(ev=>on(appDrop,ev,e=>{ e.preventDefault(); appDrop.classList.add('dragover'); }));
    ['dragleave','drop'].forEach(ev=>on(appDrop,ev,e=>{ e.preventDefault(); appDrop.classList.remove('dragover'); }));
    on(appDrop,'drop',async e=>{
      const f=e.dataTransfer&&e.dataTransfer.files&&e.dataTransfer.files[0]; if(!f) return;
      if(!/\.(exe|bat|cmd|lnk)$/i.test(f.name)){ showMessage('提示','仅支持 exe / bat / cmd / lnk 程序文件'); return; }
      const r=await api('/api/apps/resolve-by-name',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:f.name})});
      if(r.ok){
        if($('#addAppPath')) $('#addAppPath').value=r.path;
        if($('#addAppName')&&!$('#addAppName').value) $('#addAppName').value=r.name;
        showMessage('已定位','已找到程序路径，确认后添加');
      } else if(r.ambiguous){
        showMessage('存在多个同名程序','请在路径栏手动浏览选择；候选：'+(r.candidates||[]).map(c=>c.path).join('；'));
      } else {
        showMessage('未找到', r.message||'请手动浏览选择路径');
      }
    });
  }

  on($('#cropConfirmBtn'), 'click', async ()=>{
    const finish=async url=>{ closeModal($('#cropModal')); const cb=currentUploadCallback; currentUploadCallback=null; if(cropper){ cropper.destroy(); cropper=null; } if(cb) cb(url); };
    if(typeof Cropper==='undefined'||!cropper){ finish(null); return; }
    cropper.getCroppedCanvas({width:400,height:400,imageSmoothingEnabled:true,imageSmoothingQuality:'high'}).toBlob(async blob=>{
      if(!blob){ finish(null); return; }
      const file=new File([blob],'cropped.png',{type:'image/png'});
      const url=await uploadFile(file, 'avatar'); finish(url);
    },'image/jpeg',.9);
  });
  on($('#cropCancelBtn'), 'click', ()=>{ closeModal($('#cropModal')); if(cropper){ cropper.destroy(); cropper=null; } const cb=currentUploadCallback; currentUploadCallback=null; if(cb) cb(null); });

  $$('#settingsModal .tab[data-tab]').forEach(tab => {
    on(tab, 'click', () => {
      if (tab.dataset.fcat) return; // 整合包分类跳过
      const parent = tab.parentElement; parent.querySelectorAll('.tab').forEach(t=>t.classList.remove('active')); tab.classList.add('active');
      const id = tab.dataset.tab;
      if(tab.dataset.tab){ $$('.tab-panel').forEach(p=>p.classList.add('hidden')); if($('#tab-'+tab.dataset.tab)) $('#tab-'+tab.dataset.tab).classList.remove('hidden'); const sm=$('#settingsModal'); if(sm) sm.classList.toggle('wall-active', tab.dataset.tab==='wallpaper'); if(tab.dataset.tab==='api-log') renderApiLogs(); kbArea['settings']='tabs'; delete kbFocusIdx['settings']; delete kbFocusIdx['settings-filter']; delete kbFocusIdx['settings-items']; delete kbFocusIdx['settings-grp']; delete kbFocusIdx['settings-groups']; document.querySelectorAll('.kb-focus').forEach(el=>el.classList.remove('kb-focus')); paintSettingsInit(); }
    });
  });
  $$('.mode-btn[data-mode]').forEach(b => { on(b, 'click', async () => { kbArea['settings']='tabs'; delete kbFocusIdx['settings']; delete kbFocusIdx['settings-filter']; delete kbFocusIdx['settings-items']; delete kbFocusIdx['settings-grp']; delete kbFocusIdx['settings-groups']; document.querySelectorAll('.kb-focus').forEach(el=>el.classList.remove('kb-focus')); await api('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({wallpaper_mode:b.dataset.mode})}); await refresh(); paintSettingsInit(); }); });
  const ws1=$('#wallSearchSingle'); if(ws1) on(ws1,'input',renderSinglePanel);
  const ws2=$('#wallSearchGroup'); if(ws2) on(ws2,'input',renderGroupPanel);
  $$('.wall-filter-tabs .wall-tab').forEach(b=>{ on(b,'click',()=>{ wallTab=b.dataset.wtab; $$('.wall-filter-tabs .wall-tab').forEach(t=>t.classList.toggle('active',t.dataset.wtab===wallTab)); const m=(DATA.settings&&DATA.settings.wallpaper_mode)||'single'; if(m==='single') renderSinglePanel(); else renderGroupPanel(); }); });
  on($('#sortByNameBtn'), 'click', async () => {
    const ids = [...DATA.apps].filter(a=>!a.hub && !a.zone).sort((a,b)=>a.name.localeCompare(b.name,'zh')).map(a=>a.id);
    await api('/api/apps/reorder',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids})}); await refresh();
  });
  on($('#organizeUploadsBtn'), 'click', async () => {
    if(!confirm('将自动删除 uploads 中内容完全相同的重复文件，并把图片重命名为对应应用/头像的名称。是否继续？')) return;
    const r = await api('/api/uploads/organize',{method:'POST'});
    if(r.ok){ await refresh(); showMessage('整理完成', `已删除重复文件 ${r.deleted} 个，重命名 ${r.renamed} 个。`); }
    else showMessage('整理失败', r.message || '未知错误');
  });

  async function addWallpaperUrl(inputId, groupId){
    const inp=$(inputId); if(!inp) return;
    const raw=inp.value.trim(); if(!raw){ showMessage('提示','请先粘贴图片或视频直链。'); return; }
    const url=normalizeSiteUrl(raw);
    if(!url){ showMessage('提示','网址格式无法识别，请检查后重试。'); return; }
    const looksMedia=/\.(png|jpe?g|gif|webp|bmp|mp4|webm)(\?|#|$)/i.test(url);
    let name='壁纸'; try{ name=decodeURIComponent(url.split('/').pop()||'').split('?')[0]||'壁纸'; }catch(_){ name=(url.split('/').pop()||'壁纸').split('?')[0]||'壁纸'; }
    const res=await api('/api/wallpapers',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url,name,group_id:groupId||''})});
    if(!res.ok){ showMessage('添加失败',res.message||'未知错误'); return; }
    inp.value='';
    await refresh();
    if(!groupId){ const pool=singlePool(); const last=pool[pool.length-1]; if(last){ await api('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({default_wallpaper:last.id})}); await refresh(); } }
    let tip;
    if(res.has_cover === false) tip='链接已保存，但未抓到封面；可在该条目上点 🖼 手动补封面。';
    else if(looksMedia) tip='壁纸已添加。';
    else tip='已添加该地址并抓取到封面。';
    showMessage('成功', tip);
  }
  on($('#addWallUrlBtn'), 'click', () => addWallpaperUrl('#wallUrl',''));
  // 应用内文件浏览器控件
  on($('#nameAskOk'), 'click', () => { const v = $('#nameAskInput') ? $('#nameAskInput').value.trim() : ''; nameAskDone(v); });
  on($('#nameAskAuto'), 'click', () => nameAskDone(fsState.nameDefault || ''));
  on($('#nameAskCancel'), 'click', () => nameAskDone(null));
  on($('#nameAskInput'), 'keydown', e => { if(e.key === 'Enter'){ e.preventDefault(); nameAskDone(e.target.value.trim()); } });
  const nameAskModal = $('#nameAskModal');
  if(nameAskModal){ on(nameAskModal, 'click', function(e){ if(e.target === this) nameAskDone(null); }); }
  on($('#fsUpBtn'), 'click', () => { if(fsState.parent) fsLoad(fsState.parent); });
  on($('#fsGoBtn'), 'click', () => { const el=$('#fsPathInput'); const p = el ? el.value.trim().replace(/^["'“”]+|["'“”]+$/g,'') : ''; if(p) openFolderByPath(p); });
  on($('#fsPathInput'), 'keydown', e => { if(e.key === 'Enter'){ const p = e.target.value.trim(); if(p) fsLoad(p); } });
  on($('#fsFilterInput'), 'input', () => fsRenderFiles());
  on($('#fsImportBtn'), 'click', () => fsImportNow());
  on($('#fsDedupBtn'), 'click', () => openDedupModal('cover'));
  on($('#fsOpenDirBtn'), 'click', () => openFolderByPath(fsState.dir));
  on($('#fsDirImportBtn'), 'click', () => {
    const kw = ($('#fsFilterInput') ? $('#fsFilterInput').value : '').trim().toLowerCase();
    const list = fsState.files.filter(f => !kw || f.name.toLowerCase().includes(kw)).map(f => f.path);
    if(!list.length){ showMessage('提示','当前目录没有可选文件。'); return; }
    fsImportNow(list, {groupPick:true});
  });
  const fsModalEl = $('#fsModal');
  if(fsModalEl){
    fsModalEl.addEventListener('dragover', e => {
      if(e.dataTransfer.types.includes('Files') || e.dataTransfer.types.includes('text/fs-path')){ e.preventDefault(); fsModalEl.classList.add('drag-over'); }
    });
    fsModalEl.addEventListener('dragleave', e => {
      if(!fsModalEl.contains(e.relatedTarget)) fsModalEl.classList.remove('drag-over');
    });
    fsModalEl.addEventListener('drop', e => {
      e.preventDefault(); fsModalEl.classList.remove('drag-over');
      const src = e.dataTransfer.getData('text/fs-path');
      if(src){ fsMoveTo([src], fsState.dir); return; }
      if(e.dataTransfer.files && e.dataTransfer.files.length) fsDropUpload(e.dataTransfer.files, fsState.dir);
    });
  }
  const fsMainEl = $('#fsMain');
  if(fsMainEl){
    fsMainEl.addEventListener('dragover', e => {
      if(e.dataTransfer.types.includes('text/fs-path') || e.dataTransfer.types.includes('Files')){
        e.preventDefault(); e.dataTransfer.dropEffect = 'move'; fsMainEl.classList.add('drop-target');
      }
    });
    fsMainEl.addEventListener('dragleave', () => fsMainEl.classList.remove('drop-target'));
    fsMainEl.addEventListener('drop', e => {
      e.preventDefault(); e.stopPropagation(); fsMainEl.classList.remove('drop-target');
      const src = e.dataTransfer.getData('text/fs-path');
      if(src){ fsMoveTo([src], fsState.dir); return; }
      if(e.dataTransfer.files && e.dataTransfer.files.length){ fsDropUpload(e.dataTransfer.files, fsState.dir); }
    });
  }

  on($('#pickLocalBtn'), 'click', () => { pickWallpaperFromPanel(''); });
  on($('#pickWeBtn'), 'click', () => { pickWallpaperFromPanel('', 'we'); });
  on($('#pickLocalDirBtn'), 'click', e => { e.stopPropagation(); fsBrowse('wallpaper',{types:'media',title:'本地壁纸'}); });
  on($('#pickWeDirBtn'), 'click', e => { e.stopPropagation(); openWeWorkshop(); });
  on($('#wallFilesMulti'), 'change', e => { handleWallUploadFiles(e.target.files,''); e.target.value=''; });
  function bindImportPanel(btnId, panelId){
    const btn=$(btnId), panel=$(panelId);
    if(btn && panel) on(btn,'click',()=>panel.classList.toggle('hidden'));
  }
  bindImportPanel('#toggleImportBtn1','#importPanel1');
  on($('#wallBatchBtn'), 'click', ()=>{ batchToggle('wall'); renderWallpaperSettings(); });
  on($('#wallCleanBtn'), 'click', ()=>{ cleanupWalls(); });
  on($('#wallDupBtn'), 'click', ()=>openDedupModal('wallpaper'));
  on($('#groupWallDupBtn'), 'click', ()=>openDedupModal('wallpaper'));
  bindImportPanel('#toggleImportBtn2','#importPanel2');
  $$('.import-mode').forEach(mode=>{
    on(mode,'click',()=>{
      const panel=mode.dataset.panel, imode=mode.dataset.imode;
      $$(`.import-mode[data-panel="${panel}"]`).forEach(b=>b.classList.remove('active'));
      mode.classList.add('active');
      $$(`.import-body[data-panel="${panel}"]`).forEach(b=>b.classList.toggle('hidden', b.dataset.ibody!==imode));
    });
  });
  async function openRepkgGui(){
    await _releaseTopForExternal();
    const res=await api('/api/open-repkg-gui',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
    if(!res.ok) showMessage('打开失败',res.message||'未找到 REPKG 工具');
  }
  on($('#openRepkgGuiBtn1'), 'click', openRepkgGui);
  on($('#openRepkgGuiBtn2'), 'click', openRepkgGui);
  on($('#addGroupBtn'), 'click', () => openModal('#newGroupModal'));
  on($('#newGroupConfirm'), 'click', async () => { const name = $('#newGroupName') ? $('#newGroupName').value.trim() || '新分组' : '新分组'; const interval = $('#newGroupInterval') ? parseInt($('#newGroupInterval').value,10) || 30 : 30; await api('/api/wallpaper-groups',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,interval})}); closeModal($('#newGroupModal')); await refresh(); });
  on($('#groupNameInput'), 'change', async () => { const gid = DATA.settings.active_group_id; if(!gid) return; const name = $('#groupNameInput').value.trim(); await api('/api/wallpaper-groups/'+gid,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({name})}); await refresh(); });
  on($('#groupIntervalInput'), 'change', async () => { const gid = DATA.settings.active_group_id; if(!gid) return; const interval = parseInt($('#groupIntervalInput').value,10) || 0; await api('/api/wallpaper-groups/'+gid,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({interval})}); await refresh(); });
  on($('#delGroupBtn'), 'click', () => { const gid = DATA.settings.active_group_id; if(!gid) return; confirmDialog('删除分组','确定删除当前分组？壁纸将从该分组移除，其在其他分组的归属保留。', async ()=>{ await api('/api/wallpaper-groups/'+gid,{method:'DELETE'}); await refresh(); }); });
  on($('#addGroupWallUrlBtn'), 'click', () => addWallpaperUrl('#groupWallUrl', DATA.settings.active_group_id||''));
  on($('#pickGroupLocalBtn'), 'click', () => { pickWallpaperFromPanel(DATA.settings.active_group_id||''); });
  on($('#pickGroupWeBtn'), 'click', () => { pickWallpaperFromPanel(DATA.settings.active_group_id||'', 'we'); });
  on($('#pickGroupLocalDirBtn'), 'click', e => { e.stopPropagation(); fsBrowse('wallpaper',{types:'media',title:'本地壁纸'}); });
  on($('#pickGroupWeDirBtn'), 'click', e => { e.stopPropagation(); openWeWorkshop(); });
  on($('#groupWallFilesMulti'), 'change', e => { handleWallUploadFiles(e.target.files, DATA.settings.active_group_id||''); e.target.value=''; });

  function bindWallDrop(zoneSel, groupIdGetter){
    const zone=$(zoneSel); if(!zone) return;
    ['dragover','dragenter'].forEach(ev=>on(zone,ev,e=>{ e.preventDefault(); e.stopPropagation(); zone.classList.add('over'); }));
    on(zone,'dragleave',e=>{ e.preventDefault(); e.stopPropagation(); if(!zone.contains(e.relatedTarget)) zone.classList.remove('over'); });
    on(zone,'drop',async e=>{
      e.preventDefault(); e.stopPropagation(); zone.classList.remove('over');
      const dt=e.dataTransfer; const files=await collectDropFiles(dt);
      if(files.length) handleWallUploadFiles(files, (typeof groupIdGetter==='function'?groupIdGetter():'')||'');
    });
  }
  bindWallDrop('#singlePanel', ()=>'');
  bindWallDrop('#groupPanel', ()=>DATA.settings.active_group_id||'');

  // 「浏览本地文件夹」视频拖拽区：与场景包同款拖拽交互，拖入 MP4 / WebM 直接入库
  function bindWallMp4Drop(dropSel, groupIdGetter){
    const drop=$(dropSel); if(!drop) return;
    const defaultText=drop.dataset.defaultText || drop.textContent;
    const say=t=>{ drop.textContent=t; };
    on(drop,'click',()=>{ pickWallpaperFromPanel((typeof groupIdGetter==='function'?groupIdGetter():'')||''); });
    ['dragover','dragenter'].forEach(ev=>on(drop,ev,e=>{
      e.preventDefault(); e.stopPropagation();
      if(e.dataTransfer) e.dataTransfer.dropEffect='copy';
      drop.classList.add('over'); say('松开即可导入视频');
    }));
    on(drop,'dragleave',e=>{ e.preventDefault(); e.stopPropagation(); drop.classList.remove('over'); say(defaultText); });
    on(drop,'drop',async e=>{
      e.preventDefault(); e.stopPropagation(); drop.classList.remove('over'); say(defaultText);
      const dt=e.dataTransfer;
      const all=await collectDropFiles(dt);
      const files=all.filter(f=>/\.(mp4|webm)$/i.test(f.name)||(f.type||'').startsWith('video/'));
      if(!files.length){ showMessage('提示','请拖入 MP4 / WebM 视频文件。'); return; }
      say('正在导入视频…');
      await handleWallUploadFiles(files, (typeof groupIdGetter==='function' ? groupIdGetter() : '') || '');
    });
  }
  bindWallMp4Drop('#wallMp4DropS1', ()=>'');
  bindWallMp4Drop('#wallMp4DropS2', ()=>DATA.settings.active_group_id||'');

  // pkg 场景包：拖入 / 选择 → 点处理按钮上传，REPKG CLI 解包入库
  const pkgPending = {};
  function bindPkg(dropId, textId, fileId, pickId, btnId, groupIdGetter){
    const drop = $(dropId), text = $(textId),
          file = $(fileId), pick = $(pickId), btn = $(btnId);
    if(!drop || !file) return;
    const key = fileId;
    function setFile(f){
      if(!f){ pkgPending[key]=null; if(text) text.textContent='拖拽 .pkg 到这里，或点击选择文件'; return; }
      if(!/\.pkg$/i.test(f.name)){ showMessage('提示','请选择 .pkg 场景包文件。'); return; }
      pkgPending[key]=f; if(text) text.textContent='已选择：' + f.name;
    }
    drop.addEventListener('click', ()=>file.click());
    if(pick) on(pick,'click',()=>file.click());
    on(file,'change', e=>{ setFile(e.target.files && e.target.files[0]); e.target.value=''; });
    ['dragover','dragenter'].forEach(ev=>drop.addEventListener(ev, e=>{ e.preventDefault(); drop.classList.add('over'); }));
    ['dragleave','drop'].forEach(ev=>drop.addEventListener(ev, e=>{ e.preventDefault(); drop.classList.remove('over'); }));
    drop.addEventListener('drop', e=>{ const f=e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]; setFile(f); });
    if(btn) on(btn,'click', async ()=>{
      const f=pkgPending[key];
      if(!f){ showMessage('提示','请先拖入或选择一个 .pkg 文件。'); return; }
      const gid = (typeof groupIdGetter==='function' ? groupIdGetter() : '') || '';
      const fd=new FormData(); fd.append('file', f); if(gid) fd.append('group_id', gid);
      showMessage('处理中','正在解包 pkg，REPKG 提取视频 / 图片…');
      try{
        const r=await fetch('/api/wallpapers/import-pkg',{method:'POST',body:fd});
        const j=await r.json();
        if(!j.ok){ showMessage('解包失败', j.message||'未知错误'); return; }
        setFile(null);
        await refresh();
        showMessage('完成', (j.status==='reused'?'该素材已存在：':'已入库：') + j.name);
      }catch(err){ showMessage('解包失败', String(err)); }
    });
  }
  bindPkg('#pkgDropS1','#pkgDropTextS1','#pkgFileS1','#pkgPickBtnS1','#pkgBtnS1', ()=>'');
  bindPkg('#pkgDropS2','#pkgDropTextS2','#pkgFileS2','#pkgPickBtnS2','#pkgBtnS2', ()=>DATA.settings.active_group_id||'');
  // 分组：从已有壁纸挑选加入当前分组
  const pickWallPoolSel = new Set();
  function renderPickWallPool(){
    const gid = (DATA.settings && DATA.settings.active_group_id) || '';
    const list = $('#pickWallPoolList'); if(!list) return;
    const kw = ($('#pickWallPoolSearch') && $('#pickWallPoolSearch').value || '').toLowerCase().trim();
    const pool = (DATA.wallpapers||[]).filter(w=>{
      if(kw && !(w.name||'').toLowerCase().includes(kw)) return false;
      return true;
    });
    list.innerHTML='';
    if(!pool.length){ const li=document.createElement('li'); li.className='hint'; li.style.padding='10px 4px'; li.textContent='没有可管理的壁纸。'; list.appendChild(li); return; }
    pool.forEach(w=>{
      const li=document.createElement('li'); li.className='pool-pick-row';
      const isV=/\.(mp4|webm)(\?|$)/i.test(w.url);
      const bg = isV ? 'background-color:var(--accent);color:#fff;font-size:10px;font-weight:bold;display:grid;place-items:center;'
        : `background-image:url('${wallSrc(w.cover||w.url)}')`;
      const ids=wallGroupIds(w);
      const other=ids.filter(x=>x!==gid).map(groupNameOf).filter(Boolean);
      const state=ids.length?('已在：'+(other.length?other.join('、'):'当前分组')):'未分组';
      li.innerHTML=`<input type="checkbox" ${pickWallPoolSel.has(w.id)?'checked':''}><span class="mini-cover" style="${bg}">${isV?'视频':''}</span><span class="sort-name">${escapeHtml(w.name||'壁纸')}</span><span class="pool-state">${state}</span>`;
      const cb=li.querySelector('input[type=checkbox]');
      const sync=()=>{ if(cb.checked) pickWallPoolSel.add(w.id); else pickWallPoolSel.delete(w.id); };
      on(li,'click',e=>{ if(e.target!==cb){ cb.checked=!cb.checked; } sync(); });
      on(cb,'change',sync);
      list.appendChild(li);
    });
  }
  async function submitPickWallPool(){
    const gid=(DATA.settings&&DATA.settings.active_group_id)||'';
    if(!gid){ showMessage('提示','请先在上方选择一个分组。'); return; }
    let ok=0, changed=0;
    for(const w of (DATA.wallpapers||[])){
      const was=wallGroupIds(w).includes(gid);
      const now=pickWallPoolSel.has(w.id);
      if(now===was) continue;
      changed++;
      let ids=wallGroupIds(w).filter(x=>x!==gid);
      if(now) ids.push(gid);
      const r=await api('/api/wallpapers/'+w.id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({group_ids:ids})});
      if(r.ok) ok++;
    }
    pickWallPoolSel.clear();
    closeModal($('#pickWallPoolModal'));
    await refresh();
    showMessage('完成', changed?`已更新 ${ok} 张壁纸的分组归属。`:'分组归属未变化。');
  }
  on($('#pickFromPoolBtn'),'click',()=>{ pickWallPoolSel.clear(); const gid=(DATA.settings&&DATA.settings.active_group_id)||''; (DATA.wallpapers||[]).forEach(w=>{ if(wallGroupIds(w).includes(gid)) pickWallPoolSel.add(w.id); }); renderPickWallPool(); openModal('#pickWallPoolModal'); });
  on($('#pickWallPoolSearch'),'input',renderPickWallPool);
  on($('#pickWallPoolConfirm'),'click',submitPickWallPool);
  on($('#batchBookmarkConfirm'), 'click', submitBatchBookmark);
  on($('#addBmConfirm'), 'click', submitAddBookmark);
  on($('#addBmUrl'), 'keydown', e=>{ if(e.key==='Enter') submitAddBookmark(); });
  on($('#addBmName'), 'keydown', e=>{ if(e.key==='Enter') submitAddBookmark(); });
  on($('#saveApiKeyBtn'), 'click', () => { const k = $('#apiKeyInput') ? $('#apiKeyInput').value.trim() : ''; if(!k){ showMessage('提示','请输入 API Key。'); return; } localStorage.setItem('sf_api_key', k); checkApiRedDot(); showMessage('成功','API Key 已保存到本地。'); });
  on($('#clearApiKeyBtn'), 'click', () => { localStorage.removeItem('sf_api_key'); if($('#apiKeyInput')) $('#apiKeyInput').value = ''; checkApiRedDot(); showMessage('已清除','API Key 已从本地移除。'); });
  on($('#copyIpBtn'), 'click', () => { const v = $('#localIpInput') ? $('#localIpInput').value : ''; if(!v) return; navigator.clipboard.writeText(v).then(()=>showMessage('成功','已复制到剪贴板。')).catch(()=>prompt('复制失败，请手动复制：', v)); });

  on($('#backupExportBtn'), 'click', () => { window.location.href = '/api/backup/export'; });
  on($('#backupImportBtn'), 'click', () => { const f=$('#backupImportFile'); if(f) f.click(); });

  // ===== 缓存 / 内存清理 =====
  let cacheScanData = null;
  const _fmtMB = b => (Number(b||0)/1048576).toFixed(2)+' MB';
  async function refreshCacheSummary(){
    const r = await api('/api/cache/scan',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
    if(!r||!r.ok){ showMessage('扫描失败','缓存扫描返回异常。'); return; }
    cacheScanData = r;
    const cov=r.orphan_covers||{}, mem=r.memory_cache||{};
    if($('#cacheSummary')) $('#cacheSummary').textContent =
      `可清理：孤儿封面 ${cov.count||0} 个 / ${_fmtMB(cov.bytes)}，进程内存缓存 ${mem.count||0} 条；网页缓存在清理时由壳会话回收，保留登录态。`;
    if($('#cacheCleanBtn')) $('#cacheCleanBtn').disabled = !((cov.count>0)||(mem.count>0));
  }
  if($('#cacheScanBtn')) on($('#cacheScanBtn'), 'click', refreshCacheSummary);
  if($('#cacheCleanBtn')) on($('#cacheCleanBtn'), 'click', ()=>{
    const covers=$('#cacheOptCovers')&&$('#cacheOptCovers').checked;
    const memory=$('#cacheOptMemory')&&$('#cacheOptMemory').checked;
    const browser=$('#cacheOptBrowser')&&$('#cacheOptBrowser').checked;
    if(!covers&&!memory&&!browser){ showMessage('提示','请至少勾选一类要清理的缓存。'); return; }
    const items=[];
    if(covers) items.push('未被引用的抽取封面图标');
    if(memory) items.push('进程内图标内存缓存');
    if(browser) items.push('内嵌网页 HTTP 缓存（不影响登录态）');
    confirmDialog('清理缓存',`将清理：\n${items.join('\n')}\n\n壁纸、头像、音乐、品牌动画等素材不会删除。`, async ()=>{
      let browserCleared=false;
      if(browser){ try{ if(window.shellAPI&&window.shellAPI.clearCache){ await window.shellAPI.clearCache(); browserCleared=true; } }catch(_){} }
      const r=await api('/api/cache/clean',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({covers,memory})});
      if(r&&r.ok){
        const msg=[];
        if(covers) msg.push(`封面图标 ${r.removed_covers||0} 个，释放 ${_fmtMB(r.freed_bytes)}`);
        if(memory) msg.push('内存缓存已清空');
        if(browser) msg.push(browserCleared?'网页缓存已回收':'网页缓存跳过（非壳环境）');
        showMessage('清理完成', msg.join('；'));
        refreshCacheSummary();
      } else showMessage('清理失败', (r&&r.message)||'未知错误');
    },'确认清理');
  });
  on($('#backupImportFile'), 'change', async e => {
    const file=e.target.files&&e.target.files[0]; e.target.value=''; if(!file) return;
    showMessage('导入备份','导入将整包还原并覆盖当前配置与素材，建议先导出一份现有备份。确定继续？',[
      {text:'取消', onClick:()=>{}},
      {text:'导入', primary:true, onClick:async ()=>{
        const fd=new FormData(); fd.append('file',file);
        showMessage('还原中','正在解压并还原备份包…');
        const r=await api('/api/backup/import',{method:'POST',body:fd});
        if(r.ok){ showMessage('完成','备份已还原，即将刷新页面。'); setTimeout(()=>location.reload(), 1200); }
        else showMessage('导入失败', r.message||'未知错误');
      }}
    ]);
  });

  on($('#notesNewBtn'), 'click', newNote);
  on($('#notesBatchBtn'), 'click', ()=>{ batchToggle('notes'); renderNotes(); });
  on($('#notesCleanBtn'), 'click', ()=>{ cleanupNotes(); });
  on($('#saveBtn'), 'click', saveCurrentNote);
  on($('#suspendBtn'), 'click', suspendNote);
  on($('#noteName'), 'input', () => setDirty(true));
  on($('#noteSearchInput'), 'input', e => { noteSearchQuery = e.target.value.trim().toLowerCase(); renderNotes(); });
  on($('#translateBtn'), 'click', doTranslate);
  on($('#trClose'), 'click', () => { if($('#translateResult')) $('#translateResult').style.display='none'; });
  on($('#trReplacePure'), 'click', () => trApply('pure'));
  on($('#trReplace'), 'click', () => trApply('both'));
  on($('#trAppend'), 'click', () => trApply('append'));
  on($('#radixBtn'), 'click', () => { openModal('#radixModal'); radixHint(); });
  on($('#radixBase'), 'change', radixHint);
  on($('#radixConvertBtn'), 'click', radixConvert);

  const aSym=$('#anchorSymBtn'); if(aSym) on(aSym,'click',e=>{ e.stopPropagation(); openMathSymPanel(aSym,$('#anchorContent')); });
  const noteEd=$('#noteContent');
  const insertTpl=(tex)=>{ if(noteEd) insertTextAtEditor(noteEd,'$'+tex+'$'); };
  const supBtn=$('#supBtn'); if(supBtn) on(supBtn,'click',()=>applySupSub(noteEd,'sup'));
  const subBtn=$('#subBtn'); if(subBtn) on(subBtn,'click',()=>applySupSub(noteEd,'sub'));
  const fracBtn=$('#fracBtn'); if(fracBtn) on(fracBtn,'click',()=>insertTpl('\\frac{a}{b}'));
  const sqrtBtn=$('#sqrtBtn'); if(sqrtBtn) on(sqrtBtn,'click',()=>insertTpl('\\sqrt{a}'));
  const limitBtn=$('#limitBtn'); if(limitBtn) on(limitBtn,'click',()=>insertTpl('\\big|_{0}^{1}'));
  const intBtn=$('#intBtn'); if(intBtn) on(intBtn,'click',()=>insertTpl('\\int_{0}^{1} f(x)\\,dx'));
  const beautifyBtn=$('#beautifyBtn'); if(beautifyBtn) on(beautifyBtn,'click',()=>beautifyNoteEditor());
  const undoBtn=$('#undoBtn'); if(undoBtn) on(undoBtn,'click',()=>{ if(!noteEd) return; noteEd.focus(); try{ document.execCommand('undo'); }catch(e){} renderMathIn(noteEd); noteEd.dispatchEvent(new Event('input',{bubbles:true})); setDirty(true); soundClick(); });
  const nc=$('#noteContent'); if(nc) on(nc,'focus',()=>{ mathTarget=nc; });
  const ac=$('#anchorContent'); if(ac) on(ac,'focus',()=>{ mathTarget=ac; });
  // 记录正文里的光标位置，供面板插入公式时恢复
  [nc,ac].forEach(ed=>{
    if(!ed) return;
    const saveRange=()=>{
      const s=window.getSelection();
      if(s && s.rangeCount && s.anchorNode && ed.contains(s.anchorNode)){
        mathRange=s.getRangeAt(0).cloneRange();
      }
    };
    ['keyup','mouseup'].forEach(ev=>on(ed,ev,saveRange));
    on(ed,'input',()=>{ saveRange(); cleanupMathEditor(ed); });
    on(ed,'paste',e=>{
      const dt=e.clipboardData; if(!dt) return;
      const text=dt.getData('text/plain');
      if(!text) return;
      e.preventDefault();
      insertTextAtEditor(ed, normalizePasteLatex(sanitizeAiText(text)));
    });
  });
  // 公式源码编辑浮层
  bindMathEditTpl();
  bindMathEditModes();
  const meInput=$('#mathEditInput');
  if(meInput){
    on(meInput,'input',()=>{ renderEditPreview(); mathPushHistory(); refreshSelPreview(); refreshMathHighlight(); });
    ['select','keyup','click'].forEach(ev=>on(meInput,ev,refreshSelPreview));
    on(meInput,'scroll',()=>refreshMathHighlight());
    on(meInput,'keydown',e=>{
      if(e.key==='Enter' && (e.ctrlKey||e.metaKey)){ e.preventDefault(); closeMathEditPop(true); }
      else if(e.key==='Escape'){ e.preventDefault(); closeMathEditPop(false); }
    });
    on(meInput,'blur',()=>closeMathEditPop(true));
  }
  const meUndo=$('#mathEditUndoBtn'), meRedo=$('#mathEditRedoBtn');
  if(meUndo){ on(meUndo,'mousedown',e=>e.preventDefault()); on(meUndo,'click',()=>mathUndo()); }
  if(meRedo){ on(meRedo,'mousedown',e=>e.preventDefault()); on(meRedo,'click',()=>mathRedo()); }
  const meSave=$('#mathEditSaveBtn'), meCancel=$('#mathEditCancelBtn');
  if(meSave){ on(meSave,'mousedown',e=>e.preventDefault()); on(meSave,'click',()=>closeMathEditPop(true)); }
  if(meCancel){ on(meCancel,'mousedown',e=>e.preventDefault()); on(meCancel,'click',()=>closeMathEditPop(false)); }
  [nc,ac].forEach(ed=>{ if(ed) on(ed,'click',e=>{ const f=e.target.closest('.math-formula'); if(f){ e.stopPropagation(); openMathEditPop(f); } }); });
  // 右键上下文菜单：打开已有公式 / 插入新公式
  const noteMathBtn=$('#noteMathBtn'), anchorSymBtn=$('#anchorSymBtn');
  let ctxNode=null, ctxEditor=null;
  function hideCtxMenu(){ const m=$('#ctxMenu'); if(m) m.style.display='none'; }
  function showCtxMenu(x,y){ const m=$('#ctxMenu'); if(!m) return; m.style.display='block'; const r=m.getBoundingClientRect(); let left=x, top=y; if(left+r.width>window.innerWidth-8) left=window.innerWidth-r.width-8; if(top+r.height>window.innerHeight-8) top=window.innerHeight-r.height-8; m.style.left=Math.max(8,left)+'px'; m.style.top=Math.max(8,top)+'px'; }
  [nc,ac].forEach(ed=>{ if(!ed) return; on(ed,'contextmenu',e=>{ const f=e.target.closest('.math-formula'); ctxNode=f||null; ctxEditor=ed; const openItem=$('#ctxOpenMath'), insItem=$('#ctxInsertMath'); if(openItem) openItem.style.display=f?'block':'none'; if(insItem) insItem.style.display=f?'none':'block'; e.preventDefault(); e.stopPropagation(); showCtxMenu(e.clientX,e.clientY); }); });
  const ctxOpen=$('#ctxOpenMath'); if(ctxOpen) on(ctxOpen,'click',e=>{ e.stopPropagation(); hideCtxMenu(); if(ctxNode) openMathEditPop(ctxNode); });
  const ctxIns=$('#ctxInsertMath'); if(ctxIns) on(ctxIns,'click',e=>{ e.stopPropagation(); hideCtxMenu(); if(!ctxEditor) return; const btn=ctxEditor===ac?anchorSymBtn:noteMathBtn; openMathSymPanel(btn, ctxEditor); });
  on(document,'mousedown',e=>{ const m=$('#ctxMenu'); if(m && m.style.display!=='none' && !e.target.closest('#ctxMenu')) hideCtxMenu(); });
  on(document,'contextmenu',e=>{ if(!e.target.closest('.note-content') && !e.target.closest('#anchorContent')) hideCtxMenu(); });
  on(document,'click',e=>{ const pop=$('#mathEditPop'); if(!pop||pop.style.display==='none') return; if(!e.target.closest('#mathEditPop') && !e.target.closest('.math-formula') && !e.target.closest('#ctxMenu') && !e.target.closest('.note-mark-tools') && !e.target.closest('#mathSymPanel')) closeMathEditPop(true); });
  const trBtn=$('#trSelBtn'); if(trBtn) on(trBtn,'click',e=>{ e.stopPropagation(); translateSel(); });
  const trIns=$('#trSelInsertBtn'); if(trIns) on(trIns,'click',e=>{ e.stopPropagation(); insertTranslationBelow(); });
  [nc,ac].forEach(bindSelTranslate);
  on(document,'mousedown',e=>{ if(!e.target.closest('#trSelBtn') && !e.target.closest('#trSelPop')) hideTrSel(); });
  on(document,'click',e=>{ const p=$('#mathSymPanel'); if(!p||p.style.display==='none') return; if(!e.target.closest('#mathSymPanel') && !e.target.closest('#anchorSymBtn') && !e.target.closest('#noteMathBtn')) closeMathSymPanel(); });

  on(document, 'keydown', e => {
    // ===== 快捷轮盘（GTA5 风格）：按住 Tab 唤出 → 滑动高亮扇区 → 松开 Tab 进入；也支持左键 / Enter 进入；Esc 取消退出 =====
    // 焦点在文本框 / 富文本编辑器里时让位给原生 Tab（缩进、切焦点），不抢键
    if(e.key === 'Tab' && !e.ctrlKey && !e.altKey && !e.metaKey && !e.shiftKey && !focusedTextEntry()){
      e.preventDefault();
      if(e.repeat) return;            // 按住 Tab 的自动重复不反复开关轮盘，避免闪屏与卡顿
      if(RW_OPEN){ rwByTab = true; return; }   // 轮盘已开：Tab 不再负责关闭，松开时再提交（Esc 取消）
      openRadialWheel();
      rwByTab = true;                 // 标记本次轮盘由按住 Tab 唤出，松开 Tab 即确认
      return;
    }
    if(RW_OPEN){
      e.preventDefault();
      if(e.repeat) return;            // 轮盘开着时长按 Esc/Enter 不连发
      if(e.key === 'Escape'){ closeRadialWheel(); }
      else if(e.key === 'Enter'){ if(rwSel >= 0) activateRadialWheel(); }
      return;
    }
    if(e.ctrlKey && e.key === 's'){ if($('#notesModal') && $('#notesModal').classList.contains('show')){ e.preventDefault(); saveCurrentNote(); } return; }
    // ESC：等价点击空白处 —— 挂起网页 / 关闭 AI 面板 / 挂起备忘录 / 关闭弹窗。
    // 焦点在文本输入控件时只收回小浮层，不关闭主面板/弹窗，避免误丢已填或未保存内容。
    if(e.key === 'Escape'){
      e.preventDefault();
      // 先收编辑器内的小浮层：右键菜单 / 公式编辑弹层 / 符号面板 / 选中翻译弹层
      const cm=$('#ctxMenu'); if(cm && cm.style.display!=='none'){ hideCtxMenu(); return; }
      const mep=$('#mathEditPop'); if(mep && mep.style.display!=='none'){ closeMathEditPop(true); return; }
      const msp=$('#mathSymPanel'); if(msp && msp.style.display!=='none'){ closeMathSymPanel(); return; }
      const tsp=$('#trSelPop'); if(tsp && tsp.style.display!=='none'){ hideTrSel(); return; }
      if(focusedTextEntry()) return;
      if($('#webviewPanel') && $('#webviewPanel').classList.contains('show')){ closePanelForReal($('#webviewPanel')); return; }
      const hp=$('#hubPop'); if(hp && hp.classList.contains('show')){ closeHubPop(); return; }
      const ai = $('#aiPanel'); if(ai && ai.classList.contains('show')){ closePanelForReal(ai); return; }
      // 备忘录按 Esc 走挂起：草稿存入暂存并进入右栏可恢复，不做彻底关闭丢弃未保存内容
      const notes = $('#notesModal'); if(notes && notes.classList.contains('show')){ suspendPanel(notes); return; }
      const anchor = $('#anchorModal'); if(anchor && anchor.classList.contains('show')){ closeAnchorModal(true); return; }
      const openModalEls = $$('.modal.show');
      if(openModalEls.length){
        // 叠加弹窗时关闭 z-index 最顶层（最后打开）的那个，避免误关底层父弹窗
        const topModal = openModalEls.slice().sort((a,b)=>(parseInt(b.style.zIndex)||0)-(parseInt(a.style.zIndex)||0))[0];
        closePanelForReal(topModal); return;
      }
      clearSelection();
      return;
    }
    const key = e.key.toLowerCase();
    const ae = document.activeElement;
    const aeTag = ae && ae.tagName ? ae.tagName : '';
    const formEl = ['INPUT', 'TEXTAREA', 'SELECT'].includes(aeTag) || !!(ae && ae.isContentEditable);
    if(formEl){
      const inSettings = ae && ae.closest && !!ae.closest('#settingsModal');
      if(!(inSettings && ['a','d','w','s','enter'].includes(key))){ return; }
      if(ae && ae.blur) ae.blur();
    }
    // 焦点停在按钮 / 链接上时（鼠标点过、Tab 聚焦或刚关掉的弹窗遗留）：Enter / 空格交还给控件自身的原生点击，
    // 不再叠加全局快捷键动作，避免"点完按钮按回车/空格"同一次按键触发两件事；
    // 其余字母键（WASD 导航）照常可用，先把按钮失焦，免得之后的回车/空格又点到它。
    const aeCtrl = focusedClickControl();
    if(aeCtrl){
      if(e.key === 'Enter' || key === ' ') return;
      try{ aeCtrl.blur(); }catch(_){}
    }

    // 裸键退出兜底（仅壳聚焦、且无浮层/面板打开时生效；未聚焦仍走全局组合键 Ctrl+Shift+B/Q）
    const _busy = ($('#webviewPanel') && $('#webviewPanel').classList.contains('show'))
      || ($('#aiPanel') && $('#aiPanel').classList.contains('show'))
      || ($('#notesModal') && $('#notesModal').classList.contains('show'))
      || ($('#anchorModal') && $('#anchorModal').classList.contains('show'))
      || anyModalOpen();
    if(!_busy && !e.ctrlKey && !e.shiftKey && !e.altKey){
      if(key==='b'){ e.preventDefault(); backToMain(); return; }
      if(key==='q'){ e.preventDefault(); clearSelection(); return; }
    }

    // 隐藏 / 恢复全部图标（聚焦兜底；未聚焦时由主进程全局键转发 toggle-icons）
    if(e.ctrlKey && e.shiftKey && key==='h'){ e.preventDefault(); if(window.__toggleIcons) window.__toggleIcons(); return; }

    // 场景一：内嵌网页面板 —— A/D 在标签页之间左右切换（即时生效，免回车）；仅当它是当前最顶层浮层时生效
    if(isTopPanel('webviewPanel')){
      const tabs = [...document.querySelectorAll('#wvTabs button')];
      if(kbFocusIdx['wv']===undefined){
        const cur = tabs.findIndex(b=>b.classList.contains('primary'));
        kbFocusIdx['wv'] = cur>=0 ? cur : 0;
      }
      if(tabs.length && (key==='a' || key==='d')){
        e.preventDefault(); kbMove(tabs, key, 'wv');
        const el = tabs[kbFocusIdx['wv']];
        if(el) el.click();
      }
      else if(e.key==='Enter'){ const i=kbFocusIdx['wv']; if(tabs[i]){ e.preventDefault(); tabs[i].click(); } }
      return;
    }

    // 场景二：设置弹窗 —— 顶部标签 / 单个·分组 / 声音行（W/S 纵向切组，A/D 组内左右）→ 筛选标签 →(分组) 分组钮(WSAD 四向) → 壁纸条目；Enter 选中
    // 仅当设置弹窗是最顶层时生效：壁纸池选择 / 消息确认等子弹窗打开时快捷键不穿透到背后的设置页
    if(isTopPanel('settingsModal')){
      const topTabs = [...document.querySelectorAll('#settingsModal .tab')].filter(el=>el.getClientRects().length>0);
      const modeBtns = [...document.querySelectorAll('#settingsModal .mode-btn')].filter(el=>el.getClientRects().length>0);
      const soundRow = [...document.querySelectorAll('#tab-wallpaper .wall-sound-row')].filter(el=>el.offsetParent);
      const filterTabs = [...document.querySelectorAll('#tab-wallpaper .wall-tab')].filter(el=>el.offsetParent);
      const chips = [...document.querySelectorAll('#groupChips .group-chip')].filter(el=>el.offsetParent);
      const items = [...document.querySelectorAll('#wallSortList li.sort-item, #groupWallList li.sort-item')].filter(el=>el.offsetParent);
      const activeTop = topTabs.findIndex(b=>b.classList.contains('active'));
      const onWallpaper = activeTop>=0 && topTabs[activeTop].dataset.tab==='wallpaper';
      const wallMode = (DATA.settings&&DATA.settings.wallpaper_mode)||'single';
      const hasGroups = wallMode==='group' && chips.length>0;
      let area = kbArea['settings'] || 'tabs';
      if(!onWallpaper) area='tabs';
      const paint=(list,idx)=>{ document.querySelectorAll('.kb-focus').forEach(el=>el.classList.remove('kb-focus')); list.forEach((el,i)=>el.classList.toggle('kb-focus',i===idx)); if(list[idx]&&list[idx].scrollIntoView) list[idx].scrollIntoView({block:'nearest',inline:'nearest'}); };
      const enterItems=()=>{ kbArea['settings']='items'; delete kbFocusIdx['settings-groups']; kbFocusIdx['settings-items']=0; paint(items,0); };

      // tabs 层三组纵向排布（自上而下）：gTop 主标签 / gSound 声音行 / gMode 单个·分组
      const groups=[topTabs, soundRow, modeBtns].filter(g=>g.length);

      if(area==='tabs'){
        let gi=kbFocusIdx['settings-grp'];
        if(gi===undefined || !groups[gi] || !groups[gi].length) gi = onWallpaper ? groups.length-1 : 0;
        const cur=groups[gi];
        if(kbFocusIdx['settings']===undefined){ const act=cur.findIndex(b=>b.classList.contains('active')); kbFocusIdx['settings']=act>=0?act:0; }
        const curEl=cur[kbFocusIdx['settings']];
        const moveGrp=(dir)=>{ let ng=gi; for(let k=0;k<groups.length;k++){ ng=(ng+dir+groups.length)%groups.length; if(groups[ng].length) break; } const ngList=groups[ng]; const act=ngList.findIndex(b=>b.classList.contains('active')); kbFocusIdx['settings-grp']=ng; kbFocusIdx['settings']=act>=0?act:0; paint(ngList, kbFocusIdx['settings']); };
        if(key==='a'||key==='d'){
          e.preventDefault();
          if(cur===soundRow){
            const v=parseInt(localStorage.getItem('wall_volume')||'50',10)+(key==='d'?5:-5);
            setWallVolume(v);
          } else {
            kbMove(cur,key,'settings');
            const el=cur[kbFocusIdx['settings']];
            if(el){ el.click(); if(el.classList.contains('tab')){ delete kbFocusIdx['settings-grp']; delete kbFocusIdx['settings-filter']; delete kbFocusIdx['settings-items']; } }
          }
        } else if(key==='w'){
          e.preventDefault(); moveGrp(-1);
        } else if(key==='s'){
          e.preventDefault();
          if(gi===groups.length-1 && onWallpaper){
            if(hasGroups){ kbArea['settings']='groups'; delete kbFocusIdx['settings']; delete kbFocusIdx['settings-grp']; delete kbFocusIdx['settings-filter']; kbFocusIdx['settings-groups']=0; paint(chips,0); }
            else if(filterTabs.length){ kbArea['settings']='filter'; delete kbFocusIdx['settings']; delete kbFocusIdx['settings-grp']; kbFocusIdx['settings-filter']=0; paint(filterTabs,0); }
          }
          else moveGrp(1);
        } else if(key==='enter'){
          e.preventDefault();
          if(cur===soundRow){ toggleWallSound(); }
          else if(curEl && cur!==modeBtns) curEl.click();
        } else if(key===' '){
          e.preventDefault(); toggleWallSound();
        }
      } else if(area==='filter'){
        if(!filterTabs.length){ kbArea['settings']=hasGroups?'groups':'tabs'; }
        else{
          if(kbFocusIdx['settings-filter']===undefined){ const cur=filterTabs.findIndex(b=>b.classList.contains('active')); kbFocusIdx['settings-filter']=cur>=0?cur:0; }
          if(key==='a'||key==='d'){
            e.preventDefault(); kbMove(filterTabs,key,'settings-filter');
            const el=filterTabs[kbFocusIdx['settings-filter']]; if(el) el.click();
          } else if(key==='w'){
            e.preventDefault();
            if(hasGroups){ kbArea['settings']='groups'; delete kbFocusIdx['settings-filter']; paint(chips, kbFocusIdx['settings-groups']||0); }
            else { kbArea['settings']='tabs'; delete kbFocusIdx['settings-filter']; const mb=groups[groups.length-1]; const act=mb.findIndex(b=>b.classList.contains('active')); kbFocusIdx['settings']=act>=0?act:0; paint(mb, kbFocusIdx['settings']); }
          } else if(key==='s'){
            e.preventDefault();
            if(items.length) enterItems();
          }
        }
      } else if(area==='groups'){
        if(!chips.length){ kbArea['settings']='tabs'; }
        else{
          if(kbFocusIdx['settings-groups']===undefined){ const ci=chips.findIndex(c=>c.classList.contains('active')); kbFocusIdx['settings-groups']=ci>=0?ci:0; }
          if(key==='a'||key==='d'){
            e.preventDefault(); kbMove(chips,key,'settings-groups');
          } else if(key==='w'){
            e.preventDefault();
            kbArea['settings']='tabs'; delete kbFocusIdx['settings-groups'];
            const mb=groups[groups.length-1];
            const act=mb.findIndex(b=>b.classList.contains('active'));
            kbFocusIdx['settings']=act>=0?act:0;
            paint(mb, kbFocusIdx['settings']);
          } else if(key==='s'){
            e.preventDefault();
            if(filterTabs.length){ kbArea['settings']='filter'; delete kbFocusIdx['settings-groups']; kbFocusIdx['settings-filter']=0; paint(filterTabs,0); }
          } else if(key==='enter'){ const c=chips[kbFocusIdx['settings-groups']]; if(c){ e.preventDefault(); c.click(); } }
        }
      } else {
        if(!items.length){ kbArea['settings']='filter'; }
        else{
          if(kbFocusIdx['settings-items']===undefined) kbFocusIdx['settings-items']=0;
          if(key==='w'||key==='s'){
            e.preventDefault();
            if(key==='w' && kbFocusIdx['settings-items']===0){ kbArea['settings']='filter'; delete kbFocusIdx['settings-items']; paint(filterTabs, kbFocusIdx['settings-filter']||0); }
            else kbMove(items,key,'settings-items');
          } else if(key==='a'||key==='d'){
            e.preventDefault(); kbMove(items, key==='d'?'s':'w', 'settings-items');
          } else if(key==='enter'){ const i=kbFocusIdx['settings-items']; if(items[i]){ e.preventDefault(); items[i].click(); } }
        }
      }
      return;
    }

    // 场景三：菜单弹窗 —— 主标签/分类横排 A/D，条目纵列 W/S；S 下移、W 回退；Enter 仅打开
    if(isTopPanel('menuModal')){
      const recItems=[...document.querySelectorAll('#recList .rec-item')];
      const mineItems=[...document.querySelectorAll('#mineWebList .rec-item')];
      const cols={rec:recItems, mine:mineItems};
      const subTabs=[...document.querySelectorAll('#mineWebTabs .mine-tab')];
      if(kbArea['menuCol']!=='rec' && kbArea['menuCol']!=='mine') kbArea['menuCol']='rec';
      const curCol=kbArea['menuCol'];
      const zone=kbArea['menuZone']||'main';
      const clearFocus=()=>document.querySelectorAll('.kb-focus').forEach(el=>el.classList.remove('kb-focus'));
      const enterItems=()=>{
        if(!cols[curCol].length) return;
        e.preventDefault();
        kbArea['menuZone']='items'; kbFocusIdx['menu-'+curCol]=0;
        clearFocus();
        const first=cols[curCol][0]; first.classList.add('kb-focus');
        if(first.scrollIntoView) first.scrollIntoView({block:'nearest'});
      };
      const paintSub=()=>{
        clearFocus();
        const tabsNow=[...document.querySelectorAll('#mineWebTabs .mine-tab')];
        let si=kbFocusIdx['menu-sub']; if(si===undefined) si=tabsNow.findIndex(t=>t.dataset.mtab===mineTab); if(si<0) si=0;
        kbFocusIdx['menu-sub']=si; if(tabsNow[si]) tabsNow[si].classList.add('kb-focus');
      };

      if(zone==='main'){
        if(key==='a'||key==='d'){
          e.preventDefault();
          const order=['rec','mine'];
          let ci=order.indexOf(curCol);
          ci=(ci+(key==='d'?1:-1)+order.length)%order.length;
          switchMenuTab(order[ci]);
        } else if(key==='s'){
          e.preventDefault();
          if(curCol==='mine' && subTabs.length){ kbArea['menuZone']='sub'; paintSub(); }
          else enterItems();
        }
      } else if(zone==='sub'){
        if(key==='a'||key==='d'){
          e.preventDefault();
          if(subTabs.length){
            let si=kbFocusIdx['menu-sub']; if(si===undefined) si=subTabs.findIndex(t=>t.dataset.mtab===mineTab); if(si<0) si=0;
            si=(si+(key==='d'?1:-1)+subTabs.length)%subTabs.length;
            kbFocusIdx['menu-sub']=si; subTabs[si].click(); paintSub();
          }
        } else if(key==='w'){
          e.preventDefault(); kbArea['menuZone']='main'; clearFocus();
        } else if(key==='s'){
          enterItems();
        }
      } else {
        if(key==='w'||key==='s'){
          e.preventDefault();
          const backZone=(curCol==='mine')?'sub':'main';
          if(!cols[curCol].length || (key==='w' && kbFocusIdx['menu-'+curCol]===0)){
            kbArea['menuZone']=backZone; delete kbFocusIdx['menu-'+curCol]; clearFocus();
            if(backZone==='sub') paintSub();
          } else { kbMove(cols[curCol],key,'menu-'+curCol); }
        }
      }
      if(e.key==='Enter'){
        const list=cols[curCol];
        let i=kbFocusIdx['menu-'+curCol]; if(i===undefined||i<0||i>=list.length) i=0;
        if(list[i]){ e.preventDefault(); list[i].click(); }
      }
      return;
    }

    // 场景四：软件中心弹窗 —— 主分类行 / 子标签行(喜欢·收藏) / 卡片 三层；横排 A/D，纵向 W/S，Enter 打开
    // 仅当软件中心是最顶层时生效：添加软件 / 目录扫描 / 消息确认等子弹窗打开时，A/D/S/W/Enter 不再作用于背后的软件中心
    if(isTopPanel('softwareModal')){
      const tabs = [...document.querySelectorAll('#swCatTabs .tab')];
      const mine = [...document.querySelectorAll('#swMineTabs .tab')];
      const cards = [...document.querySelectorAll('#softwareList .site-card')];
      let area = kbArea['software'] || 'tabs';
      const paintFocus=(list,idx)=>{ document.querySelectorAll('.kb-focus').forEach(el=>el.classList.remove('kb-focus')); list.forEach((el,i)=>el.classList.toggle('kb-focus',i===idx)); };
      if(area === 'tabs'){
        if(key==='a' || key==='d'){
          if(tabs.length){
            let ti = kbFocusIdx['sw-cat']; if(ti===undefined){ ti=tabs.findIndex(t=>t.classList.contains('active')); if(ti<0) ti=0; }
            ti = (ti + (key==='d'?1:-1) + tabs.length) % tabs.length;
            kbFocusIdx['sw-cat']=ti; delete kbFocusIdx['software'];
            tabs[ti].click();
          }
        } else if(key==='s' && mine.length){
          e.preventDefault();
          kbArea['software']='mine';
          let mi=kbFocusIdx['sw-mine']; if(mi===undefined) mi=Math.min(kbFocusIdx['sw-cat']||0, mine.length-1);
          kbFocusIdx['sw-mine']=mi; paintFocus(mine,mi); soundTick();
        }
      } else if(area === 'mine'){
        if(key==='a' || key==='d'){
          if(mine.length){
            let mi=kbFocusIdx['sw-mine']; if(mi===undefined) mi=0;
            mi=(mi+(key==='d'?1:-1)+mine.length)%mine.length;
            kbFocusIdx['sw-mine']=mi; mine[mi].click(); paintFocus(mine,mi);
          }
        } else if(key==='w'){
          e.preventDefault(); kbArea['software']='tabs';
          let ti=kbFocusIdx['sw-cat']; if(ti===undefined) ti=0; paintFocus(tabs,ti);
        } else if(key==='s' && cards.length){
          e.preventDefault();
          kbArea['software']='cards'; kbFocusIdx['software']=0;
          document.querySelectorAll('.kb-focus').forEach(el=>el.classList.remove('kb-focus'));
          cards[0].classList.add('kb-focus');
          if(cards[0].scrollIntoView) cards[0].scrollIntoView({block:'nearest',inline:'nearest'});
          soundTick();
        }
      } else {
        if(key==='w'){
          const cur = cards[kbFocusIdx['software']];
          if(!cards.length || !cur || cardInFirstRow(cur)){
            kbArea['software']='mine'; delete kbFocusIdx['software'];
            document.querySelectorAll('.kb-focus').forEach(el=>el.classList.remove('kb-focus'));
            let mi=kbFocusIdx['sw-mine']; if(mi===undefined) mi=0; paintFocus(mine,mi);
          } else { gridMove(cards,'w','software'); }
        }
        else if((key==='s'||key==='a'||key==='d') && cards.length){ gridMove(cards,key,'software'); }
      }
      if(e.key==='Enter' && kbArea['software']==='cards'){ const i=kbFocusIdx['software']; if(cards[i]){ e.preventDefault(); cards[i].click(); } }
      return;
    }

    // 场景五：应用详情弹窗 —— 默认选中「进入游戏」，A/D 左右切换按钮，回车执行当前按钮（子弹窗打开时不拦截）
    if($('#appDetailModal') && $('#appDetailModal').classList.contains('show')){
      const topOpen=document.querySelector('.modal.show');
      if(!topOpen || topOpen.id==='appDetailModal'){
        const btns=[...document.querySelectorAll('.detail-actions .btn')];
        if(btns.length){
          if(kbFocusIdx['detail']===undefined) kbFocusIdx['detail']=0;
          const paintDetail=()=>{ btns.forEach((b,i)=>b.classList.toggle('kb-focus',i===kbFocusIdx['detail'])); const cur=btns[kbFocusIdx['detail']]; if(cur) cur.scrollIntoView({block:'nearest',inline:'nearest'}); };
          paintDetail();
          if(key==='a'||key==='d'){
            e.preventDefault();
            kbFocusIdx['detail']=(kbFocusIdx['detail']+(key==='d'?1:-1)+btns.length)%btns.length;
            paintDetail(); soundTick();
          } else if(e.key==='Enter'){
            e.preventDefault(); const b=btns[kbFocusIdx['detail']]; if(b) b.click();
          }
        } else if(e.key==='Enter'){ const btn=$('#detailLaunchBtn'); if(btn) btn.click(); }
      }
      return;
    }

    // 主界面：A/D 移动应用卡片，W/S 切换分类；空格切换视频壁纸静音/解禁
    if(!anyModalOpen()){
      if(key===' '){ e.preventDefault(); toggleWallSound(); }
      else if(key==='d') moveSelection(1);
      else if(key==='a') moveSelection(-1);
      else if(key==='s') moveCategory(1);
      else if(key==='w') moveCategory(-1);
      else if(e.key==='Enter') activateCurrent();
    }
  });
  on($('#sideDock'), 'scroll', checkScrollTip);

  on($('#wvRefreshBtn'), 'click', () => {
    const wv = wvList.find(x => x.id === activeWvId);
    if (wv) { const fr = ensureWvFrame(wv); if (fr) fr.src = embedUrl(wv.url); }
  });
  on($('#wvSuspendBtn'), 'click', ()=>suspendPanel($('#webviewPanel')));
  on($('#wvCloseBtn'), 'click', closeWebview);

  // 拖拽外部网页链接到内嵌面板：监听挂到 document，并用常驻覆盖层盖住跨域 iframe 接住事件
  const wvPanel=$('#webviewPanel'), wvBody=$('.wv-body');
  if(wvPanel && wvBody){
    const dropUrl=e=>{
      const dt=e.dataTransfer;
      let s=(dt.getData('text/uri-list')||dt.getData('text/plain')||'').trim();
      if(!s && dt.getData('text/html')){
        const m=dt.getData('text/html').match(/href=["']([^"']+)["']/i);
        if(m) s=m[1];
      }
      s=s.split(/\r?\n/).map(x=>x.trim()).find(Boolean)||s;
      return normalizeSiteUrl(s);
    };
    const panelShown=()=>wvPanel.classList.contains('show');
    const inPanel=e=>{ const r=wvPanel.getBoundingClientRect(); return e.clientX>=r.left&&e.clientX<=r.right&&e.clientY>=r.top&&e.clientY<=r.bottom; };
    const setDragging=on=>{ wvBody.classList.toggle('dragging', on); };
    on(document,'dragenter',e=>{ if(panelShown()){ e.preventDefault(); e.stopPropagation(); setDragging(true); } });
    on(document,'dragover',e=>{ if(panelShown()){ e.preventDefault(); e.stopPropagation(); setDragging(true); } });
    on(document,'dragleave',e=>{
      if(!panelShown()) return;
      // 跨域 iframe 内 relatedTarget 为 null，此时若指针仍在面板矩形内则保留遮罩，避免被 iframe 重新吞事件
      if(e.relatedTarget && wvPanel.contains(e.relatedTarget)) return;
      if(inPanel(e)) return;
      setDragging(false);
    });
    on(document,'drop',e=>{
      if(!panelShown()||!inPanel(e)) return;
      e.preventDefault(); e.stopPropagation(); setDragging(false);
      const u=dropUrl(e);
      if(u && /^(https?:|file:)/i.test(u)){ openWebview(u, u); }
      else { showMessage('提示','未识别到有效的网页链接，请拖拽网址文本或标签页链接。'); }
    });
  }
  // 拖动网页面板：按住顶部标题栏空白处（按钮、标签以外）移动窗口
  // 允许拖出屏幕，仅保证标题栏有一部分留在屏内，方便再拖回来
  (function(){
    const panel = wvPanel, head = panel && panel.querySelector('.wv-head');
    if(!panel || !head) return;
    const KEEP_X = 6;    // 左右出屏后留在屏内的宽度（只留极细一条边）
    const KEEP_Y = 42;   // 上下出屏后留在屏内的高度（约一个标题栏，方便抓回）
    const THRESHOLD = 5; // 移动超过这个距离才算拖动，避免误触发按钮点击
    // 位移用 CSS 变量 + transform 实现：面板尺寸始终由 CSS inset 自适应窗口，拖动只改位移，不会残留怪尺寸
    const num = v => parseFloat(v) || 0;
    const getT = () => {
      const cs = getComputedStyle(panel);
      return { x: num(cs.getPropertyValue('--wv-tx')), y: num(cs.getPropertyValue('--wv-ty')) };
    };
    const setT = (x, y) => {
      panel.style.setProperty('--wv-tx', x.toFixed(0) + 'px');
      panel.style.setProperty('--wv-ty', y.toFixed(0) + 'px');
    };
    const clamp = (v, min, max) => Math.min(Math.max(v, min), Math.max(min, max));
    let pending = false, started = false, sx = 0, sy = 0, t0x = 0, t0y = 0, bx = 0, by = 0, pw = 0, ph = 0, shield = null;
    const endDrag = () => {
      pending = false; started = false;
      head.classList.remove('wv-grabbing');
      if (shield) { shield.remove(); shield = null; }
      setTimeout(() => panel.classList.remove('wv-no-transition'), 60);
      // 拖动结束后吞掉紧随其后的 click，避免被判成"点击空白处"而自动挂起网页
      const swallow = ev => { ev.stopPropagation(); ev.preventDefault(); };
      document.addEventListener('click', swallow, true);
      setTimeout(() => document.removeEventListener('click', swallow, true), 0);
    };
    // 整条标题栏都可以按住拖动（按钮、标签上按住后拖动同样生效，只有真正移动了才拦截点击）
    on(head, 'mousedown', e => {
      if(e.button !== 0) return;
      const r = panel.getBoundingClientRect();
      const t = getT();
      pending = true; started = false;
      sx = e.clientX; sy = e.clientY;
      t0x = t.x; t0y = t.y;
      bx = r.left - t.x; by = r.top - t.y;   // 未位移时的基准位置
      pw = r.width; ph = r.height;
    });
    on(document, 'mousemove', e => {
      if(!pending) return;
      if(e.buttons === 0) { started ? endDrag() : (pending = false); return; }  // 松手事件丢在窗口外时的兜底
      if(!started){
        if(Math.abs(e.clientX - sx) < THRESHOLD && Math.abs(e.clientY - sy) < THRESHOLD) return;
        started = true;
        // 拖动期间盖一层透明遮罩，避免鼠标经过网页 iframe 时事件被吞导致拖动卡住
        if (!shield) { shield = document.createElement('div'); shield.className = 'wv-drag-shield'; panel.appendChild(shield); }
        panel.classList.add('wv-no-transition');
        head.classList.add('wv-grabbing');
      }
      // 允许大部分区域移出屏幕，只保留一小条可见；底部钳制在任务栏安全边距之上，不盖住屏幕最底边热区
      const minX = -(bx + pw - KEEP_X), maxX = window.innerWidth - KEEP_X - bx;
      const minY = -(by + ph - KEEP_Y), maxY = (window.innerHeight - WV_BOTTOM_SAFE) - ph - by;
      setT(clamp(t0x + (e.clientX - sx), minX, maxX), clamp(t0y + (e.clientY - sy), minY, maxY));
    });
    on(document, 'mouseup', () => { if(pending) { started ? endDrag() : (pending = false); } });
    // 双击标题栏（非按钮处），面板回到屏幕中间
    on(head, 'dblclick', e => {
      if(e.target && e.target.closest && e.target.closest('button, .btn, a, input')) return;
      resetWebviewPanelPos();
    });
    // 窗口尺寸变化时，若面板已完全跑出可视范围，则复位居中
    on(window, 'resize', () => {
      const r = panel.getBoundingClientRect();
      if (r.right < KEEP_X || r.bottom < KEEP_Y || r.left > window.innerWidth - KEEP_X || r.top > window.innerHeight - KEEP_Y) {
        resetWebviewPanelPos();
      }
    });
  })();
  resetWebviewPanelPos();   // 页面加载时清掉可能残留的旧式定位/尺寸
  on($('#restoreWidget'), 'click', () => {
    if (wvList.length === 0) { showMessage('提示', '没有挂起的网页'); return; }
    // 恢复挂起的网页时，面板回到屏幕中间（避免上次拖出屏幕的位置残留）
    resetWebviewPanelPos();
    if ($('#webviewPanel')){ $('#webviewPanel').classList.add('show'); raiseShell(); if(window.__syncDeckState) window.__syncDeckState(); }
    if ($('#restoreWidget')) $('#restoreWidget').classList.remove('show');
    const wv = wvList.find(x => x.id === activeWvId) || wvList[0];
    activeWvId = wv.id;
    wvSuspendedAt = 0; wvUnloaded = false;
    const fr = ensureWvFrame(wv);
    reloadIfBlank(fr, wv.url);
    showWvFrame(wv.id);
    if ($('#wvAddressInput')) $('#wvAddressInput').value = wv.url;
    renderWvTabs();
    syncOpenAppsHealth();
  });
  on($('#wvExternalBtn'), 'click', () => {
    const wv = wvList.find(x => x.id === activeWvId);
    if (wv && /^https?:/i.test(wv.url)) { _releaseTopForExternal(); window.open(wv.url, '_blank'); }
  });
  
  // 动态绑定收藏按钮 (如果 HTML 没加)
  if (!$('#wvBookmarkBtn')) {
      const tools = document.querySelector('.wv-tools');
      if (tools) {
          const b = document.createElement('button');
          b.id = 'wvBookmarkBtn';
          b.className = 'btn tiny ghost';
          b.style.cssText = 'color:#fbbf24; border-color:rgba(251,191,36,.3)';
          b.textContent = '⭐ 收藏';
          tools.insertBefore(b, tools.firstChild);
      }
  }
  on($('#wvBookmarkBtn'), 'click', async () => {
    const wv = wvList.find(x => x.id === activeWvId);
    if (!wv) { showMessage('提示', '没有打开的网页'); return; }
    const url = normalizeSiteUrl(wv.url);
    let nameRaw = prompt('收藏名称（可留空，自动识别标题）：', wv.title || '');
    if (nameRaw == null) return;
    if (!nameRaw.trim()) { const t = await fetchSiteTitle(url); nameRaw = t || url; }
    const res = await api('/api/bookmarks', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: nameRaw.trim(), url })
    });
    if (res.ok) { showMessage('成功', '已添加到收藏夹'); if(!DATA.bookmarks) DATA.bookmarks=[]; if(res.bookmark && !DATA.bookmarks.find(b=>b.id===res.bookmark.id)) DATA.bookmarks.push(res.bookmark); renderMenu(); }
    else showMessage('失败', res.message || '未知错误');
  });
  
  on($('#wvGoBtn'), 'click', wvNavigateFromAddress);
  on($('#wvAddressInput'), 'keydown', e => { if(e.key === 'Enter') wvNavigateFromAddress(); });
  function copyWvUrl(){
    const act=wvList.find(x=>x.id===activeWvId);
    const v=(act&&act.url)||($('#wvAddressInput')?$('#wvAddressInput').value:'')||'';
    if(!v){ showMessage('提示','当前没有可复制的网址'); return; }
    const done=()=>showMessage('成功','网址已复制到剪贴板');
    const fallback=()=>{
      const ta=document.createElement('textarea');
      ta.value=v; ta.style.position='fixed'; ta.style.opacity='0'; ta.style.pointerEvents='none';
      document.body.appendChild(ta); ta.select();
      try{ document.execCommand('copy'); done(); }catch(e){ prompt('复制失败，请手动复制：',v); }
      document.body.removeChild(ta);
    };
    if(navigator.clipboard&&navigator.clipboard.writeText){ navigator.clipboard.writeText(v).then(done).catch(fallback); }
    else { fallback(); }
  }
  on($('#wvCopyUrlBtn'), 'click', copyWvUrl);

  on($('#aiReloadBtn'), 'click', () => { if(aiCurrent){ const s=aiSiteList().find(x=>x.id===aiCurrent); if(s && $('#aiFrame')) $('#aiFrame').src=s.url; } });
  on($('#aiExternalBtn'), 'click', () => { if(aiCurrent){ const s=aiSiteList().find(x=>x.id===aiCurrent); if(s){ _releaseTopForExternal(); window.open(s.url,'_blank'); } } });
  on($('#aiCloseBtn'), 'click', closeAiPanel);
  if($('#aiSuspendBtn')) on($('#aiSuspendBtn'), 'click', ()=>suspendPanel($('#aiPanel')));

  $$('[data-close]').forEach(b => on(b, 'click', () => { const m = b.closest('.modal'); if(m) closeModal(m); }));

  refresh().then(() => {
    if(localStorage.getItem('wall_sound') === '1'){ const vd = $('#wallpaperVideo'); if(vd && vd.src) { vd.muted = false; vd.volume = (localStorage.getItem('wall_volume') || 50) / 100; } }
  }).catch(e=>{ try{ if(window.shellAPI&&window.shellAPI.diag) window.shellAPI.diag('REFRESH_ERR '+(e&&(e.stack||e.message)||e)); }catch(_){} });
  }catch(err){ try{ if(window.shellAPI&&window.shellAPI.diag) window.shellAPI.diag('INIT_ERR '+(err&&(err.stack||err.message)||err)); }catch(_){} }
});

// ==================== 快捷轮盘（GTA5 风格 · Tab）与终焉时钟 ====================
// 轮盘：Tab 唤出全屏径向菜单 → 鼠标按方向滑动高亮扇区（中心圆盘不选中）→ 左键 / Enter 进入对应页面 → Tab / Esc 退出。
// 8 个扇区自正上方起顺时针：网页版 · 工作站 · 整合包 · 设置 · 推荐网页 · 音乐库 · 备忘录 · 主界面。
// 手感：打开瞬间按鼠标当前位置直接选中；mousemove 走 rAF 节流 + 缓存舞台几何；高亮只改前后两个节点；不抢重复按键。
let RW_OPEN = false, rwSel = -1, rwBuilt = false;
let rwByTab = false, rwMoved = false, rwOpenX = 0, rwOpenY = 0;
let rwSecEls = [], rwItemEls = [], rwGeo = null, rwPX = -1, rwPY = -1, rwMoveRaf = 0, rwLastTick = 0;
const RW_REDUCED = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
function isRadialWheelOpen(){ return RW_OPEN; }
const WHEEL_ITEMS = [
  { id:'web',      icon:'🌐', label:'网页版',   desc:'在浏览器打开七星网页版',       run:()=>openWebApp() },
  { id:'work',     icon:'🖥', label:'工作站',   desc:'打开个人工作站（本地 9191）',  run:()=>openWorkstation() },
  { id:'pack',     icon:'🧰', label:'整合包',   desc:'整合包软件中心',               run:()=>{ const b=$('#freeSitesBtn'); if(b) b.click(); } },
  { id:'settings', icon:'⚙', label:'设置',     desc:'启动器设置',                   run:()=>{ const b=$('#settingsBtn'); if(b) b.click(); } },
  { id:'menu',     icon:'☰', label:'推荐网页', desc:'推荐网页与收藏',               run:()=>{ const b=$('#menuBtn'); if(b) b.click(); } },
  { id:'music',    icon:'🎵', label:'音乐库',   desc:'打开音乐库',                   run:()=>{ const b=$('#musicLibBtn'); if(b) b.click(); } },
  { id:'notes',    icon:'📝', label:'备忘录',   desc:'打开备忘录',                   run:()=>openNotesPanel() },
  { id:'home',     icon:'🏠', label:'主界面',   desc:'收起浮层，回到主界面',         run:()=>backToMain() },
];
// 单个扇区路径：圆环（外径 252 / 内径 124，圆心 280,280），每格 45°，格间留 2.4° 缝隙
function wheelSectorPath(i){
  const R0=124, R1=252, C=280, GAP=2.4;
  const a0=(-90+i*45+GAP/2)*Math.PI/180, a1=(-90+(i+1)*45-GAP/2)*Math.PI/180;
  const pt=(r,a)=>[(C+r*Math.cos(a)).toFixed(2),(C+r*Math.sin(a)).toFixed(2)];
  const A=pt(R1,a0), B=pt(R1,a1), D=pt(R0,a1), E=pt(R0,a0);
  return `M${A[0]} ${A[1]} A${R1} ${R1} 0 0 1 ${B[0]} ${B[1]} L${D[0]} ${D[1]} A${R0} ${R0} 0 0 0 ${E[0]} ${E[1]} Z`;
}
function buildRadialWheel(){
  if(rwBuilt) return;
  const secG=$('#rwSectors'), itemG=$('#rwItems'); if(!secG||!itemG) return;
  const NS='http://www.w3.org/2000/svg';
  rwSecEls=[]; rwItemEls=[];
  WHEEL_ITEMS.forEach((it,i)=>{
    const p=document.createElementNS(NS,'path');
    p.setAttribute('d', wheelSectorPath(i));
    p.setAttribute('class','rw-sector'); p.dataset.i=String(i);
    secG.appendChild(p); rwSecEls.push(p);
    // 条目按扇区中线摆放在环带中段（半径 188 / 560 → 百分比定位，随舞台响应式缩放）
    const mid=(-90+(i+0.5)*45)*Math.PI/180, R=188;
    const btn=document.createElement('button');
    btn.type='button'; btn.className='rw-item'; btn.dataset.i=String(i); btn.tabIndex=-1;
    btn.style.left=(50+(R*Math.cos(mid))/5.6).toFixed(2)+'%';
    btn.style.top=(50+(R*Math.sin(mid))/5.6).toFixed(2)+'%';
    btn.innerHTML=`<span class="rw-item-icon">${it.icon}</span><span class="rw-item-label">${escapeHtml(it.label)}</span>`;
    itemG.appendChild(btn); rwItemEls.push(btn);
  });
  rwBuilt=true;
}
// 缓存舞台圆心与缩放（只在打开 / 窗口尺寸变化时量一次，mousemove 里不再触发布局读取）
function refreshWheelGeo(){
  const st=$('#rwStage'); if(!st) return false;
  const r=st.getBoundingClientRect(), w=st.offsetWidth||r.width;
  if(!r.width || !w) return false;
  rwGeo={ cx:r.left+r.width/2, cy:r.top+r.height/2, scale:w/560 };
  return true;
}
// 指针坐标 → 扇区下标（-1 = 落中心圆盘或外缘），360° 全方向都可滑到
function wheelIndexFromPoint(x,y){
  if(x<0 && y<0) return -1;
  if(!rwGeo && !refreshWheelGeo()) return -1;
  const dx=x-rwGeo.cx, dy=y-rwGeo.cy, dist=Math.hypot(dx,dy);
  if(dist < 80*rwGeo.scale) return -1;  // 中心圆盘：不选中，点一下等于取消退出
  let deg=Math.atan2(dx,-dy)*180/Math.PI; if(deg<0) deg+=360;
  return Math.floor((deg%360)/45);   // 扇区 i 覆盖上方顺时针 45i°–45(i+1)°，与 wheelSectorPath 绘制区间一致（原先 +22.5 会让高亮比鼠标偏向下一格半格）
}
function paintWheelSel(i, silent){
  if(i===rwSel) return;
  const prev=rwSel; rwSel=i;
  if(rwSecEls[prev]) rwSecEls[prev].classList.remove('active');
  if(rwSecEls[i]) rwSecEls[i].classList.add('active');
  if(rwItemEls[prev]) rwItemEls[prev].classList.remove('active');
  if(rwItemEls[i]) rwItemEls[i].classList.add('active');
  const root=$('#radialWheel'); if(root) root.classList.toggle('has-sel', i>=0);
  const it=i>=0?WHEEL_ITEMS[i]:null;
  const setText=(el,txt)=>{ if(el && el.textContent!==txt) el.textContent=txt; };
  setText($('#rwHubIcon'), it?it.icon:'✦');
  setText($('#rwHubLabel'), it?it.label:'快捷轮盘');
  setText($('#rwHubDesc'), it?it.desc:'滑动选页 · 松开 Tab 进入 · Esc 退出');
  if(!silent && i>=0 && prev!==-2){
    const t=performance.now();
    if(t-rwLastTick>45){ rwLastTick=t; soundTick(); }   // 快速划过时合并提示音，避免连发卡顿
  }
}
function openRadialWheel(){
  const root=$('#radialWheel'); if(!root) return;
  buildRadialWheel();
  const ae=document.activeElement; if(ae && ae!==document.body && ae.blur){ try{ ae.blur(); }catch(_){} }
  if(rwMoveRaf){ cancelAnimationFrame(rwMoveRaf); rwMoveRaf=0; }
  RW_OPEN=true; rwSel=-2; rwByTab=false; rwMoved=false; rwOpenX=rwPX; rwOpenY=rwPY;
  root.classList.add('show'); root.setAttribute('aria-hidden','false');
  refreshWheelGeo();
  // 打开瞬间鼠标已在哪个扇区就直接亮哪个扇区（不用先晃一下鼠标才响应）；落中心圆盘则不选
  paintWheelSel(wheelIndexFromPoint(rwPX, rwPY), true);
  soundClick();
}
function closeRadialWheel(){
  const root=$('#radialWheel'); if(!root||!RW_OPEN) return;
  if(rwMoveRaf){ cancelAnimationFrame(rwMoveRaf); rwMoveRaf=0; }
  RW_OPEN=false; rwByTab=false; rwMoved=false; paintWheelSel(-1, true); rwSel=-1;   // 先按旧 rwSel 清掉高亮，再复位（否则上一次的扇区残留 active）
  root.classList.remove('show'); root.setAttribute('aria-hidden','true');
}
function toggleRadialWheel(){ if(RW_OPEN) closeRadialWheel(); else openRadialWheel(); }
function activateRadialWheel(){
  if(!RW_OPEN) return;
  const it=rwSel>=0?WHEEL_ITEMS[rwSel]:null;
  closeRadialWheel();
  if(!it) return;
  soundClick();
  // 先收起轮盘再触发目标动作：关闭与弹窗打开错开一帧，避免同帧叠加重排
  setTimeout(()=>{ try{ it.run(); }catch(err){ console.error('WHEEL_RUN', err); } }, 0);
}
function initRadialWheel(){
  const root=$('#radialWheel'); if(!root) return;
  buildRadialWheel();
  // 记住鼠标位置（被动监听，不拦截任何事件）：轮盘打开瞬间即可按当前位置预选
  const track=e=>{ rwPX=e.clientX; rwPY=e.clientY; };
  window.addEventListener('mousemove', track, {passive:true, capture:true});
  window.addEventListener('pointermove', track, {passive:true, capture:true});
  // mousemove 逐帧合并：每个刷新周期最多算一次扇区
  root.addEventListener('mousemove', e=>{
    if(!RW_OPEN) return;
    rwPX=e.clientX; rwPY=e.clientY;
    if(!rwMoved && Math.hypot(rwPX-rwOpenX, rwPY-rwOpenY) >= 6) rwMoved=true;   // 真正滑动过才允许松开 Tab 提交
    if(rwMoveRaf) return;
    rwMoveRaf=requestAnimationFrame(()=>{
      rwMoveRaf=0;
      if(RW_OPEN) paintWheelSel(wheelIndexFromPoint(rwPX, rwPY));
    });
  }, {passive:true});
  root.addEventListener('mouseleave', ()=>{ if(RW_OPEN) paintWheelSel(-1); });
  root.addEventListener('click', e=>{
    if(!RW_OPEN) return;
    e.preventDefault(); e.stopPropagation();
    if(rwSel>=0) activateRadialWheel(); else closeRadialWheel(); // 中心盘 / 尚未滑向扇区时点击 = 取消退出
  });
  root.addEventListener('contextmenu', e=>{ if(RW_OPEN){ e.preventDefault(); e.stopPropagation(); closeRadialWheel(); } });
  // 松开 Tab = 确认：滑动到扇区后松手即进入对应页面；没滑动（快速点按 Tab）或落在中心盘则视为取消
  window.addEventListener('keyup', e=>{
    if(e.key!=='Tab' || !RW_OPEN || !rwByTab) return;
    e.preventDefault();
    if(rwMoved) paintWheelSel(wheelIndexFromPoint(rwPX, rwPY), true);   // 以松手瞬间指针位置为准（补上尚未执行的 rAF）
    if(rwMoved && rwSel>=0) activateRadialWheel(); else closeRadialWheel();
  }, true);
  window.addEventListener('blur', ()=>{ if(RW_OPEN) closeRadialWheel(); });
  window.addEventListener('resize', ()=>{ if(RW_OPEN){ rwGeo=null; refreshWheelGeo(); paintWheelSel(wheelIndexFromPoint(rwPX,rwPY), true); } }, {passive:true});
  window.__radialWheel={ open:openRadialWheel, close:closeRadialWheel, toggle:toggleRadialWheel, isOpen:isRadialWheelOpen, items:WHEEL_ITEMS, select:(i)=>paintWheelSel(i), activate:activateRadialWheel };
}

// 时钟（两块均复刻桌面 Rainmeter 插件 Jess in snow）：
// ① 右上 Time and Date：日号 25、整行大写月份 DECEMBER、竖排星期 FRIDAY、白色 24 小时制 22:xx（小时不补零、分钟两位）；
// ② 右下 Real'sWave：Format=%H'%M 的大号时间 00'10 + Format=%b.%d 的小号日期 Dec.26。
// 交互：按住任一块的文字拖动即可移动（位置记入 localStorage，刷新后保持）；右键复位到插件原位；
// 单击（没有拖动）→ 两块一起隐藏并释放资源（停掉定时器、整块 display:none；仅本次会话有效，刷新/重启后自动重新显示）；
// 隐藏后右上角出现「◷ 显示时钟」胶囊按钮，点一下恢复走时并回到上次位置。仅文字墨迹接收鼠标（CSS pointer-events:auto），空白处仍穿透。
function initHofClock(){
  const root=$('#hofClock'), wave=$('#hofWave'); if(!root) return;
  const elDay=$('#hcDay'), elMon=$('#hcMon'), elWeek=$('#hcWeek'), elHM=$('#hcHM'), restoreBtn=$('#hcRestore');
  const elWTime=$('#hwHM'), elWDate=$('#hwDate');
  if(!elHM) return;
  const pad=n=>n<10?'0'+n:''+n;
  const WK_EN=['SUNDAY','MONDAY','TUESDAY','WEDNESDAY','THURSDAY','FRIDAY','SATURDAY'];
  const MON_FULL=['JANUARY','FEBRUARY','MARCH','APRIL','MAY','JUNE','JULY','AUGUST','SEPTEMBER','OCTOBER','NOVEMBER','DECEMBER'];
  const MON_ABBR=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  let timer=null, lastKey='', off=false;
  const render=()=>{
    if(off) return;
    const now=new Date(), h=now.getHours(), m=now.getMinutes(), d=now.getDate();
    const key=d+'|'+h+'|'+m;
    if(key===lastKey) return;
    lastKey=key;
    const hm=h+':'+pad(m);       // Time and Date：照插件 "%#H:%M"：小时不补零、分钟两位
    if(elHM.textContent!==hm) elHM.textContent=hm;
    if(elDay && elDay.textContent!==pad(d)) elDay.textContent=pad(d);
    if(elMon && elMon.textContent!==MON_FULL[now.getMonth()]) elMon.textContent=MON_FULL[now.getMonth()];
    if(elWeek && elWeek.textContent!==WK_EN[now.getDay()]) elWeek.textContent=WK_EN[now.getDay()];
    const wt=pad(h)+"'"+(m<10?'0'+m:''+m);   // Real'sWave：照插件 "%H'%M"
    if(elWTime && elWTime.textContent!==wt) elWTime.textContent=wt;
    const wd=MON_ABBR[now.getMonth()]+'.'+pad(d);   // Real'sWave：照插件 "%b.%d"
    if(elWDate && elWDate.textContent!==wd) elWDate.textContent=wd;
  };
  const stop=()=>{ if(timer){ clearInterval(timer); timer=null; } };
  // 隐藏：停表 + 整块 display:none（只在本次会话生效，不写 localStorage：刷新/重启启动器后时钟照常显示，不会“什么都没有”）
  const hide=()=>{
    if(off) return;
    off=true; stop();
    root.classList.add('is-off');
    if(wave) wave.classList.add('is-off');
    if(restoreBtn) restoreBtn.hidden=false;
    try{ localStorage.removeItem('ssClockOff'); }catch(e){}
  };
  // 恢复：重建定时器、立即补一次渲染
  const show=()=>{
    if(!off && !root.classList.contains('is-off')) return;
    off=false;
    root.classList.remove('is-off');
    if(wave) wave.classList.remove('is-off');
    if(restoreBtn) restoreBtn.hidden=true;
    lastKey='';
    render();
    if(!timer) timer=setInterval(render, 1000);
  };
  // ---- 拖动 / 位置记忆（ssClockPosV1 = {top:{left,top}, wave:{left,top}}）----
  const POS_KEY='ssClockPosV1';
  const readPos=()=>{ try{ return JSON.parse(localStorage.getItem(POS_KEY)||'{}')||{}; }catch(e){ return {}; } };
  const applyPos=(box, pos)=>{
    if(!box || !pos || typeof pos.left!=='number' || typeof pos.top!=='number') return;
    box.style.right='auto';
    box.style.left=pos.left+'px';
    box.style.top=pos.top+'px';
  };
  const savePos=(box, key)=>{
    if(!box) return;
    const r=box.getBoundingClientRect();
    const obj=readPos(); obj[key]={left:Math.round(r.left), top:Math.round(r.top)};
    try{ localStorage.setItem(POS_KEY, JSON.stringify(obj)); }catch(e){}
  };
  const resetPos=()=>{
    try{ localStorage.removeItem(POS_KEY); }catch(e){}
    [root, wave].forEach(b=>{ if(b){ b.style.left=''; b.style.top=''; b.style.right=''; } });
  };
  const DRAG_TARGETS='.hc-day-num,.hc-month,.hc-week,.hc-time,.hc-rule,.hw-time,.hw-date';
  const makeDrag=(box, key)=>{
    if(!box) return;
    let pid=null, sx=0, sy=0, ox=0, oy=0, moved=false;
    box.addEventListener('pointerdown', e=>{
      if(e.button!==0 || !e.target || !e.target.closest || !e.target.closest(DRAG_TARGETS)) return;
      pid=e.pointerId; moved=false; sx=e.clientX; sy=e.clientY;
      const r=box.getBoundingClientRect(); ox=r.left; oy=r.top;
      try{ box.setPointerCapture(pid); }catch(_){}
    });
    box.addEventListener('pointermove', e=>{
      if(pid===null || e.pointerId!==pid) return;
      const dx=e.clientX-sx, dy=e.clientY-sy;
      if(!moved && Math.abs(dx)+Math.abs(dy)<4) return;   // 4px 以内算点击
      moved=true;
      box.style.right='auto';
      box.style.left=Math.round(ox+dx)+'px';
      box.style.top=Math.round(oy+dy)+'px';
    });
    box.addEventListener('pointerup', e=>{
      if(pid===null || e.pointerId!==pid) return;
      pid=null;
      try{ box.releasePointerCapture(e.pointerId); }catch(_){}
      if(moved){ savePos(box, key); } else { hide(); }
      moved=false;
    });
    box.addEventListener('pointercancel', e=>{ if(pid!==null && e.pointerId===pid){ pid=null; moved=false; } });
    box.addEventListener('contextmenu', e=>{ e.preventDefault(); e.stopPropagation(); resetPos(); });
  };
  const savedPos=readPos();
  applyPos(root, savedPos.top); applyPos(wave, savedPos.wave);
  makeDrag(root, 'top'); makeDrag(wave, 'wave');
  if(restoreBtn) restoreBtn.addEventListener('click', e=>{ e.stopPropagation(); show(); });
  try{ localStorage.removeItem('ssClockOff'); }catch(e){}   // 清掉旧版遗留的隐藏状态
  render(); timer=setInterval(render, 1000);
}
