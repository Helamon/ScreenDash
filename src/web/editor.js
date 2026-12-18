import { mountStudio } from './studio.js';
import {
  PAGE_MIN, PAGE_MAX, WIDGET_MIN, clamp, clampPageSize, snapValue, computeScale,
  clampBoxToPage, axisFromDelta, applyDrag, hitHandle, resizeBox, hitTestWidgets,
  centerPlacement, normalizeZ, nextZ, reorderWidget, createHistory, splitColor,
  joinColor, formatBindingValue, describeWidget, sizeText, screenMatches, confirmedDelivery,
} from './geom.js';
const API = Object.freeze({
  bootstrap: '/api/bootstrap', data: '/api/data', preview: '/api/preview',
  save: '/api/save', pages: '/api/pages', upload: '/api/upload',
  reload: '/api/reload', status: '/api/status',
  exportConfig: '/api/export', importConfig: '/api/import',
});
const GRID_SIZE = 4;
const PREVIEW_INTERVAL = 400;
const DATA_INTERVAL = 2000;
const STATUS_INTERVAL = 2500;
const $ = (id) => document.getElementById(id);
const els = {
  pageSelect: $('page-select'), newPage: $('btn-new-page'), newMenu: $('new-page-menu'),
  duplicatePage: $('btn-duplicate-page'), deletePage: $('btn-delete-page'),
  dirtyBadge: $('dirty-badge'),
  liveToggle: $('live-toggle'), zoomSelect: $('zoom-select'), save: $('btn-save'), push: $('btn-push'),
  library: $('widget-library'), layers: $('layer-list'), layerCount: $('layer-count'),
  pageProps: $('page-props'), widgetProps: $('widget-props'), snap: $('snap-toggle'),
  canvasScroll: $('canvas-scroll'), stageOuter: $('stage-outer'), stageWrap: $('stage-wrap'), stage: $('stage'),
  preview: $('preview-canvas'), overlay: $('overlay-canvas'),
  sizeBadge: $('size-badge'), pushStatus: $('push-status'), pushDot: $('push-dot'), pushText: $('push-text'),
  screensStatus: $('screens-status'), fatal: $('fatal-overlay'), fatalMessage: $('fatal-message'),
  retry: $('btn-retry'), toastHost: $('toast-host'),
  settings: $('btn-settings'), theme: $('btn-theme'), settingsModal: $('settings-modal'), settingsClose: $('btn-settings-close'),
  autostartToggle: $('autostart-toggle'), autostartLabel: $('autostart-label'),
  autostartHint: $('autostart-hint'), desktopHint: $('desktop-hint'), aboutLine: $('about-line'),
  adminRow: $('admin-row'), adminHint: $('admin-hint'), asAdmin: $('btn-as-admin'),
  pathPages: $('path-pages'), pathAssets: $('path-assets'), pathLog: $('path-log'),
  openPages: $('btn-open-pages'), openAssets: $('btn-open-assets'), openLog: $('btn-open-log'),
  btnSelfcheck: $('btn-selfcheck'), selfcheckResult: $('selfcheck-result'), selfcheckHint: $('selfcheck-hint'),
  installDriver: $('btn-install-driver'),
  uploadBg: $('btn-upload-bg'), rotate: $('btn-rotate'), rotateLabel: $('rotate-label'),
  saveTemplate: $('btn-save-template'),
  exportConfig: $('btn-export-config'), importConfig: $('btn-import-config'),
  importConfigFile: $('import-config-file'),
  tray: $('autostart-tray'),
  reconnect: $('btn-reconnect'), scanScreen: $('btn-scan-screen'),
  // 抽屉折叠按钮
  leftDrawerToggle: $('left-drawer-toggle'),
  rightDrawerToggle: $('right-drawer-toggle'),
  leftPanel: $('left-panel'),
  rightPanel: $('right-panel'),
  workspace: $('workspace'),
  // 浮动快捷操作条
  quickActionBar: $('quick-action-bar'),
};
const ctx = els.preview.getContext('2d', { alpha: false });
const overlayCtx = els.overlay.getContext('2d');
const state = {
  boot: null, schema: null, pages: [], page: null, selectedId: null,
  data: {}, status: null, dirty: false, history: createHistory(120),
  previewTimer: 0, previewInterval: 0, dataTimer: 0, statusTimer: 0, previewAbort: null,
  previewObjectUrl: null, previewImage: null, previewRevision: 0, renderScale: 1, dpr: 1,
  renderRevision: 0, drag: null, scale: 1, zoomMode: 'fit',
  colorDrafts: new WeakMap(), saving: false,
  bindUpdaters: [], previewErrorShown: false, templates: [],
  unpushed: false, dragging: false, mounted: false,
};
function clone(value) {
  return value == null ? value : JSON.parse(JSON.stringify(value));
}
function pageSnapshot() { return clone(state.page); }
function currentWidget() {
  return state.page && state.page.widgets.find((widget) => widget.id === state.selectedId) || null;
}
function visibleText(node, text) { node.textContent = text == null ? '' : String(text); }
/* 新建菜单里的「我的模板」：模板库由页面存储维护，保存后即时刷新 */
function renderNewMenu() {
  const host = $('tpl-menu-items');
  if (!host) return;
  host.replaceChildren();
  const list = state.templates || [];
  if (!list.length) return;
  host.append(element('div', 'menu-label', '我的模板'));
  for (const t of list) {
    const b = element('button', 'menu-item');
    b.dataset.template = `tpl:${t.id}`;
    b.dataset.name = t.name;
    b.append(element('span', '', t.name), element('span', 'menu-hint', `${t.width} × ${t.height}`));
    host.append(b);
  }
}
function saveCurrentAsTemplate() {
  const page = state.page;
  if (!page) return;
  const raw = window.prompt('给模板起个名字（留空就用页面名）', page.name);
  if (raw === null) return;
  pageAction('save-template', { id: page.id, page: clone(page), name: String(raw).trim() || page.name });
}
function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
function toast(message, kind = '') {
  const item = element('div', `toast${kind ? ` ${kind}` : ''}`, message);
  const dialog = [...document.querySelectorAll('dialog[open]')].at(-1);
  const host = dialog || (document.body.classList.contains('in-studio') ? document.body : $('view-controls'));
  if (els.toastHost.parentNode !== host) {
    els.toastHost.replaceChildren();
    host.append(els.toastHost);
  }
  // One transient notice per severity, even for repeated saves and scans.
  els.toastHost.querySelector(kind === 'error' ? '.toast.error' : '.toast:not(.error)')?.remove();
  els.toastHost.append(item);
  window.setTimeout(() => item.remove(), kind === 'error' ? 6200 : 2600);
}
function setBusy(button, busy, label) {
  if (!button) return;
  button.disabled = Boolean(busy);
  if (label) button.textContent = label;
}
async function request(url, options = {}) {
  // 统一带上自定义头：后端据此拒绝「本机任意网页」发起的写请求
  // （跨站带自定义头会触发 CORS 预检，而服务端不响应预检，浏览器会直接拦下）。
  const headers = { 'X-ScreenDash': '1', ...(options.headers || {}) };
  const response = await fetch(url, { cache: 'no-store', ...options, headers });
  if (!response.ok) {
    let reason = '';
    try { reason = (await response.json()).error || ''; } catch { /* 非 JSON 错误 */ }
    throw new Error(reason || `HTTP ${response.status} · ${url}`);
  }
  return response;
}
async function getJson(url) { return (await request(url)).json(); }
async function postJson(url, body) {
  return (await request(url, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })).json();
}
// 把底层异常翻译成用户能照做的提示：网络断 = 本地服务没起来，5xx = 服务端自己出错，
// 404 = 前后端版本对不上。其余情况保留原始信息，避免吞掉后端返回的具体原因。
function friendlyError(error) {
  const message = String((error && error.message) || error || '');
  const name = String((error && error.name) || '');
  if (name === 'AbortError') return '请求已取消';
  if (name === 'TypeError' || /Failed to fetch|NetworkError|Load failed|fetch failed/i.test(message)) {
    return '无法连接本地服务，请确认 ScreenDash 仍在运行';
  }
  const status = /HTTP\s*(\d{3})/.exec(message);
  if (status) {
    const code = Number(status[1]);
    if (code === 404) return '接口不存在，可能是版本不匹配';
    if (code >= 500) return '服务端处理失败，已保留你的修改，可稍后重试';
    if (code >= 400) return `请求被拒绝（HTTP ${code}），请检查输入后重试`;
  }
  return message || '未知错误';
}
// Keep the last unsaved local copy, never publish it on recovery.
const RECOVERY = 'screendash.recovery.v2';
let recoveryTimer = 0;
function cacheChanges() {
  clearTimeout(recoveryTimer);
  if (!state.dirty || !state.page) return;
  try {
    localStorage.setItem(RECOVERY, JSON.stringify({ at: Date.now(), page: state.page }));
  } catch { els.dirtyBadge.title = '本地恢复缓存不可用，请及时保存草稿'; }
}
function forgetChanges() {
  clearTimeout(recoveryTimer);
  try { localStorage.removeItem(RECOVERY); } catch { /* private browser */ }
}
async function recoverChanges() {
  let cached;
  try { cached = JSON.parse(localStorage.getItem(RECOVERY)); } catch { return; }
  const page = cached?.page;
  if (!page || !Array.isArray(page.widgets)) return;
  const base = state.pages.find(item => item.id === page.id);
  if (!base || JSON.stringify(base) === JSON.stringify(page)) { forgetChanges(); return; }
  if (!await sdConfirm({ title: '发现未保存的作品',
    message: `「${page.name}」 · ${new Date(cached.at).toLocaleString()}。恢复到工坊后可以撤销，不会直接覆盖磁盘或应用到屏幕。`,
    okText: '恢复到工坊', cancelText: '放弃恢复' })) { forgetChanges(); return; }
  setCurrentFromId(page.id);
  recordHistory();
  state.page = page;
  markDirty();
  renderAll();
}
function commitField() {
  const active = document.activeElement;
  if (active?.matches('#workspace input, #workspace textarea')) active.blur();
}
function syncHistory() {
  $('btn-undo').disabled = !state.history.canUndo();
  $('btn-redo').disabled = !state.history.canRedo();
}
function suspended() {
  return document.hidden || document.body.classList.contains('in-studio') || !!document.querySelector('dialog[open]');
}
function markDirty() {
  document.documentElement.dataset.unsaved = '1';
  clearTimeout(recoveryTimer);
  recoveryTimer = setTimeout(cacheChanges, 250);
  syncHistory();
  state.dirty = true;
  els.dirtyBadge.classList.remove('hidden');
  els.save.title = '有未保存的修改（Ctrl+S 保存）';
}
function clearDirty() {
  if (state.dirty) forgetChanges();
  document.documentElement.dataset.unsaved = '0';
  state.dirty = false;
  els.dirtyBadge.classList.add('hidden');
  els.save.title = '保存页面（Ctrl+S，只写配置，不上屏）';
}
function recordHistory() {
  if (!state.page) return;
  state.history.push(pageSnapshot());
}
function commitMutation({ render = true, preview = true, dirty = true } = {}) {
  state.page.widgets = normalizeZ(state.page.widgets);
  if (dirty) markDirty();
  renderAll({ preview });
}
// 属性面板内部的改动不重建面板，避免夺走输入焦点或关闭颜色选择器。
function refreshAfterWidgetEdit({ preview = true } = {}) {
  renderLayers();
  drawOverlay();
  updateStatusbar();
  if (preview) schedulePreview(120);
}
function refreshAfterPageEdit({ stage = false, preview = true } = {}) {
  renderTopbar();
  if (stage) updateStageSize();
  else drawOverlay();
  updateStatusbar();
  if (preview) schedulePreview(120);
}
function confirmDiscard(message = '') {
  commitField();
  if (!state.dirty) return true;
  return window.confirm(`${message ? `${message}\n` : ''}当前页面有未保存的修改，确定放弃这些修改吗？`);
}
/* 自绘确认框：替换会覆盖数据的操作里的原生 confirm（WebView2 里样式突兀且阻塞整页）。 */
function sdConfirm({ title, message = '', okText = '确定', cancelText = '取消', danger = false } = {}) {
  return new Promise((resolve) => {
    const mask = document.createElement('dialog');
    mask.className = 'sd-confirm';
    const card = document.createElement('div');
    card.className = 'sd-confirm-card';
    const heading = document.createElement('h3');
    heading.textContent = title;
    const text = document.createElement('p');
    text.textContent = message;
    const actions = document.createElement('div');
    actions.className = 'sd-confirm-actions';
    const cancelBtn = document.createElement('button');
    cancelBtn.className = 'sd-confirm-cancel';
    cancelBtn.textContent = cancelText;
    const okBtn = document.createElement('button');
    okBtn.className = danger ? 'sd-confirm-ok danger' : 'sd-confirm-ok';
    okBtn.textContent = okText;
    actions.append(cancelBtn, okBtn);
    card.append(heading, text, actions);
    mask.append(card);
    document.body.append(mask);
    mask.setAttribute('aria-label', title);
    mask.addEventListener('close', () => {
      if (mask.contains(els.toastHost)) document.body.append(els.toastHost);
      mask.remove();
      resolve(mask.returnValue === 'confirm');
    }, { once: true });
    mask.addEventListener('click', (event) => { if (event.target === mask) mask.close(); });
    cancelBtn.addEventListener('click', () => mask.close());
    okBtn.addEventListener('click', () => mask.close('confirm'));
    mask.showModal();
    (danger ? cancelBtn : okBtn).focus();
  });
}
function updatePageList(pages, currentId) {
  if (!Array.isArray(pages) || !pages.length) return;
  const selected = pages.find((page) => page.id === currentId) || pages.find((page) => page.id === state.page?.id) || pages[0];
  state.pages = pages;
  state.page = clone(selected);
  state.unpushed = state.boot.draftIds?.includes(selected.id);
  state.selectedId = null;
  state.history.clear();
  clearDirty();
  renderAll();
}
function setCurrentFromId(id) {
  if (state.saving) { renderTopbar(); return false; }
  const next = state.pages.find(page => page.id === id);
  if (!next) return false;
  if (next.id === state.page?.id) return true;
  if (!confirmDiscard(`切换到作品「${next.name || '未命名作品'}」。`)) {
    renderTopbar();
    return false;
  }
  state.page = clone(next);
  state.unpushed = state.boot.draftIds?.includes(next.id);
  state.selectedId = null;
  state.history.clear();
  clearDirty();
  renderAll();
  animatePageEnter();
  return true;
}
function renderAll({ preview = true } = {}) {
  if (!state.page || !state.schema) return;
  syncHistory();
  if (state.previewPageId !== state.page.id) {
    els.toastHost.replaceChildren();
    stopPreview();
    if (state.previewObjectUrl) URL.revokeObjectURL(state.previewObjectUrl);
    state.previewImage = state.previewObjectUrl = null;
    state.previewPageId = state.page.id;
    startPreview();
  }
  renderTopbar();
  renderLibrary();
  renderLayers();
  renderPageProps();
  renderWidgetProps();
  updateStageSize();
  drawOverlay();
  updateStatusbar();
  if (preview) schedulePreview(100);
}
function screenTitle(page) {
  return page.width === page.height ? '冷头屏' : '机箱屏';
}
function applyLabel() {
  return `应用到${screenTitle(state.page)}`;
}
function renderTopbar() {
  els.pageSelect.replaceChildren();
  for (const item of state.pages) {
    const page = item.id === state.page.id ? state.page : item;
    const name = page.name || '未命名作品';
    const label = name.includes(screenTitle(page)) ? name : `${name} · ${screenTitle(page)}`;
    const option = element('option', '', label);
    option.value = page.id;
    option.selected = page.id === state.page.id;
    els.pageSelect.append(option);
  }
  const dims = sizeText(state.page.width, state.page.height);
  visibleText(els.sizeBadge, `${screenTitle(state.page)} · ${dims}`);
  if (!state.saving) visibleText(els.push, applyLabel());
  els.push.title = `保存并将整份作品${applyLabel()}，离线时会在连接后生效（Ctrl+Shift+S）`;
  els.layerCount.textContent = String(state.page.widgets.length);
  els.deletePage.disabled = state.pages.length <= 1;
  updateQuickBar();
}
function visibleTextValue(node, value) { node.value = value == null ? '' : String(value); }
// 组件库图标：内联 SVG（不联网、不引外部资源）
const LIBRARY_ICONS = {
  text: '<path d="M5 7h14M12 7v10M9 17h6"/>',
  arc: '<path d="M12 4a8 8 0 1 1-6.9 4"/><path d="M12 8v4l2.5 2.5"/>',
  bar: '<rect x="4" y="10" width="16" height="5" rx="2.5"/><rect x="4" y="10" width="7" height="5" rx="2.5" fill="currentColor" stroke="none" opacity=".65"/>',
  graph: '<path d="M4 17l4.5-5 3.5 3L20 7"/><path d="M4 20h16"/>',
  image: '<rect x="4" y="5" width="16" height="14" rx="2.5"/><circle cx="9" cy="10" r="1.6"/><path d="M5 17l4.5-4 3 2.5L16 12l3 4"/>',
  gif: '<rect x="4" y="5" width="16" height="14" rx="2.5"/><path d="M9 15v-4h2.2M14 11v4"/>',
  clock: '<circle cx="12" cy="12" r="7.5"/><path d="M12 8v4.5l3 1.8"/>',
  rect: '<rect x="4" y="6" width="16" height="12" rx="3"/><path d="M8 10h8M8 14h5"/>',
  line: '<path d="M4 18h16"/><path d="M4 8h16" opacity=".35"/>',
  icon: '<path d="M12 3l7 4v5c0 4-3 7-7 9-4-2-7-5-7-9V7z"/><path d="M9.5 12l1.8 1.8L15 10"/>',
  ring: '<circle cx="12" cy="12" r="7.5"/><circle cx="12" cy="12" r="3.5"/>',
  sensorq: '<rect x="4" y="5" width="16" height="14" rx="3"/><path d="M8 9h3v6H8zM14 9h3v3h-3z"/>',
};
function widgetIcon(type) {
  const wrap = element('span', 'lib-icon');
  wrap.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">${LIBRARY_ICONS[type] || LIBRARY_ICONS.text}</svg>`;
  return wrap;
}
const LIBRARY_GROUPS = [
  { key: 'basic', label: '创作', types: ['text', 'image', 'gif', 'clock', 'rect', 'line', 'icon'] },
  { key: 'monitor', label: '硬件监控', types: ['arc', 'bar', 'graph', 'ring', 'sensorq'] },
  { key: 'decor', label: '装饰', types: [] },
];
const libraryCollapsed = new Set(['monitor']);
const shortLabel = { text: '文字', gif: '动图视频', rect: '卡片', arc: '仪表盘', bar: '进度条', graph: '曲线', sensorq: '数据组', ring: '圆环' };
function renderLibrary() {
  els.library.replaceChildren();
  const types = state.schema.widgetTypes || {};
  const entries = Object.entries(types);
  const groups = LIBRARY_GROUPS.map((group) => ({
    ...group,
    items: entries.filter(([type]) => group.types.includes(type)),
  }));
  // schema 新增的未归类类型自动归入装饰，前端仍不硬编码组件清单
  const known = new Set(LIBRARY_GROUPS.flatMap((group) => group.types));
  groups[2].items.push(...entries.filter(([type]) => !known.has(type)));
  for (const group of groups) {
    if (!group.items.length) continue;
    const collapsed = libraryCollapsed.has(group.key);
    const section = element('section', `library-group${collapsed ? ' collapsed' : ''}`);
    section.dataset.libraryGroup = group.key;
    const heading = element('button', 'library-group-title');
    heading.type = 'button';
    heading.setAttribute('aria-expanded', String(!collapsed));
    heading.dataset.libraryToggle = group.key;
    heading.append(element('span', 'library-arrow', '▾'), element('span', '', group.label),
      element('span', 'library-count', String(group.items.length)));
    const grid = element('div', 'library-grid');
    for (const [type, spec] of group.items) {
      const button = element('button', 'library-item');
      button.type = 'button';
      button.dataset.type = type;
      const title = element('strong', '', shortLabel[type] || spec.label || type);
      button.append(widgetIcon(type), title);
      button.title = `添加${type === 'gif' ? '动图 / 视频' : spec.label || type} · ${spec.size?.join(' × ') || '默认尺寸'}`;
      grid.append(button);
    }
    section.append(heading, grid);
    els.library.append(section);
  }
}
function renderLayers() {
  const scroll = els.layers.closest('.layers-section');
  const scrollTop = scroll.scrollTop;
  els.layers.replaceChildren();
  const widgets = [...state.page.widgets].sort((a, b) => b.z - a.z);
  if (!widgets.length) {
    els.layers.append(element('div', 'layer-empty', '只放背景也可以。添加文字、时钟或动图后，图层会出现在这里。'));
    return;
  }
  for (const widget of widgets) {
    const spec = state.schema.widgetTypes[widget.type] || {};
    const row = element('div', `layer-row${widget.id === state.selectedId ? ' selected' : ''}`);
    const main = element('button', 'layer-main');
    main.type = 'button';
    main.dataset.select = widget.id;
    const label = widget.type === 'gif' ? '动图 / 视频' : spec.label || widget.type;
    const description = describeWidget(widget, state.schema.bindings);
    main.title = `${label} · ${description}`;
    main.append(widgetIcon(widget.type), element('span', 'layer-name', description || label));
    row.append(main);
    const up = layerAction('↑', '上移一层', widget.id, 1);
    const down = layerAction('↓', '下移一层', widget.id, -1);
    const locked = !!widget.props.locked;
    up.disabled = locked || widget === widgets[0];
    down.disabled = locked || widget === widgets.at(-1);
    const lock = element('button', `layer-action lock${locked ? ' active' : ''}`);
    lock.dataset.lock = widget.id;
    lock.title = locked ? '解锁图层' : '锁定图层';
    lock.setAttribute('aria-pressed', String(locked));
    lock.innerHTML = `<svg viewBox="0 0 20 20" aria-hidden="true"><rect x="4" y="9" width="12" height="9" rx="2"/><path d="M6 9V6a4 4 0 0 1 8 0${locked ? 'v3' : ''}M10 13v1"/></svg>`;
    row.append(up, down, lock);
    els.layers.append(row);
  }
  scroll.scrollTop = scrollTop;
}
function layerAction(text, title, id, delta) {
  const button = element('button', 'layer-action', text);
  button.type = 'button'; button.title = title;
  button.dataset.reorder = id; button.dataset.delta = String(delta);
  return button;
}
let fieldNumber = 0;
function row(label, control, hint = '', current = '') {
  const wrapper = element('div', 'prop-row');
  const line = element('div', 'prop-label-line');
  const text = element('label', 'prop-label', label);
  line.append(text);
  const field = control.matches('input,select,textarea') ? control : control.querySelector('input,select,textarea');
  if (field) { field.id ||= `field-${++fieldNumber}`; text.htmlFor = field.id; }
  if (current) line.append(current instanceof Node ? current : element('span', 'prop-current', current));
  wrapper.append(line);
  const slot = element('div', 'prop-control');
  slot.append(control);
  wrapper.append(slot);
  if (hint) {
    // 行内 hint 改为 tooltip：挂在整行上，避免单独占行
    wrapper.classList.add('has-tooltip');
    wrapper.dataset.tooltip = hint;
    wrapper.title = hint;
  }
  return wrapper;
}
function valueInput(type, value, options = {}) {
  const input = element('input', options.className || 'prop-input');
  input.type = type;
  if (type === 'number') {
    if (options.min !== undefined) input.min = options.min;
    if (options.max !== undefined) input.max = options.max;
    if (options.step !== undefined) input.step = options.step;
  }
  if (options.placeholder) input.placeholder = options.placeholder;
  input.value = value == null ? '' : String(value);
  return input;
}
function sliderInput(value, min, max, step = 1) {
  const input = element('input', 'prop-slider');
  input.type = 'range';
  input.min = String(min);
  input.max = String(max);
  input.step = String(step);
  input.value = String(value);
  return input;
}
/**
 * 数值控件：滑条 + 数字框并排。
 * 拖动时实时改值但不写历史（否则一次拖动塞满 60 条撤销记录），
 * 按下时记一次起点，松手即完成一次可撤销的修改。
 */
function numericField({ value, min, max, step = 1, apply }) {
  const wrap = element('div', 'slider-field');
  const range = sliderInput(value, min, max, step);
  const box = valueInput('number', value, { min, max, step, className: 'num-box' });
  const clampValue = (raw) => {
    let v = Number(raw);
    if (!Number.isFinite(v)) v = Number(value) || 0;
    if (min !== undefined) v = Math.max(min, v);
    if (max !== undefined) v = Math.min(max, v);
    if (Number(step) >= 1) v = Math.round(v);
    return v;
  };
  let dragging = false;
  range.addEventListener('pointerdown', () => { dragging = true; apply(clampValue(range.value), { begin: true }); });
  range.addEventListener('input', () => {
    const v = clampValue(range.value);
    box.value = String(v);
    apply(v, { history: !dragging });
  });
  const settle = () => { if (dragging) { dragging = false; apply(clampValue(range.value), { history: false }); } };
  range.addEventListener('pointerup', settle);
  range.addEventListener('pointercancel', settle);
  box.addEventListener('change', () => {
    const v = clampValue(box.value);
    range.value = String(v);
    box.value = String(v);
    apply(v, { history: true });
  });
  wrap.append(range, box);
  return wrap;
}
function selectInput(items, value) {
  const select = element('select', 'prop-select');
  for (const item of items) {
    const option = element('option', '', item.label ?? item.value);
    option.value = String(item.value);
    option.selected = String(item.value) === String(value);
    select.append(option);
  }
  return select;
}
function bindSelect(value, numericOnly = false) {
  const select = element('select', 'prop-select');
  const entries = Object.entries(state.schema.bindings || {});
  const groups = new Map();
  for (const [key, meta] of entries) {
    if (numericOnly && key !== value && Array.isArray(state.schema.textBindings) && state.schema.textBindings.includes(key)) continue;
    const group = meta.group || '其他';
    if (!groups.has(group)) groups.set(group, []);
    groups.get(group).push({ key, meta });
  }
  const options = [];
  const labelOf = (key) => {
    const text = formatBindingValue(key, state.data[key], state.schema.bindings);
    return text && text !== '—' ? text : '';
  };
  const optionText = (key) => {
    const meta = state.schema.bindings[key] || {};
    const live = labelOf(key);
    return `${meta.label || key}${live ? ` · ${live}` : ''}`;
  };
  for (const [groupName, values] of groups) {
    const group = document.createElement('optgroup');
    group.label = groupName;
    for (const { key, meta } of values) {
      const option = element('option', '', optionText(key));
      option.value = key;
      option.selected = key === value;
      options.push({ key, option });
      group.append(option);
    }
    select.append(group);
  }
  const current = element('span', 'prop-current');
  const refresh = () => {
    for (const { key, option } of options) option.textContent = optionText(key);
    const key = select.value;
    const meta = state.schema.bindings[key] || {};
    visibleText(current, key === 'none' ? '' : `${meta.label || key} · ${labelOf(key) || '—'}`);
  };
  select.addEventListener('change', refresh);
  refresh();
  return { select, current, refresh };
}
// 预设色板（16 个常用色，覆盖冷/暖/中性/主题色）
const PRESET_COLORS = [
  '#0B0E1A', '#141A2A', '#1C2234', '#232B42', // 深色系（背景、卡片、边框）
  '#E8EEF8', '#FFFFFF', '#8A93A8', '#6E7B96', // 浅色系（文字、次要文字、禁用）
  '#22D3EE', '#06B6D4', '#0891B2', '#0E7490', // 青色系（主题主色、CPU、网络）
  '#3B82F6', '#2563EB', '#1D4ED8', '#1E40AF', // 蓝色系（GPU、内存、链接）
  '#22C55E', '#16A34A', '#15803D', '#166534', // 绿色系（正常、低温、成功）
  '#F59E0B', '#D97706', '#B45309', '#92400E', // 橙/黄色系（警告、中温、功耗）
  '#EF4444', '#DC2626', '#B91C1C', '#991B1B', // 红色系（高温、危险、错误）
  '#A855F7', '#9333EA', '#7E22CE', '#6B21A8', // 紫色系（强调、特殊）
];
const RECENT_COLORS_KEY = 'screendash.recentColors';
function readRecentColors() {
  try {
    const raw = JSON.parse(localStorage.getItem(RECENT_COLORS_KEY) || '[]');
    return Array.isArray(raw) ? raw.filter((item) => /^#[0-9a-f]{6}$/i.test(item)).slice(0, 8) : [];
  } catch { return []; }
}
function rememberColor(hex) {
  if (!/^#[0-9a-f]{6}$/i.test(hex)) return;
  const list = [hex.toUpperCase(), ...readRecentColors().filter((item) => item.toUpperCase() !== hex.toUpperCase())].slice(0, 8);
  try { localStorage.setItem(RECENT_COLORS_KEY, JSON.stringify(list)); } catch { /* 隐私模式忽略 */ }
}
function colorEditor(value, onChange) {
  const wrapper = element('div', 'color-control');
  const { rgb, alpha } = splitColor(value);
  const colorState = { rgb, alpha };
  // 左：当前颜色按钮（点开取色面板）；右：十六进制输入
  const trigger = element('button', 'color-trigger', '', { type: 'button', title: '打开颜色面板' });
  trigger.style.setProperty('--swatch', rgb);
  trigger.setAttribute('aria-label', '当前颜色，点击选择');
  const hex = element('input', 'hex-input');
  hex.type = 'text'; hex.value = value || rgb; hex.spellcheck = false;
  hex.setAttribute('aria-label', '十六进制颜色');
  const pop = element('div', 'color-pop');
  pop.hidden = true;
  const recentBox = element('div', 'color-recent');
  const grid = element('div', 'color-swatches');
  grid.setAttribute('role', 'listbox');
  grid.setAttribute('aria-label', '预设颜色');
  const picker = element('input');
  picker.type = 'color'; picker.value = rgb; picker.title = '自定义颜色';
  const refreshRecent = () => {
    recentBox.replaceChildren();
    const recent = readRecentColors();
    if (!recent.length) { recentBox.hidden = true; return; }
    recentBox.hidden = false;
    recentBox.append(element('span', 'color-recent-label', '最近'));
    for (const color of recent) {
      const chip = element('button', 'color-swatch recent', '', { type: 'button', title: color });
      chip.style.backgroundColor = color;
      chip.addEventListener('click', () => setColor(color));
      recentBox.append(chip);
    }
  };
  const setColor = (nextRgb, { remember = true } = {}) => {
    colorState.rgb = /^#[0-9a-f]{6}$/i.test(nextRgb) ? nextRgb.toUpperCase() : colorState.rgb;
    trigger.style.setProperty('--swatch', colorState.rgb);
    picker.value = colorState.rgb;
    hex.value = joinColor(colorState.rgb, colorState.alpha);
    onChange(hex.value);
    if (remember) { rememberColor(colorState.rgb); refreshRecent(); }
  };
  for (const preset of PRESET_COLORS) {
    const swatch = element('button', 'color-swatch', '', { type: 'button', title: preset });
    swatch.style.backgroundColor = preset;
    swatch.setAttribute('role', 'option');
    swatch.addEventListener('click', () => setColor(preset));
    grid.append(swatch);
  }
  picker.addEventListener('input', () => setColor(picker.value, { remember: false }));
  picker.addEventListener('change', () => setColor(picker.value));
  hex.addEventListener('change', () => {
    const parts = splitColor(hex.value, value || '#000000');
    colorState.rgb = parts.rgb;
    colorState.alpha = parts.alpha;
    picker.value = parts.rgb;
    trigger.style.setProperty('--swatch', parts.rgb);
    const normalized = joinColor(parts.rgb, parts.alpha);
    hex.value = normalized;
    onChange(normalized);
    rememberColor(parts.rgb);
    refreshRecent();
  });
  hex.addEventListener('input', () => {
    const parts = splitColor(hex.value);
    if (/^#(?:[\da-f]{3,4}|[\da-f]{6}|[\da-f]{8})$/i.test(hex.value.trim())) {
      colorState.rgb = parts.rgb;
      colorState.alpha = parts.alpha;
      picker.value = parts.rgb;
      trigger.style.setProperty('--swatch', parts.rgb);
      onChange(joinColor(parts.rgb, parts.alpha));
    }
  });
  const closePop = () => { pop.hidden = true; };
  trigger.addEventListener('click', (event) => {
    event.stopPropagation();
    if (!pop.hidden) { closePop(); return; }
    refreshRecent();
    pop.hidden = false;
    const onDoc = (ev) => {
      if (!pop.contains(ev.target) && ev.target !== trigger) closePop();
      else if (!pop.hidden) document.addEventListener('pointerdown', onDoc, { once: true, capture: true });
    };
    document.addEventListener('pointerdown', onDoc, { once: true, capture: true });
  });
  wrapper.addEventListener('keydown', (event) => { if (event.key === 'Escape') closePop(); });
  const actions = element('div', 'color-pop-actions');
  actions.append(picker, element('span', 'color-pop-hint', '自定义…'));
  pop.append(recentBox, grid, actions);
  refreshRecent();
  wrapper.append(trigger, hex, pop);
  return wrapper;
}
function uploadButton(file, onPath) {
  const button = element('button', 'btn btn-ghost', file || '选择文件');
  button.type = 'button';
  button.title = '选择图片、动图或视频，也可以拖到这里';
  const input = element('input');
  input.type = 'file'; input.accept = '.png,.jpg,.jpeg,.bmp,.gif,.webp,.mp4,.m4v,.webm,.mov,.mkv';
  input.style.display = 'none';
  // 桌面版（pywebview 外壳）优先用系统原生对话框：用户选完由主进程直接入库，
  // 不再经过浏览器文件选择器，也不把本机路径暴露给网页。
  const nativePicker = () => (window.pywebview && window.pywebview.api
    && typeof window.pywebview.api.pick_image === 'function');
  const owner = state.page;
  const acceptPath = (path, name) => {
    if (!state.boot.assets.includes(path)) state.boot.assets.unshift(path);
    if (state.page !== owner || state.working || suspended()) { toast('素材已入库，原编辑状态已变化，未替换内容'); return; }
    onPath(path, detectBackgroundType(path) || detectBackgroundType(name));
    toast(`素材已加入草稿：${name}`);
  };
  input.addEventListener('change', async () => {
    const chosen = input.files && input.files[0];
    if (!chosen) return;
    button.disabled = true;
    const old = button.textContent;
    button.textContent = '上传中…';
    try {
      const response = await request(API.upload, {
        method: 'POST',
        headers: { 'X-Filename': encodeURIComponent(chosen.name) },
        body: chosen,
      });
      const result = await response.json();
      if (!result.ok || !result.path) throw new Error('上传接口未返回 path');
      acceptPath(result.path, chosen.name);
    } catch (error) {
      toast(`上传失败：${error.message}`, 'error');
    } finally {
      button.disabled = false;
      button.textContent = old;
      input.value = '';
    }
  });
  async function pick() {
    if (nativePicker()) {
      button.disabled = true;
      const old = button.textContent;
      button.textContent = '选择中…';
      try {
        const result = await window.pywebview.api.pick_image();
        if (result && result.path) {
          acceptPath(result.path, result.name || result.path);
          return;
        }
        if (result && result.error) toast(`导入失败：${result.error}`, 'error');
      } catch (error) {
        toast(`导入失败：${error.message}`, 'error');
      } finally {
        button.disabled = false;
        button.textContent = old;
      }
      return;
    }
    input.click();
  }
  button.addEventListener('click', pick);
  // 支持把图片直接拖到按钮上
  button.addEventListener('dragover', (event) => { event.preventDefault(); button.classList.add('drop-hover'); });
  button.addEventListener('dragleave', () => button.classList.remove('drop-hover'));
  button.addEventListener('drop', async (event) => {
    event.preventDefault();
    button.classList.remove('drop-hover');
    const file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
    if (!file) return;
    input.files = event.dataTransfer.files;
    input.dispatchEvent(new Event('change'));
  });
  return { button, input };
}
function addPageField(form, label, key, value, onChange, options = {}) {
  const control = valueInput(options.type || 'text', value, options);
  control.dataset.pageField = key;
  control.addEventListener('change', () => {
    const next = options.type === 'number' ? Number(control.value) : control.value;
    const applied = onChange(next);
    if (options.type === 'number' && applied !== undefined && Number.isFinite(applied)) control.value = String(applied);
  });
  form.append(row(label, control, options.hint || ''));
  return control;
}
// 填充方式：value 仍是英文（后端 FIT_MODES 不变），显示中文化
const FIT_LABELS = { contain: '完整', cover: '铺满', stretch: '拉伸', center: '居中', tile: '平铺', left:'靠左', right:'靠右', top:'顶部', middle:'居中', bottom:'底部', horizontal:'横向', vertical:'纵向' };
function fitLabel(value) {
  return FIT_LABELS[value] || value;
}
function fitSelect(value, onChange) {
  const modes = (state.schema && state.schema.fitModes) || ['contain', 'cover', 'stretch', 'tile'];
  const options = modes.map((v) => ({ value: v, label: fitLabel(v) }));
  const select = selectInput(options, value);
  select.addEventListener('change', () => onChange(select.value));
  return select;
}
function propSection(kind, icon, title, children) {
  const section = element('section', `prop-section prop-section-${kind}`);
  const head = element('div', 'prop-section-title');
  head.append(element('span', 'prop-section-icon', icon), element('span', '', title));
  const body = element('div', 'prop-section-body');
  for (const child of children) if (child) body.append(child);
  section.append(head, body);
  return section;
}
function renderPageProps() {
  const page = state.page;
  const schema = state.schema;
  const bg = page.background || (page.background = clone(schema.backgroundDefault || {}));
  const target = page.target || (page.target = clone(schema.targetDefault || {}));
  // 后端 TARGET_DEFAULT 已锁死 color/fps/brightness/contrast，前端不再渲染这些控件
  const form = element('div', 'page-props-form');
  // 1. 目标屏幕
  const screenOptions = [{ value: '', label: `${screenTitle(page)} · 自动匹配` }, ...(state.boot.screens || [])
    .filter(s => s.serial && screenMatches({ ...page, target: {} }, s))
    .map(s => ({ value: s.serial, label: `${screenLabel(s)} · ${s.serial}` }))];
  if (target.serial && !screenOptions.some(s => s.value === target.serial)) {
    const model = SCREEN_MODEL_LABELS[target.serial.replace(/^model:/, '')];
    screenOptions.push({ value: target.serial, label: model ? `${model} · 按型号` : `离线或不匹配 · ${target.serial}` });
  }
  const screen = selectInput(screenOptions, target.serial);
  screen.addEventListener('change', () => {
    mutatePage(() => { target.serial = screen.value; delete target.index; }, { render: false });
  });
  const devices = state.boot.screens || [];
  const deviceHint = devices.length
    ? `已连接 ${devices.length} 块：${devices.map((d) => `${screenNameWithModel(d)}${d.serial ? ` · ${d.serial}` : ''}`).join('，')}`
    : '当前可以离线创作。检查 USB 和供电，关闭其他占用设备的软件，再到设置中扫描。';
  const screenRow = row('目标屏幕', screen, deviceHint);
  screenRow.classList.toggle('warn', !devices.length);
  form.append(screenRow);
  // 2. 页面方案名称：复用页面重命名逻辑，修改后顶栏下拉同步更新
  const pageNameInput = addPageField(form, '作品名称', 'name', page.name,
    (value) => renameCurrentPage(value, pageNameInput), {
      placeholder: '未命名页面',
      hint: '修改后同步更新顶栏「页面切换」下拉；留空时使用「未命名页面」',
    });
  pageNameInput.maxLength = 40;
  pageNameInput.autocomplete = 'off';
  pageNameInput.spellcheck = false;
  pageNameInput.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') { event.preventDefault(); pageNameInput.blur(); }
  });
  // 3. 屏幕旋转
  const rotate = selectInput([0, 90, 180, 270].map((v) => ({ value: v, label: `${v}°` })), target.rotate);
  rotate.addEventListener('change', () => mutatePage(() => { target.rotate = Number(rotate.value); }, { render: false }));
  // 4. 填充方式
  const fit = fitSelect(bg.fit, (value) => mutatePage(() => { bg.fit = value; }, { render: false }));
  form.append(row('输出方向', rotate, '仅影响屏幕输出，不旋转编辑画布。可用沉浸预览查看效果。'));
  const media = ['图片', '动图', '视频'].includes(bg.type);
  const source = selectInput([...(media ? [{ value:bg.type, label:`${bg.type} · 当前素材` }] : []),
    {value:'纯色',label:'纯色'}, {value:'渐变',label:'渐变'}, {value:'pick',label:'选择素材…'}], bg.type);
  source.addEventListener('change', () => {
    const next = source.value;
    if (next === 'pick') { source.value = bg.type; $('open-media').click(); return; }
    if (next !== bg.type) mutatePage(() => Object.assign(bg, { type:next, path:'', playlist:[] }));
  });
  form.append(row('背景', source, '切换纯色或渐变会移除这幅作品的播放列表，素材库不变，可撤销。'));
  if (media) form.append(row('背景填充', fit));
  else for (const key of bg.type === '渐变' ? ['color','color2'] : ['color']) {
    form.append(row(key === 'color2' ? '底部颜色' : bg.type === '渐变' ? '顶部颜色' : '底色',
      colorEditor(bg[key], color => mutatePage(() => { bg[key] = color; }, { render:false }))));
  }
  els.pageProps.replaceChildren(form);
}
// 上传文件后根据扩展名自动设置背景类型
function detectBackgroundType(filename) {
  const ext = filename.split('.').pop().toLowerCase();
  if (['mp4', 'm4v', 'webm', 'mov', 'mkv'].includes(ext)) return '视频';
  if (['gif', 'apng'].includes(ext)) return '动图';
  if (['png', 'jpg', 'jpeg', 'webp', 'bmp'].includes(ext)) return '图片';
  return null;
}
// 组件字段分区：动画/进度类键归「动画」，bind 归「数据绑定」，其余归「外观」
const ANIM_FIELD_KEYS = new Set(['max', 'start_angle', 'sweep', 'points', 'auto_scale', 'speed', 'gap', 'width', 'vertical', 'round_cap']);
function fieldSection(field) {
  if (field.type === 'bind') return 'data';
  if (ANIM_FIELD_KEYS.has(field.key)) return 'anim';
  return 'style';
}
const rangesByBinding = { 'cpu.freq':6500, 'gpu.clock':3500, 'cpu.power':350, 'gpu.power':600,
  'gpu.mem_used':24576, 'gpu.mem_total':24576, 'ram.used':64, 'ram.total':64, 'fps':60 };
const dateFormats = { time:'%H:%M', date:'%m/%d' };
function changeBinding(widget, key, next) {
  mutateWidget(widget.id, ({props:p,type}) => {
    const old = p[key], prev = state.schema.bindings[old], meta = state.schema.bindings[next];
    p[key] = next;
    if (key !== 'bind' || old === next || !meta) return;
    if (type === 'text' || type === 'sensorq') {
      if (!p.unit || p.unit.trim() === prev?.unit || (prev?.unit === '℃' && p.unit.trim() === '°C'))
        p.unit = meta.unit === '℃' ? '°C' : meta.unit || '';
      if (type === 'sensorq' && p.title === prev?.label) p.title = meta.label;
      if (dateFormats[next]) p.format = dateFormats[next];
      else if (dateFormats[old] || p.format?.includes('%') && !p.format.includes('{')) p.format = '{:.0f}';
    }
    if (['bar','graph','arc'].includes(type) && p.max === (rangesByBinding[old] || 100))
      p.max = rangesByBinding[next] || 100;
  }, {render:false});
  renderWidgetProps();
}
function renderWidgetProps() {
  state.bindUpdaters = [];
  const widget = currentWidget();
  if (state.inspectedId !== widget?.id) {
    state.inspectedId = widget?.id;
    els.rightPanel.scrollTop = 0;
    const pageSection = els.pageProps.closest('.panel-section');
    if (widget) {
      if (!pageSection.classList.contains('panel-collapsed')) {
        setPanelCollapsed(pageSection, true, { persist: false });
        pageSection.dataset.autoFold = '1';
      }
    } else if (pageSection.dataset.autoFold) {
      setPanelCollapsed(pageSection, false, { persist: false });
      delete pageSection.dataset.autoFold;
    }
  }
  els.widgetProps.replaceChildren();
  $('inspector-title').textContent = widget ? `图层 · ${state.schema.widgetTypes[widget.type]?.label || widget.type}` : '图层属性';
  if (widget?.props.locked) {
    const unlock = element('button', 'btn', '解锁图层');
    unlock.addEventListener('click', () => toggleLock(widget.id));
    els.widgetProps.append(element('p', 'prop-empty', '图层已锁定，画布点击将穿透到下层。'), unlock);
    return;
  }
  if (!widget) {
    els.widgetProps.append(element('div', 'prop-empty', '选择画布或图层中的组件以编辑属性。'));
    return;
  }
  const spec = state.schema.widgetTypes[widget.type];
  const form = document.createElement('div');
  const dimensions = element('div', 'dimension-grid');
  // 改一个数值可能让 clampBoxToPage 顺手改掉别的（例如把高度改大后 Y 会被收回页面内），
  // 所以每次改动后把四个输入框一起同步，避免面板显示内部已经不再成立的值。
  const syncDimensionInputs = () => {
    const boxes = dimensions.querySelectorAll('input');
    ['x', 'y', 'w', 'h'].forEach((k, i) => { if (boxes[i]) boxes[i].value = String(widget[k]); });
  };
  for (const key of ['x', 'y', 'w', 'h']) {
    const input = valueInput('number', widget[key], { min: key === 'w' || key === 'h' ? WIDGET_MIN : 0, step: 1 });
    input.addEventListener('change', () => {
      const value = Number(input.value);
      if (!Number.isFinite(value)) { input.value = String(widget[key]); return; }
      mutateWidget(widget.id, () => {
        widget[key] = key === 'w' || key === 'h' ? clamp(value, WIDGET_MIN, key === 'w' ? state.page.width : state.page.height) : value;
        Object.assign(widget, clampBoxToPage(widget, state.page.width, state.page.height));
        syncDimensionInputs();
      }, { render: false });
    });
    const cell = element('div', 'prop-row');
    cell.append(element('label', 'prop-label', ({ x: 'X 坐标', y: 'Y 坐标', w: '宽度', h: '高度' })[key]), input);
    dimensions.append(cell);
  }
  // 组件自转：只把内容转向，不改变盒子尺寸/位置（渲染端先转透明层再等比贴回）
  const rotation = selectInput([0, 90, 180, 270].map((v) => ({ value: v, label: `${v}°` })),
    Number(widget.props.rotation || 0));
  rotation.addEventListener('change', () => {
    mutateWidget(widget.id, () => { widget.props.rotation = Number(rotation.value); }, { render: false });
  });
  // ---- 布局区：X/Y/宽/高 + 内容旋转
  const layoutRows = [dimensions, row('内容旋转', rotation, '文字/图标整体转向，盒子尺寸与位置不变')];
  const sections = { data: [], style: [], anim: [] };
  for (let field of (spec && spec.fields) || []) {
    const key = field.key;
    if (widget.type === 'text') {
      const bind = widget.props.bind || 'none';
      if (key === 'text' && bind !== 'none') continue;
      if (['none','weekday','uptime','gpu.name','screen.name'].includes(bind) && ['format','unit','color_mode'].includes(key)) continue;
      if (dateFormats[bind]) {
        if (['unit','color_mode'].includes(key)) continue;
        if (key === 'format') field = {...field, label:bind === 'time' ? '时间格式' : '日期格式', hint:`例如 ${dateFormats[bind]}`};
      }
    }
    let currentValue = widget.props[key] ?? field.default ?? '';
    if (key === 'format' && dateFormats[widget.props.bind] && String(currentValue).includes('{')) currentValue = dateFormats[widget.props.bind];
    const onChange = (next) => mutateWidget(widget.id, () => { widget.props[key] = next; }, { render: false });
    let control;
    let current = '';
    switch (field.type) {
      case 'text':
        control = valueInput('text', currentValue);
        let started = false;
        control.addEventListener('input', () => {
          mutateWidget(widget.id, item => { item.props[key] = control.value; }, { render: false, history: !started });
          started = true;
        });
        control.addEventListener('blur', () => { started = false; });
        break;
      case 'int':
      case 'float':
      case 'percent': {
        const min = field.min ?? (['max', 'speed'].includes(key) ? 0.1 : 0);
        const max = field.max ?? (key === 'max' ? Math.max(Number(currentValue) || 0, 1000, 2 * (rangesByBinding[widget.props.bind] || 100)) : key === 'speed' ? Math.max(Number(currentValue) || 0, 4) : field.type === 'percent' ? 100 : 1000);
        const step = field.type === 'int' ? 1 : 0.1;
        const apply = (value, { begin = false, history = false } = {}) => {
          if (begin) recordHistory();
          mutateWidget(widget.id, (item) => { item.props[key] = value; }, { render: false, history });
        };
        control = numericField({
          value: currentValue, min, max, step, apply,
        });
        break;
      }
      case 'bool': {
        control = element('label', 'bool-control');
        const input = element('input'); input.type = 'checkbox'; input.checked = Boolean(currentValue);
        input.addEventListener('change', () => onChange(input.checked));
        control.append(input);
        break;
      }
      case 'color':
        control = colorEditor(currentValue, onChange);
        break;
      case 'enum':
        // 填充方式等枚举值仍是英文（后端 FIT_MODES 不变），仅显示层中文化
        control = selectInput((field.options || []).map((v) => ({ value: v, label: fitLabel(v) })), currentValue);
        control.addEventListener('change', () => onChange(control.value));
        break;
      case 'bind': {
        const binding = bindSelect(currentValue, widget.type !== 'text');
        control = binding.select; current = binding.current;
        state.bindUpdaters.push(binding.refresh);
        control.addEventListener('change', () => changeBinding(widget, key, control.value));
        break;
      }
      case 'path': {
        const input = valueInput('text', currentValue, { placeholder: 'assets/xxx.png' });
        const setPath = value => {
          input.value = value;
          if (widget.type === 'image' && ['视频','动图'].includes(detectBackgroundType(value))) {
            mutateWidget(widget.id, item => {
              item.type = 'gif'; item.props.path = value; item.props.speed = 1;
              if (item.props.fit === 'tile') item.props.fit = 'contain';
            });
          } else onChange(value);
        };
        input.addEventListener('change', () => setPath(input.value));
        const upload = uploadButton(null, setPath);
        control = element('div', 'path-control');
        control.append(input, upload.button, upload.input);
        break;
      }
      default:
        control = valueInput('text', currentValue);
        control.addEventListener('change', () => onChange(control.value));
    }
    sections[fieldSection(field)].push(row(field.label || key, control, field.hint || '', current));
  }
  if (sections.data.length) form.append(propSection('data', '⛁', '数据绑定', sections.data));
  if (sections.style.length) form.append(propSection('style', '◐', '外观', sections.style));
  if (sections.anim.length) form.append(propSection('anim', '◔', '动画', sections.anim));
  form.append(propSection('layout', '◫', '布局', layoutRows));
  els.widgetProps.append(form);
}
function mutatePage(change, { render = true, preview = true, stage = false, history = true } = {}) {
  if (!state.page) return;
  if (history) recordHistory();
  change();
  markDirty();
  if (render) renderAll({ preview });
  else refreshAfterPageEdit({ stage, preview });
}
function mutateWidget(id, change, { render = true, preview = true, history = true } = {}) {
  const widget = state.page.widgets.find((item) => item.id === id);
  if (!widget || widget.props.locked) return;
  if (history) recordHistory();
  change(widget);
  markDirty();
  if (render) renderAll({ preview });
  else refreshAfterWidgetEdit({ preview });
}
function clampWidgetsToPage(page) {
  page.widgets = page.widgets.map((widget) => ({ ...widget, ...clampBoxToPage(widget, page.width, page.height) }));
}
function addWidget(type) {
  const spec = state.schema.widgetTypes[type];
  if (!spec) return;
  recordHistory();
  const [w, h] = spec.size || [100, 40];
  const box = centerPlacement(state.page.width, state.page.height, w, h);
  const props = {};
  for (const field of spec.fields || []) props[field.key] = clone(field.default);
  if (type === 'text') props.bind = 'none';
  const widget = {
    id: `w${globalThis.crypto?.randomUUID?.().replaceAll('-', '').slice(0, 8) || Math.random().toString(16).slice(2, 10)}`,
    type, ...box, z: nextZ(state.page.widgets), props,
  };
  state.page.widgets.push(widget);
  state.selectedId = widget.id;
  commitMutation();
}
function cloneWidget(id = state.selectedId) {
  const original = state.page.widgets.find((item) => item.id === id);
  if (!original || original.props.locked) return;
  recordHistory();
  const copy = clone(original);
  copy.id = `w${globalThis.crypto?.randomUUID?.().replaceAll('-', '').slice(0, 8) || Math.random().toString(16).slice(2, 10)}`;
  copy.x = clamp(copy.x + GRID_SIZE, 0, state.page.width - copy.w);
  copy.y = clamp(copy.y + GRID_SIZE, 0, state.page.height - copy.h);
  copy.z = nextZ(state.page.widgets);
  state.page.widgets.push(copy);
  state.selectedId = copy.id;
  commitMutation();
}
function deleteWidget(id = state.selectedId) {
  if (!state.page.widgets.some(item => item.id === id && !item.props.locked)) return;
  recordHistory();
  state.page.widgets = state.page.widgets.filter((item) => item.id !== id);
  state.selectedId = null;
  commitMutation();
}
function reorderLayer(id, delta) {
  if (state.page.widgets.find(item => item.id === id)?.props.locked) return;
  const result = reorderWidget(state.page.widgets, id, delta);
  if (!result.moved) return;
  recordHistory();
  state.page.widgets = result.widgets;
  commitMutation();
}
function toggleLock(id) {
  const widget = state.page.widgets.find(item => item.id === id);
  if (!widget) return;
  mutatePage(() => { widget.props.locked = !widget.props.locked; }, { preview: false });
}
function selectWidget(id) {
  if (state.selectedId === id) return;
  state.selectedId = id;
  renderLayers(); renderWidgetProps(); drawOverlay(); updateStatusbar();
  updateQuickActionBar();
  if (id) els.layers.querySelector('.selected')?.scrollIntoView({ block: 'nearest' });
}
function undo() {
  const prior = state.history.undo(pageSnapshot());
  if (!prior) return;
  state.page = prior;
  if (!state.page.widgets.some((item) => item.id === state.selectedId)) state.selectedId = null;
  markDirty(); renderAll();
}
function redo() {
  const next = state.history.redo(pageSnapshot());
  if (!next) return;
  state.page = next;
  if (!state.page.widgets.some((item) => item.id === state.selectedId)) state.selectedId = null;
  markDirty(); renderAll();
}
function getCanvasPoint(event) {
  const rect = els.overlay.getBoundingClientRect();
  return { x: (event.clientX - rect.left) / state.scale, y: (event.clientY - rect.top) / state.scale };
}
function refreshScale() {
  if (!state.page) return;
  const cs = getComputedStyle(els.canvasScroll);
  const padX = parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight);
  const padY = parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom);
  const availW = Math.max(1, els.canvasScroll.clientWidth - padX - 24);
  const availH = Math.max(1, els.canvasScroll.clientHeight - padY - 36);
  const fit = computeScale(availW, availH, state.page.width, state.page.height, 0.1, 1);
  const requested = state.zoomMode === 'fit' ? fit : Number(state.zoomMode);
  state.scale = clamp(requested || fit, 0.1, 2);
  els.stage.style.width = `${Math.round(state.page.width * state.scale)}px`;
  els.stage.style.height = `${Math.round(state.page.height * state.scale)}px`;
  // 位图按「显示倍率 × 设备像素比」分配，否则在 125%/150% 缩放的 Windows 上
  // CSS 会再上采样一次，文字边缘就糊了；后端同步用超采样倍率渲染。
  const dpr = Math.min(3, Math.max(1, window.devicePixelRatio || 1));
  state.dpr = dpr;
  state.renderScale = clamp(Math.ceil(state.scale * dpr), 1, 2);
  els.preview.width = Math.max(1, Math.round(state.page.width * state.scale * dpr));
  els.preview.height = Math.max(1, Math.round(state.page.height * state.scale * dpr));
  els.overlay.width = els.preview.width;
  els.overlay.height = els.preview.height;
  els.overlay.style.width = '100%';
  els.overlay.style.height = '100%';
  if (overlayCtx) overlayCtx.setTransform(state.scale * dpr, 0, 0, state.scale * dpr, 0, 0);
  els.zoomSelect.options[0].textContent = state.zoomMode === 'fit' ? `适应 ${Math.round(fit * 100)}%` : '适应';
  if (els.zoomSelect.value !== (state.zoomMode === 'fit' ? 'fit' : String(state.zoomMode))) {
    els.zoomSelect.value = state.zoomMode === 'fit' ? 'fit' : String(state.zoomMode);
  }
  drawPreview(); drawOverlay();
}
function updateStageSize() { refreshScale(); }
function drawPreview() {
  if (!state.page || !ctx) return;
  if (state.previewImage) {
    ctx.clearRect(0, 0, els.preview.width, els.preview.height);
    ctx.drawImage(state.previewImage, 0, 0, els.preview.width, els.preview.height);
    return;
  }
  const bg = state.page.background || {};
  const gradient = ctx.createLinearGradient(0, 0, 0, els.preview.height || 1);
  gradient.addColorStop(0, bg.color || '#0B0E1A');
  gradient.addColorStop(1, bg.color2 || bg.color || '#04060E');
  ctx.fillStyle = bg.type === '纯色' ? (bg.color || '#0B0E1A') : gradient;
  ctx.fillRect(0, 0, els.preview.width, els.preview.height);
  ctx.fillStyle = 'rgba(138,147,168,.8)';
  ctx.font = `${Math.max(12, Math.round(state.page.width * .04))}px sans-serif`;
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillText('正在加载渲染预览…', els.preview.width / 2, els.preview.height / 2);
}
function drawOverlay() {
  if (!state.page || !overlayCtx) return;
  const k = state.scale * (state.dpr || 1);
  overlayCtx.setTransform(k, 0, 0, k, 0, 0);
  overlayCtx.clearRect(0, 0, els.overlay.width / k, els.overlay.height / k);
  const selected = currentWidget();
  if (!selected) return;
  const line = 2 / state.scale;
  overlayCtx.save();
  overlayCtx.strokeStyle = selected.props.locked ? '#9aa3ae' : '#66e2c2';
  overlayCtx.lineWidth = line;
  overlayCtx.strokeRect(selected.x + line / 2, selected.y + line / 2, Math.max(0, selected.w - line), Math.max(0, selected.h - line));
  if (selected.props.locked) { overlayCtx.restore(); return; }
  const handleSize = Math.max(5, 8 / state.scale);
  for (const point of [
    { id: 'nw', x: selected.x, y: selected.y }, { id: 'n', x: selected.x + selected.w / 2, y: selected.y },
    { id: 'ne', x: selected.x + selected.w, y: selected.y }, { id: 'e', x: selected.x + selected.w, y: selected.y + selected.h / 2 },
    { id: 'se', x: selected.x + selected.w, y: selected.y + selected.h }, { id: 's', x: selected.x + selected.w / 2, y: selected.y + selected.h },
    { id: 'sw', x: selected.x, y: selected.y + selected.h }, { id: 'w', x: selected.x, y: selected.y + selected.h / 2 },
  ]) {
    overlayCtx.fillStyle = '#0B0E1A';
    overlayCtx.strokeStyle = '#66e2c2';
    overlayCtx.lineWidth = 1.5 / state.scale;
    overlayCtx.beginPath();
    overlayCtx.rect(point.x - handleSize / 2, point.y - handleSize / 2, handleSize, handleSize);
    overlayCtx.fill(); overlayCtx.stroke();
  }
  overlayCtx.restore();
}
function setCanvasCursor(point) {
  const selected = currentWidget();
  if (!selected || selected.props.locked) { els.overlay.style.cursor = hitTestWidgets(state.page.widgets, point.x, point.y) ? 'pointer' : 'default'; return; }
  const handle = hitHandle(point.x, point.y, selected, 8 / state.scale);
  const cursorMap = { nw: 'nwse-resize', se: 'nwse-resize', ne: 'nesw-resize', sw: 'nesw-resize', n: 'ns-resize', s: 'ns-resize', e: 'ew-resize', w: 'ew-resize' };
  if (handle) els.overlay.style.cursor = cursorMap[handle];
  else if (point.x >= selected.x && point.x <= selected.x + selected.w && point.y >= selected.y && point.y <= selected.y + selected.h) els.overlay.style.cursor = 'move';
  else els.overlay.style.cursor = hitTestWidgets(state.page.widgets, point.x, point.y) ? 'pointer' : 'default';
}
function onCanvasPointerDown(event) {
  if (event.button !== 0 || !state.page) return;
  commitField();
  const point = getCanvasPoint(event);
  const selected = currentWidget();
  const handle = selected && !selected.props.locked && hitHandle(point.x, point.y, selected, 9 / state.scale);
  const hit = hitTestWidgets(state.page.widgets, point.x, point.y);
  if (handle) {
    state.drag = { mode: 'resize', handle, id: selected.id, start: point, pushed: false, original: { x: selected.x, y: selected.y, w: selected.w, h: selected.h } };
  } else if (hit) {
    if (hit !== state.selectedId) selectWidget(hit);
    const widget = currentWidget();
    state.drag = { mode: 'move', id: widget.id, start: point, pushed: false, original: { x: widget.x, y: widget.y, w: widget.w, h: widget.h }, axis: null };
  } else {
    selectWidget(null);
    els.overlay.style.cursor = 'default';
    return;
  }
  // 开始拖动：先把预览轮询停掉，避免每 400ms 一次 /api/preview 和指针事件抢主线程，拖影会很明显。
  // 放在 setPointerCapture 之前：某些环境下捕获指针会抛异常，不能让它挡掉暂停逻辑。
  pausePreviewForDrag();
  try { els.overlay.setPointerCapture(event.pointerId); } catch { /* 指针已失效时忽略 */ }
  event.preventDefault();
}
function onCanvasPointerMove(event) {
  const point = getCanvasPoint(event);
  if (!state.drag) { setCanvasCursor(point); return; }
  const drag = state.drag;
  const widget = state.page.widgets.find((item) => item.id === drag.id);
  if (!widget) return;
  let dx = point.x - drag.start.x;
  let dy = point.y - drag.start.y;
  if (!drag.pushed && !(dx || dy)) return;
  const grid = els.snap.checked ? GRID_SIZE : 0;
  if (drag.mode === 'move') {
    if (event.shiftKey) {
      drag.axis ||= axisFromDelta(dx, dy);
    } else drag.axis = null;
    if (!drag.pushed && (dx || dy)) { recordHistory(); drag.pushed = true; }
    Object.assign(widget, applyDrag(drag.original, dx, dy, {
      axis: drag.axis, grid, pageW: state.page.width, pageH: state.page.height,
    }));
  } else {
    if (event.shiftKey) {
      const axis = axisFromDelta(dx, dy);
      if (axis === 'x') dy = 0; else if (axis === 'y') dx = 0;
    }
    if (!drag.pushed && (dx || dy)) { recordHistory(); drag.pushed = true; }
    Object.assign(widget, resizeBox(drag.original, drag.handle, dx, dy, {
      grid, pageW: state.page.width, pageH: state.page.height, minSize: WIDGET_MIN,
    }));
  }
  markDirty(); drawOverlay(); updateStatusbar();
}
function onCanvasPointerUp() {
  if (!state.drag) { resumePreviewAfterDrag(); return; }
  state.drag = null;
  renderLayers(); renderWidgetProps(); drawOverlay(); updateStatusbar();
  // 松手后恢复轮询并立刻补一帧，拖动期间的改动不会等到下一个周期才显示
  resumePreviewAfterDrag();
}
// 拖动期间暂停预览轮询。用 state.dragging 单独记账，不碰 stopPreview/startPreview 的语义：
// 用户在关闭 live 的情况下只是拖动，松手后不能把预览偷偷打开。
function pausePreviewForDrag() {
  if (state.dragging) return;
  state.dragging = true;
  if (state.previewTimer) window.clearTimeout(state.previewTimer);
  state.previewTimer = 0;
  if (state.previewInterval) window.clearInterval(state.previewInterval);
  state.previewInterval = 0;
}
function resumePreviewAfterDrag() {
  if (!state.dragging) return;
  state.dragging = false;
  startPreview();
}
function schedulePreview(delay = PREVIEW_INTERVAL) {
  if (suspended() || state.dragging || !state.page) return;
  if (state.previewTimer) window.clearTimeout(state.previewTimer);
  state.previewTimer = window.setTimeout(() => { state.previewTimer = 0; fetchPreview(); }, delay);
}
async function fetchPreview() {
  if (suspended() || state.dragging || !state.page) return;
  const revision = ++state.previewRevision;
  if (state.previewAbort) state.previewAbort.abort();
  const controller = new AbortController();
  state.previewAbort = controller;
  try {
    const response = await request(API.preview, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ page: clone(state.page), scale: animatedPage() && state.scale <= 1 ? 1 : state.renderScale || 1, motion: animatedPage() }),
      signal: controller.signal,
    });
    const blob = await response.blob();
    if (revision !== state.previewRevision || suspended()) return;
    const nextUrl = URL.createObjectURL(blob);
    const image = new Image();
    image.onload = () => {
      if (revision !== state.previewRevision || suspended()) {
        URL.revokeObjectURL(nextUrl);
        return;
      }
      if (state.previewObjectUrl) URL.revokeObjectURL(state.previewObjectUrl);
      state.previewObjectUrl = nextUrl;
      state.previewImage = image;
      state.previewErrorShown = false;
      drawPreview();
    };
    image.onerror = () => {
      URL.revokeObjectURL(nextUrl);
      if (!state.previewImage && !state.previewErrorShown) {
        state.previewErrorShown = true;
        toast('预览图片无法解码，请检查背景文件', 'error');
      }
    };
    image.src = nextUrl;
  } catch (error) {
    if (error.name !== 'AbortError' && !state.previewErrorShown) {
      state.previewErrorShown = true;
      toast(`预览暂停更新：${friendlyError(error)}`, 'error');
    }
  } finally {
    if (controller === state.previewAbort) state.previewAbort = null;
  }
}
function stopPreview() {
  // 关掉 live 时顺手清掉拖动暂停标记，避免松手时再起一个轮询定时器
  state.dragging = false;
  if (state.previewTimer) window.clearTimeout(state.previewTimer);
  state.previewTimer = 0;
  if (state.previewInterval) window.clearInterval(state.previewInterval);
  state.previewInterval = 0;
  state.previewRevision++;
  if (state.previewAbort) state.previewAbort.abort();
  state.previewAbort = null;
}
function animatedPage() {
  const bg = state.page?.background;
  return !!(bg && (['动图', '视频'].includes(bg.type) || bg.playlist?.length || /\.webp$/i.test(bg.path) || state.page.widgets.some(w => w.type === 'gif')));
}
function startPreview() {
  if (state.previewInterval) clearInterval(state.previewInterval);
  state.previewInterval = 0;
  if (suspended() || !state.page || state.dragging) return;
  drawPreview();
  let last = 0;
  if (els.liveToggle.checked) state.previewInterval = setInterval(() => {
    if (!state.previewAbort && !state.previewTimer && (animatedPage() || performance.now()-last >= PREVIEW_INTERVAL)) {
      last = performance.now(); fetchPreview();
    }
  }, 80);
  schedulePreview(0);
}
async function refreshData() {
  if (suspended() || !state.bindUpdaters.length) return;
  try {
    const data = await getJson(API.data);
    if (!data || typeof data !== 'object') return;
    state.data = data;
    for (const refresh of state.bindUpdaters) refresh();
  } catch { /* 网络短暂中断时保持上一次数据，不影响编辑 */ }
}
function screenHealth(screen) {
  if (!screen || !screen.connected) return 'err';
  if (screen.stage && screen.stage !== '推流中') return 'warn';
  if (Number(screen.errors || 0) > 0) return 'warn';
  return 'ok';
}
const SCREEN_MODEL_LABELS = Object.freeze({
  VMAXB01: '冷头屏',
  MCVKC03: '机箱屏',
});
function screenModel(screen) {
  return String(screen?.model || '').trim();
}
function screenFriendlyName(screen) {
  const label = String(screen?.label || '').trim();
  if (label) return label;
  const model = screenModel(screen);
  return SCREEN_MODEL_LABELS[model.toUpperCase()] || '';
}
function screenNameWithModel(screen) {
  const friendly = screenFriendlyName(screen);
  const model = screenModel(screen);
  if (!friendly) return model || '屏幕';
  return model && model !== friendly ? `${friendly}（${model}）` : friendly;
}
function screenLabel(screen, index) {
  const friendly = screenFriendlyName(screen);
  if (friendly) return friendly;
  const page = String(screen.page || '').split('·')[0].trim();
  if (page) return page;
  const panel = Array.isArray(screen.panel) ? screen.panel : [];
  if (panel.length === 2 && panel[0] === panel[1]) return '冷头屏';
  if (panel.length === 2) return '机箱屏';
  return Number.isFinite(index) ? `屏幕${index + 1}` : '屏幕';
}
function renderScreenChips(screens) {
  const host = els.screensStatus;
  if (!host) return;
  const list = Array.isArray(screens) ? screens : [];
  if (!list.length) {
    host.replaceChildren(element('span', 'screen-chip',
      '可离线创作'));
    return;
  }
  const chips = list.map((screen, index) => {
    const health = screenHealth(screen);
    const chip = element('span', `screen-chip ${health}`);
    chip.append(element('i', 'led'));
    const name = element('b', '', screenLabel(screen, index));
    chip.append(name);
    const panel = Array.isArray(screen.panel) && screen.panel.length === 2
      ? `${screen.panel[0]}×${screen.panel[1]}` : '';
    if (health === 'ok' || health === 'warn') {
      const fps = Number(screen.fps || 0);
      const meta = screen.paused ? '等待应用' : fps >= 5 ? `${fps.toFixed(1)} fps` : '已连接';
      chip.append(element('span', 'chip-meta', meta));
      if (screen.stage && screen.stage !== '推流中') {
        chip.append(element('span', 'chip-stage', screen.stage));
      }
    } else {
      chip.append(element('span', 'chip-stage', screen.stage || '未连接'));
    }
    const tip = [
      screen.model ? `型号：${screen.model}` : '',
      panel ? `尺寸：${panel}` : '',
      `连接：${screen.connected ? '已检测到设备' : '未检测到'}`,
      `阶段：${screen.stage || '未知'}`,
      `目标 ${Number(screen.target_fps || 0).toFixed(0)} fps / 实际 ${Number(screen.fps || 0).toFixed(1)} fps`,
      `已推 ${Number(screen.sent || 0)} 帧`,
      `错误 ${Number(screen.errors || 0)} 次`,
      screen.error ? `最近错误：${screen.error}` : '',
    ].filter(Boolean).join('\n');
    chip.title = tip;
    return chip;
  });
  host.replaceChildren(...chips);
}
let statusSequence = 0;
function refreshStatus() {
  const seq = ++statusSequence;
  return getJson(API.status).then((status) => {
    if (seq !== statusSequence) return;
    state.status = status;
    window.dispatchEvent(new Event('screen-status'));
    const pusher = status.pusher || {};
    const screens = pusher.screens || [];
    const online = screens.filter(s => s.connected && s.serial);
    const signature = list => JSON.stringify((list || []).map(s => [s.serial, s.model, s.panel]));
    if (state.boot && signature(online) !== signature(state.boot.screens)) {
      state.boot.screens = online;
      state.refreshDevices = true;
    }
    if (state.refreshDevices && state.page && !els.pageProps.contains(document.activeElement)) {
      renderPageProps();
      state.refreshDevices = false;
    }
    const connectedCount = screens.filter((s) => s && s.connected).length;
    const available = pusher.running && connectedCount > 0;
    els.pushDot.classList.toggle('online', !!available);
    els.pushDot.classList.toggle('offline', !available);
    pushStatusText(available ? `${connectedCount} 屏在线` : '屏幕离线');
    renderScreenChips(screens);
  }).catch(() => {
    if (seq !== statusSequence) return;
    state.status = null;
    window.dispatchEvent(new Event('screen-status'));
    els.pushDot.classList.remove('online'); els.pushDot.classList.add('offline');
    pushStatusText('状态接口暂不可用');
    els.screensStatus.replaceChildren();
  });
}
// 状态栏文案：已保存但没推送时补一句「有改动未上屏」，别让用户以为屏幕已经是新内容。
// 元素不存在（例如精简版页面）就直接跳过，不要在轮询里抛错。
function pushStatusText(summary) {
  if (!els.pushText) return;
  visibleText(els.pushText, `${summary}${state.unpushed ? ' · 草稿未应用' : ''}`);
}
function updateStatusbar() {
  updateQuickActionBar();
}
// Save only the captured snapshot. Edits made while waiting remain dirty.
async function savePage(mode = 'save') {
  if (!state.page || state.saving) return false;
  commitField();
  if (state.drag) return false;
  const push = mode === 'push';
  state.saving = true;
  setBusy(els.save, true, push ? '保存草稿' : '保存中…');
  setBusy(els.push, true, push ? '应用中…' : applyLabel());
  els.pageSelect.disabled = $('open-studio').disabled = true;
  try {
    // 后端 /api/save 默认会顺手 reload；「保存」必须显式关掉，只留「推送」去触发上屏
    const snapshot = clone(state.page);
    const saved = await postJson(API.save, { page: snapshot, reload: push });
    if (!saved.ok) throw new Error('保存接口未返回成功状态');
    const current = saved.pages?.find(item => item.id === snapshot.id);
    if (!current) throw new Error('保存结果中缺少当前作品');
    state.pages = saved.pages;
    Object.assign(state.boot, saved);
    if (JSON.stringify(snapshot) === JSON.stringify(state.page) && !els.workspace.contains(document.activeElement) && !state.drag) {
      state.page = clone(current);
      clearDirty();
      renderAll({ preview: false });
    } else if (JSON.stringify(snapshot) === JSON.stringify(state.page)) clearDirty();
    state.unpushed = state.boot.draftIds?.includes(state.page.id);
    const more = () => state.dirty ? '；后续修改尚未保存' : '';
    let ok = true;
    if (push) {
      try {
        ok = false;
        for (let i = 0; i < 8; i++) {
          await new Promise(resolve => setTimeout(resolve, 180));
          const screens = (await getJson(API.status)).pusher?.screens || [];
          if (confirmedDelivery(saved, snapshot, screens)) { ok = true; break; }
          if (!screens.some(s => s.connected && screenMatches(snapshot, s))) break;
        }
        if (ok) toast(`USB 已向${screenTitle(snapshot)}发送该版本${more()}`, 'ok');
        else toast(`已保存并提交，尚未确认${screenTitle(snapshot)}收到此版本。请检查目标屏幕与连接${more()}`, 'info');
      } catch (error) {
        ok = false;
        toast(`已保存，暂时无法确认发送状态：${friendlyError(error)}`, 'error');
      }
    } else {
      toast(`草稿已保存，未改变屏幕画面${more()}`);
    }
    refreshStatus();
    return ok;
  } catch (error) {
    toast(`保存失败：${friendlyError(error)}`, 'error');
    return false;
  } finally {
    state.saving = false;
    setBusy(els.save, false, '保存草稿'); setBusy(els.push, false, applyLabel());
    els.pageSelect.disabled = $('open-studio').disabled = false;
  }
}
// Page switches/imports replace the entire edit buffer. Freeze only these operations.
function lockWorkspace(busy) {
  state.saving = state.working = busy;
  els.workspace.inert = busy;
  document.querySelector('.topbar').inert = busy;
}
async function saveFirst(reason) {
  commitField();
  if (state.saving) return false;
  if (!state.dirty) return true;
  const yes = await sdConfirm({ title: '先保存当前修改？', message: reason, okText: '保存草稿并继续' });
  return yes && await savePage('save') && !state.dirty;
}
async function pageAction(action, extra = {}) {
  if (state.saving) return;
  if (action === 'duplicate' && !await saveFirst('副本基于已保存的版本。保存不会改变屏幕画面。')) return;
  if (action === 'create' && !confirmDiscard('新建作品会切换画布。')) return;
  lockWorkspace(true);
  try {
    const result = await postJson(API.pages, { action, ...extra });
    if (!result.pages || !result.pages.length) throw new Error('页面管理接口未返回页面列表');
    if (action !== 'save-template') {
      Object.assign(state.boot, result);
      updatePageList(result.pages, result.currentId);
    }
    if (result.templates) { state.templates = result.templates; renderNewMenu(); }
    toast(({ create: '新作品已创建，尚未应用', duplicate: '已创建副本，尚未应用', delete: '已删除作品，原播放画面保持不变', assign: '已绑定屏幕',
      'save-template': `已存为模板「${(result.template && result.template.name) || ''}」` })[action] || '已更新页面');
  } catch (error) { toast(`页面操作失败：${friendlyError(error)}`, 'error'); }
  finally { lockWorkspace(false); renderTopbar(); }
}
function renameCurrentPage(rawName, sourceInput) {
  const page = state.page;
  if (!page) return;
  const name = String(rawName || '').trim() || '未命名页面';
  if (name === page.name) {
    if (sourceInput) visibleTextValue(sourceInput, name);
    return;
  }
  mutatePage(() => { page.name = name; }, { render: false, preview: false });
  if (sourceInput) visibleTextValue(sourceInput, name);
}
function pageRotate() {
  return ((Number(state.page && state.page.target && state.page.target.rotate) || 0) % 360 + 360) % 360;
}
function updateQuickBar() {
  const deg = pageRotate();
  visibleText(els.rotateLabel, `${deg}°`);
  els.rotate.classList.toggle('active', deg !== 0);
  els.rotate.title = deg === 0
    ? '屏幕输出方向：当前未旋转，点一下顺时针转 90°'
    : `屏幕输出方向：已顺时针旋转 ${deg}°，点一下继续转 90°`;
}
function quickUploadBackground(files) {
  if (!state.page || state.working) return;
  const upload = uploadButton(null, (path, detectedType) => {
    if (!detectedType) throw new Error('不支持此素材类型');
    mutatePage(() => {
      const bg = state.page.background;
      Object.assign(bg, { type: detectedType, path, fit: bg.fit || 'cover', zoom: 1, panX: 0, panY: 0, playlist: [] });
    });
  });
  if (files?.length) {
    upload.input.files = files;
    upload.input.dispatchEvent(new Event('change'));
  } else upload.button.click();
}
function quickRotate() {
  if (!state.page) return;
  mutatePage(() => { state.page.target.rotate = (pageRotate() + 90) % 360; });
  toast(`输出方向 ${pageRotate()}° · 尚未应用，可用 Ctrl+Z 撤销`);
}
async function quickReconnect() {
  if (els.reconnect.disabled || !window.confirm('重连会短暂中断所有屏幕的播放，继续吗？')) return;
  els.scanScreen.disabled = els.reconnect.disabled = true;
  try {
    const result = await desktopCall('restart_engine');
    if (!result?.ok || result.error) throw new Error(result?.error || '未收到引擎确认');
    visibleText($('scan-hint'), '已请求重连。请稍后扫描屏幕，确认实际连接。');
    await refreshStatus();
    window.setTimeout(refreshStatus, 2600);
  } catch (error) {
    visibleText($('scan-hint'), `重连失败：${error.message}`);
  } finally {
    els.scanScreen.disabled = !desktopApi()?.connect_screen;
    els.reconnect.disabled = !desktopApi()?.restart_engine;
  }
}
async function quickScanScreen() {
  const api = desktopApi();
  if (!api || typeof api.connect_screen !== 'function') {
    toast('手动扫描仅在桌面版（ScreenDash.exe）中可用', 'error');
    return;
  }
  els.reconnect.disabled = els.scanScreen.disabled = true;
  const oldLabel = els.scanScreen.textContent;
  els.scanScreen.textContent = '正在扫描…';
  try {
    const result = await api.connect_screen(0);
    if (!result || result.error || (result.ok === false && !result.pending)) throw new Error(result?.error || '扫描失败');
    await refreshStatus();
    const msg = result.pending ? result.message || '正在扫描，请稍后重试' :
      `发现 ${Number(result.discovered || 0)} 块 · 已连接 ${Number(result.connected || 0)} 块 · 已发送画面 ${Number(result.delivered || 0)} 块。` +
      (result.connected ? '' : '请检查供电、USB 线及软件占用。');
    visibleText($('scan-hint'), msg);
  } catch (error) {
    visibleText($('scan-hint'), `扫描失败：${friendlyError(error)}。请检查连接后重试。`);
  } finally {
    els.scanScreen.disabled = !api.connect_screen;
    els.reconnect.disabled = !api.restart_engine;
    els.scanScreen.textContent = oldLabel;
  }
}
async function exportConfig() {
  if (!await saveFirst('导出只包含已保存的作品和相关素材。')) return;
  els.exportConfig.disabled = true;
  try {
    if (typeof window.pywebview?.api?.save_backup === 'function') {
      const saved = await window.pywebview.api.save_backup();
      if (saved?.cancelled) return;
      if (!saved?.ok) throw new Error(saved?.error || '备份未写入');
      toast(`备份已保存：${saved.name}`, 'ok');
      return;
    }
    const res = await fetch(API.exportConfig, { headers: { 'X-ScreenDash': '1' } });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    const blob = await res.blob();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `ScreenDash-配置-${new Date().toISOString().slice(0, 10)}.zip`;
    a.click();
    window.setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    toast('备份已生成，请在下载位置确认文件');
  } catch (error) {
    toast(`导出失败：${error.message}`, 'error');
  } finally {
    els.exportConfig.disabled = false;
  }
}
async function importConfigFile(file) {
  if (!file || state.saving) return;
  lockWorkspace(true);
  try {
    const info = await (await request('/api/import-preview', { method: 'POST', body: file })).json();
    if (!info.ok) throw new Error(info.error || '无法预检此备份');
    const ok = await sdConfirm({ title: '替换全部作品与播放配置？',
      message: `「${file.name}」包含 ${info.pages} 个作品和 ${info.assets} 份素材，将替换现有 ${info.current} 个作品，并重载屏幕。${state.dirty ? '未保存的修改将丢失。' : ''}已保存的配置会自动备份为 .bak 文件。`,
      okText: '覆盖并导入', danger: true });
    if (!ok) return;
    const res = await fetch(API.importConfig, {
      method: 'POST', body: file, headers: { 'X-ScreenDash': '1' },
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.ok) throw new Error(data.error || `HTTP ${res.status}`);
    clearDirty();
    state.previewPageId = null;
    await initialize();
    toast(`已导入 ${data.pages} 个作品，旧配置的 .bak 备份位于设置中的配置目录`);
  } catch (error) {
    toast(`导入失败：${friendlyError(error)}`, 'error');
  } finally {
    lockWorkspace(false); renderTopbar();
    if (els.importConfigFile) els.importConfigFile.value = '';
  }
}
/* ---------------- 快捷键复用的动作 ---------------- */
// 六个对齐：浮动快捷条与 Alt+1..6 共用，避免两处各写一份坐标计算
function alignSelected(mode) {
  const widget = currentWidget();
  if (!widget || !state.page) return;
  const width = state.page.width;
  const height = state.page.height;
  mutateWidget(widget.id, () => {
    switch (mode) {
      case 'left': widget.x = 0; break;
      case 'center': widget.x = Math.round((width - widget.w) / 2); break;
      case 'right': widget.x = width - widget.w; break;
      case 'top': widget.y = 0; break;
      case 'middle': widget.y = Math.round((height - widget.h) / 2); break;
      case 'bottom': widget.y = height - widget.h; break;
      default: break;
    }
  }, { render: true });
}
// 图层上移/下移一层：复用 reorderLayer，保留它内部的 z 归一化与「没动就不记历史」
function reorderSelected(delta) {
  if (!state.page || !state.selectedId) return;
  reorderLayer(state.selectedId, delta);
}
// 复制当前组件颜色（快捷条 copy-color 与 Alt+C 共用一份逻辑）
function copySelectedColor() {
  const widget = currentWidget();
  if (!widget) return;
  const color = widget.props?.color || widget.props?.fill || '#22D3EE';
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(color).catch(() => {});
  } else {
    const area = document.createElement('textarea');
    area.value = color;
    document.body.appendChild(area);
    area.select();
    document.execCommand('copy');
    area.remove();
  }
  toast(`已复制颜色 ${color}`, 'ok');
}
function showMenu(button, open) {
  const menu = $(button.getAttribute('aria-controls'));
  menu.classList.toggle('hidden', !open);
  button.setAttribute('aria-expanded', String(open));
}
function closeMenus() {
  showMenu(els.newPage, false); showMenu($('btn-file'), false);
  qaClosePops(); hideTooltip();
  els.workspace.querySelectorAll('.color-pop').forEach(pop => { pop.hidden = true; });
}
function closeFloatingUi() {
  els.toastHost.replaceChildren();
  closeSettings(); closeMenus(); selectWidget(null); updateQuickActionBar();
}
function handleKeyboard(event) {
  if (event.defaultPrevented || event.isComposing || state.working || suspended() || !state.page) return;
  const target = event.target;
  const typing = target instanceof HTMLElement && (target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName));
  const mod = event.ctrlKey || event.metaKey;
  if (mod && event.key.toLowerCase() === 's') { event.preventDefault(); if (!event.repeat) savePage(event.shiftKey ? 'push' : 'save'); return; }
  if (event.key === 'Escape') {
    const pop = document.querySelector('.popover:not(.hidden), .qa-pop:not(.hidden), .color-pop:not([hidden])');
    if (pop) closeMenus(); else if (!typing) closeFloatingUi();
    return;
  }
  if (typing || state.drag) return;
  if (mod && event.key.toLowerCase() === 'z') {
    event.preventDefault();
    if (event.shiftKey) redo(); else undo();
    return;
  }
  if (mod && event.key.toLowerCase() === 'd') { event.preventDefault(); cloneWidget(); return; }
  // 用 event.code 判断按键位置：Alt+[ / Alt+] 在中文键盘和不同布局下 key 可能变。
  if (event.altKey && !mod) {
    const code = String(event.code || '');
    const digit = code.startsWith('Digit') ? Number(code.slice(5)) : Number(event.key);
    const alignModes = ['left', 'center', 'right', 'top', 'middle', 'bottom'];
    if (Number.isInteger(digit) && digit >= 1 && digit <= 6) {
      event.preventDefault();
      alignSelected(alignModes[digit - 1]);
      return;
    }
    if (code === 'BracketRight' || event.key === ']') { event.preventDefault(); reorderSelected(1); return; }
    if (code === 'BracketLeft' || event.key === '[') { event.preventDefault(); reorderSelected(-1); return; }
    if (code === 'KeyC' || event.key.toLowerCase() === 'c') { event.preventDefault(); copySelectedColor(); return; }
  }
  if (event.key === 'Delete' || event.key === 'Backspace') { if (state.selectedId) { event.preventDefault(); deleteWidget(); } return; }
  if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key) && state.selectedId) {
    event.preventDefault();
    const widget = currentWidget();
    const delta = event.shiftKey ? 10 : 1;
    const dx = event.key === 'ArrowLeft' ? -delta : event.key === 'ArrowRight' ? delta : 0;
    const dy = event.key === 'ArrowUp' ? -delta : event.key === 'ArrowDown' ? delta : 0;
    mutateWidget(widget.id, () => Object.assign(widget, applyDrag(widget, dx, dy, {
      grid: 0, pageW: state.page.width, pageH: state.page.height,
    })), { render: true });
  }
}
/* ---------------- 设置弹窗：桌面版外壳能力（自启 / 文件位置 / 关于） ---------------- */
function desktopApi() {
  const shell = window.pywebview;
  return shell && shell.api && typeof shell.api.app_info === 'function' ? shell.api : null;
}
async function desktopCall(method, ...args) {
  const api = desktopApi();
  if (!api || typeof api[method] !== 'function') throw new Error('当前窗口没有桌面外壳能力');
  return api[method](...args);
}
function setAutostartUi(auto) {
  els.autostartToggle.checked = Boolean(auto?.enabled);
  els.tray.checked = Boolean(auto?.minimized);
  els.tray.disabled = !auto?.enabled;
  visibleText(els.autostartLabel, auto?.enabled ? '已开启' : '关闭');
  visibleText(els.autostartHint, auto?.note || '登录后以普通权限启动。');
}
async function refreshSettings() {
  const api = desktopApi();
  els.scanScreen.disabled = !api?.connect_screen;
  els.reconnect.disabled = !api?.restart_engine;
  els.installDriver.disabled = true;
  els.asAdmin.disabled = !api?.restart_as_admin;
  if (!desktopApi()) {
    visibleText($('driver-hint'), '驱动检查和安装仅在桌面版可用。');
    visibleText($('scan-hint'), '请打开桌面版扫描或重连屏幕。');
    els.autostartToggle.disabled = true;
    visibleText(els.autostartLabel, '仅桌面版');
    visibleText(els.pathPages, '浏览器模式：请使用 ScreenDash.exe 启动');
    visibleText(els.pathAssets, '浏览器模式');
    visibleText(els.pathLog, '浏览器模式');
    visibleText(els.desktopHint, '当前是浏览器模式（自己打开的网页）。开机自启、原生文件选择、托盘常驻只在桌面版窗口里可用。');
    els.openPages.disabled = true; els.openAssets.disabled = true; els.openLog.disabled = true;
    if (els.btnSelfcheck) els.btnSelfcheck.disabled = true;
    if (els.installDriver) els.installDriver.disabled = true;
    visibleText(els.selfcheckHint, '浏览器模式无法检查驱动与设备，请用 ScreenDash.exe 打开');
    return;
  }
  els.openPages.disabled = !api.open_config;
  els.openAssets.disabled = !api.open_assets;
  els.openLog.disabled = !api.open_log;
  els.btnSelfcheck.disabled = !api.selfcheck;
  desktopCall('driver_status').then(driver => {
    const ready = driver?.available && !!api.install_driver;
    els.installDriver.disabled = !ready;
    visibleText($('driver-hint'), ready ? '未识别设备时可安装驱动，需系统授权。' : driver?.error || '驱动包不可用，请使用完整安装包。');
  }).catch(error => visibleText($('driver-hint'), `无法检查驱动包：${error.message}`));
  try {
    const [info, auto] = await Promise.all([api.app_info(), api.autostart_get()]);
    if (auto?.error) throw new Error(auto.error);
    setAutostartUi(auto);
    visibleText(els.pathPages, info.pages || '--');
    visibleText(els.pathAssets, info.assets || '--');
    visibleText(els.pathLog, info.log || '--');
    visibleText(els.aboutLine, `ScreenDash ${info.version || ''} · ${info.frozen ? '打包版' : '源码版'}`);
    els.autostartToggle.disabled = !api.autostart_set;
    els.adminRow.classList.toggle('hidden', Boolean(auto?.admin));
  } catch (error) {
    visibleText(els.aboutLine, `读取外壳信息失败：${error.message}`);
  }
}
function renderSelfcheck(result) {
  if (!els.selfcheckResult) return;
  const checks = Array.isArray(result && result.checks) ? result.checks : [];
  els.selfcheckResult.textContent = '';
  if (!checks.length) {
    const li = document.createElement('li');
    li.className = 'check-item';
    li.textContent = (result && result.error) || '自检没有返回结果';
    els.selfcheckResult.append(li);
  }
  for (const check of checks) {
    const li = document.createElement('li');
    li.className = check.ok ? 'check-item ok' : 'check-item';
    const name = document.createElement('span');
    name.className = 'check-name';
    name.textContent = (check.name || check.id || '检查项') + (check.optional ? '（可选）' : '');
    li.append(name);
    if (check.detail) {
      const detail = document.createElement('span');
      detail.className = 'check-detail';
      detail.textContent = check.detail;
      li.append(detail);
    }
    if (!check.ok && check.action) {
      const action = document.createElement('span');
      action.className = 'check-action';
      action.textContent = check.action;
      li.append(action);
    }
    els.selfcheckResult.append(li);
  }
  els.selfcheckResult.classList.remove('hidden');
  const failed = checks.filter(item => !item.ok && !item.optional).length;
  const optional = checks.filter(item => !item.ok && item.optional).length;
  const message = !checks.length || result.error || result.ok === false ? result?.error || '自检未完成，请重试' :
    failed ? `${failed} 个必要项目未通过，请按提示处理` : result.ready !== true ? '环境尚未就绪，请检查下方结果' :
    optional ? `必要项目通过，${optional} 个可选项目不可用` : '全部检查通过';
  visibleText(els.selfcheckHint, message);
}
async function runSelfcheck() {
  if (!desktopApi()) {
    toast('环境自检只在桌面版（ScreenDash.exe）里可用', 'error');
    return;
  }
  els.btnSelfcheck.disabled = true;
  visibleText(els.selfcheckHint, '正在检查…');
  try {
    renderSelfcheck(await desktopCall('selfcheck'));
  } catch (error) {
    renderSelfcheck({ checks: [], error: `自检执行失败：${friendlyError(error)}` });
  } finally {
    els.btnSelfcheck.disabled = false;
  }
}
async function installDriver() {
  if (!desktopApi()) {
    toast('安装驱动只在桌面版（ScreenDash.exe）里可用', 'error');
    return;
  }
  if (!window.confirm('将请求 Windows 安装随附驱动包，需要管理员授权。继续吗？')) return;
  els.installDriver.disabled = true;
  visibleText($('driver-hint'), '等待系统授权…');
  try {
    const result = await desktopCall('install_driver');
    visibleText($('driver-hint'), result?.ok ? result.message || '已请求 Windows 安装，完成后请重新扫描并自检。' : `启动失败：${result?.error || '未知原因'}`);
  } catch (error) {
    visibleText($('driver-hint'), `启动失败：${friendlyError(error)}`);
  } finally {
    els.installDriver.disabled = false;
  }
}
function openSettings() {
  els.settingsModal.classList.remove('hidden');
  if (!els.settingsModal.open) els.settingsModal.showModal();
  refreshSettings();
}
function closeSettings() {
  if (els.settingsModal.open) els.settingsModal.close();
  els.settingsModal.classList.add('hidden');
}
function bindEvents() {
  els.library.addEventListener('click', (event) => {
    const button = event.target.closest('[data-type]');
    if (button) addWidget(button.dataset.type);
  });
  els.layers.addEventListener('click', (event) => {
    const target = event.target.closest('[data-select], [data-reorder], [data-lock]');
    if (!target) return;
    if (target.dataset.select) selectWidget(target.dataset.select);
    else if (target.dataset.lock) toggleLock(target.dataset.lock);
    else if (target.dataset.reorder) reorderLayer(target.dataset.reorder, Number(target.dataset.delta));
  });
  els.btnSelfcheck?.addEventListener('click', runSelfcheck);
  els.installDriver?.addEventListener('click', installDriver);
  for (const button of [els.newPage, $('btn-file')]) {
    button.addEventListener('click', () => {
      const open = button.getAttribute('aria-expanded') !== 'true';
      closeMenus(); showMenu(button, open);
    });
  }
  $('file-menu').addEventListener('click', () => showMenu($('btn-file'), false));
  $('btn-undo').addEventListener('click', undo);
  $('btn-redo').addEventListener('click', redo);
  $('check-connection').addEventListener('click', openSettings);
  els.settingsModal.addEventListener('close', () => {
    els.settingsModal.classList.add('hidden');
    if (els.settingsModal.contains(els.toastHost)) {
      els.toastHost.replaceChildren();
      document.body.append(els.toastHost);
    }
  });
  els.saveTemplate.addEventListener('click', saveCurrentAsTemplate);
  els.newMenu.addEventListener('click', (event) => {
    const button = event.target.closest('[data-template]');
    if (!button) return;
    showMenu(els.newPage, false);
    pageAction('create', { name: button.dataset.name || (button.dataset.template === 'square' ? '冷头屏 · 新页面' : button.dataset.template === 'tall' ? '机箱屏 · 新页面' : '新页面'), template: button.dataset.template });
  });
  document.addEventListener('pointerdown', (event) => {
    if (!event.target.closest('.menu-anchor')) { showMenu(els.newPage, false); showMenu($('btn-file'), false); }
  });
  els.duplicatePage.addEventListener('click', () => pageAction('duplicate', { id: state.page.id }));
  els.deletePage.addEventListener('click', async () => {
    if (state.pages.length <= 1) { toast('至少需要保留一个页面'); return; }
    const extra = state.dirty ? ' 当前页面有未保存的修改，将一并丢弃。' : '';
    const ok = await sdConfirm({
      title: '删除作品',
      message: `将「${state.page.name}」移至「我的作品 → 回收站」？已保存的版本可恢复，不影响主题或当前播放。${extra}`,
      okText: '移至回收站',
      danger: true,
    });
    if (ok) pageAction('delete', { id: state.page.id });
  });
  els.pageSelect.addEventListener('change', () => setCurrentFromId(els.pageSelect.value));
  els.save.addEventListener('click', () => savePage('save'));
  els.push.addEventListener('click', () => savePage('push'));
  els.liveToggle.addEventListener('change', () => els.liveToggle.checked ? startPreview() : stopPreview());
  els.zoomSelect.addEventListener('change', () => { state.zoomMode = els.zoomSelect.value === 'fit' ? 'fit' : Number(els.zoomSelect.value); refreshScale(); });
  els.snap.addEventListener('change', () => { els.snap.title = els.snap.checked ? `按 ${GRID_SIZE}px 网格吸附` : '关闭网格吸附'; });
  // 顶部快捷按钮
  els.uploadBg.addEventListener('click', () => quickUploadBackground());
  els.canvasScroll.addEventListener('dragover', event => {
    if (!event.dataTransfer.types.includes('Files') || suspended()) return;
    event.preventDefault(); els.canvasScroll.classList.add('drop-hover');
  });
  els.canvasScroll.addEventListener('dragleave', () => els.canvasScroll.classList.remove('drop-hover'));
  els.canvasScroll.addEventListener('drop', event => {
    event.preventDefault(); els.canvasScroll.classList.remove('drop-hover');
    if (!suspended() && event.dataTransfer.files.length) quickUploadBackground(event.dataTransfer.files);
  });
  els.rotate?.addEventListener('click', quickRotate);
  els.reconnect?.addEventListener('click', quickReconnect);
  els.scanScreen?.addEventListener('click', quickScanScreen);
  els.exportConfig?.addEventListener('click', exportConfig);
  els.importConfig?.addEventListener('click', () => els.importConfigFile?.click());
  els.importConfigFile?.addEventListener('change', async () => {
    const file = els.importConfigFile.files?.[0];
    if (!file) return;
    importConfigFile(file);
  });
  els.overlay.addEventListener('pointerdown', onCanvasPointerDown);
  els.overlay.addEventListener('pointermove', onCanvasPointerMove);
  els.overlay.addEventListener('pointerup', onCanvasPointerUp);
  els.overlay.addEventListener('pointercancel', onCanvasPointerUp);
  els.overlay.addEventListener('dblclick', (event) => event.preventDefault());
  els.retry.addEventListener('click', initialize);
  els.settings.addEventListener('click', openSettings);
  els.settingsClose.addEventListener('click', closeSettings);
  els.settingsModal.addEventListener('click', (event) => {
    if (event.target === els.settingsModal) closeSettings();
  });
  const changeLogin = async () => {
    const want = els.autostartToggle.checked;
    els.autostartToggle.disabled = els.tray.disabled = true;
    try {
      const result = await desktopCall('autostart_set', want, els.tray.checked);
      if (!result?.ok || result.error || result.enabled !== want) throw new Error(result?.error || '登录启动状态不一致');
      setAutostartUi(result);
      toast(want ? '已开启登录启动' : '已关闭登录启动');
    } catch (error) {
      toast(`设置登录启动失败：${error.message}`, 'error');
      await refreshSettings();
    } finally { els.autostartToggle.disabled = false; }
  };
  els.autostartToggle.addEventListener('change', changeLogin);
  els.tray.addEventListener('change', changeLogin);
  const openPath = async (button, method, label) => {
    button.addEventListener('click', async () => {
      try {
        const result = await desktopCall(method);
        if (result && result.error) throw new Error(result.error);
        toast(`已打开${label}`);
      } catch (error) {
        toast(`打开${label}失败：${error.message}`, 'error');
      }
    });
  };
  openPath(els.openPages, 'open_config', '配置目录');
  openPath(els.openAssets, 'open_assets', '素材目录');
  openPath(els.openLog, 'open_log', '运行日志');
  els.asAdmin.addEventListener('click', async () => {
    if (state.saving || !await saveFirst('以管理员权限重新启动之前，请先保存当前作品。')) return;
    els.asAdmin.disabled = true;
    try {
      const result = await desktopCall('restart_as_admin');
      if (!result?.ok || result.error) throw new Error(result?.error || '未收到启动确认');
      toast('已请求管理员权限，程序会自动重启');
    } catch (error) {
      toast(`提权重启失败：${error.message}`, 'error');
      els.asAdmin.disabled = false;
    }
  });
  window.addEventListener('pywebviewready', () => {
    if (!els.settingsModal.classList.contains('hidden')) refreshSettings();
  });
  window.addEventListener('keydown', handleKeyboard);
  window.addEventListener('resize', refreshScale);
  window.addEventListener('pagehide', cacheChanges);
  new ResizeObserver(() => { if (!suspended()) refreshScale(); }).observe(els.canvasScroll);
  let paused = suspended();
  function syncVisibility() {
    const next = suspended();
    if (next === paused) return;
    paused = next;
    if (paused) { stopPreview(); closeMenus(); qaHide(); cacheChanges(); }
    else { refreshScale(); startPreview(); updateQuickActionBar(); }
  }
  document.addEventListener('visibilitychange', syncVisibility);
  const observer = new MutationObserver(syncVisibility);
  observer.observe(document.body, { attributes: true, attributeFilter: ['class', 'open'], subtree: true, childList: true });
  els.canvasScroll?.addEventListener('pointerdown', (event) => {
    if (event.target.closest('#stage') || event.target.closest('#quick-action-bar')) return;
    if (state.selectedId) selectWidget(null);
  }, true);
  window.addEventListener('beforeunload', (event) => {
    if (state.dirty) { event.preventDefault(); event.returnValue = ''; }
  });
  // 抽屉折叠
  els.leftDrawerToggle?.addEventListener('click', () => toggleDrawer('left'));
  els.rightDrawerToggle?.addEventListener('click', () => toggleDrawer('right'));
  // 浮动快捷操作条
  els.quickActionBar?.addEventListener('click', quickActionClick);
  els.quickActionBar?.addEventListener('contextmenu', (event) => event.preventDefault());
  bindQuickBar();
}
// ---------- 主题切换 ----------
const THEME_KEY = 'screendash.theme';
function applyTheme(theme) {
  const next = theme === 'light' ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  document.documentElement.style.colorScheme = next;
  const button = els.theme;
  if (button) {
    button.textContent = next === 'light' ? '☾' : '☼';
    button.title = `切换主题（当前：${next === 'light' ? '浅色' : '深色'}）`;
    button.setAttribute('aria-label', button.title);
  }
}
function initTheme() {
  let saved = 'dark';
  try { saved = localStorage.getItem(THEME_KEY) || 'dark'; } catch { /* 隐私模式忽略 */ }
  applyTheme(saved);
  els.theme?.addEventListener('click', () => {
    const next = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
    applyTheme(next);
    try { localStorage.setItem(THEME_KEY, next); } catch { /* 忽略 */ }
  });
}
// ---------- Tooltip（行内 hint 改为悬浮提示） ----------
let tooltipEl = null;
let tooltipTimer = 0;
let tooltipTarget = null;
function ensureTooltip() {
  if (!tooltipEl) {
    tooltipEl = element('div', 'sd-tooltip hidden');
    tooltipEl.setAttribute('role', 'tooltip');
    document.body.append(tooltipEl);
  }
  return tooltipEl;
}
function hideTooltip() {
  window.clearTimeout(tooltipTimer);
  tooltipTimer = 0;
  tooltipTarget = null;
  if (tooltipEl) tooltipEl.classList.add('hidden');
}
function showTooltip(target) {
  const text = target.dataset.tooltip;
  if (!text) return;
  if (tooltipTarget === target) return;
  tooltipTarget = target;
  const tip = ensureTooltip();
  tip.textContent = text;
  tip.classList.add('hidden');
  window.clearTimeout(tooltipTimer);
  tooltipTimer = window.setTimeout(() => {
    tip.classList.remove('hidden');
    const rect = target.getBoundingClientRect();
    // 先测量再定位，避免超出视口
    tip.style.left = '0px';
    tip.style.top = '0px';
    const box = tip.getBoundingClientRect();
    let x = rect.left;
    let y = rect.bottom + 8;
    if (x + box.width > window.innerWidth - 8) x = Math.max(8, window.innerWidth - box.width - 8);
    if (y + box.height > window.innerHeight - 8) y = Math.max(8, rect.top - box.height - 8);
    tip.style.left = `${Math.round(x)}px`;
    tip.style.top = `${Math.round(y)}px`;
  }, 200);
}
function initTooltips() {
  document.addEventListener('mouseover', (event) => {
    const target = event.target instanceof Element ? event.target.closest('[data-tooltip]') : null;
    if (!target) { hideTooltip(); return; }
    showTooltip(target);
  });
  document.addEventListener('mouseout', (event) => {
    const target = event.target instanceof Element ? event.target.closest('[data-tooltip]') : null;
    if (!target) return;
    const to = event.relatedTarget;
    if (to instanceof Node && target.contains(to)) return;
    if (tooltipTarget === target) hideTooltip();
  });
  document.addEventListener('pointerdown', hideTooltip, true);
  window.addEventListener('scroll', hideTooltip, true);
  window.addEventListener('keydown', (event) => { if (event.key === 'Escape') hideTooltip(); });
}
// ---------- 组件库分组折叠 ----------
function initLibraryGroups() {
  els.library.addEventListener('click', (event) => {
    const heading = event.target.closest('[data-library-toggle]');
    if (!heading) return;
    const key = heading.dataset.libraryToggle;
    const section = heading.closest('.library-group');
    const collapsed = section ? section.classList.toggle('collapsed') : false;
    if (collapsed) libraryCollapsed.add(key); else libraryCollapsed.delete(key);
    heading.setAttribute('aria-expanded', String(!collapsed));
  });
}
// ---------- 页面切换淡入 ----------
let pageFadeTimer = 0;
function animatePageEnter() {
  if (!els.stageWrap) return;
  els.stageWrap.classList.remove('page-enter');
  // 触发一次重排，保证连续切页也会重新播放动画
  void els.stageWrap.offsetWidth;
  els.stageWrap.classList.add('page-enter');
  window.clearTimeout(pageFadeTimer);
  pageFadeTimer = window.setTimeout(() => els.stageWrap.classList.remove('page-enter'), 120);
}
async function initialize() {
  els.fatal.classList.add('hidden');
  try {
    const bootstrap = await getJson(API.bootstrap);
    if (!bootstrap.schema || !bootstrap.pages?.length) throw new Error('bootstrap 缺少 schema 或 pages');
    state.boot = bootstrap; state.schema = bootstrap.schema;
    state.pages = bootstrap.pages; state.data = bootstrap.data || {};
    state.templates = bootstrap.templates || [];
    renderNewMenu();
    state.page = clone(bootstrap.pages.find((page) => page.id === bootstrap.currentId) || bootstrap.pages[0]);
    state.history.clear(); state.selectedId = null;
    clearDirty();
    state.unpushed = bootstrap.draftIds?.includes(state.page.id);
    renderAll(); refreshStatus();
    if (state.previewTimer) window.clearTimeout(state.previewTimer);
    if (state.previewInterval) window.clearInterval(state.previewInterval);
    if (state.dataTimer) window.clearInterval(state.dataTimer);
    if (state.statusTimer) window.clearInterval(state.statusTimer);
    state.dataTimer = window.setInterval(refreshData, DATA_INTERVAL);
    state.statusTimer = window.setInterval(refreshStatus, STATUS_INTERVAL);
    restorePanelState();
    if (!state.mounted) {
      await recoverChanges();
      mountStudio({ state, setCurrentFromId, renderAll, markDirty, mutatePage, confirmDiscard, toast,
        postJson, getJson, openSettings, refreshStatus, refreshScale, savePage, applyTheme, closeFloatingUi,
        updatePageList, startPreview });
      state.mounted = true;
    }
    startPreview();
    document.documentElement.dataset.editorReady = '1';
  } catch (error) {
    visibleText(els.fatalMessage, `${error.message}。请确认编辑器后端服务已启动，然后重试。`);
    els.fatal.classList.remove('hidden');
  }
}
// ---------- 单面板折叠（组件库 / 图层 / 页面属性 / 组件属性） ----------
const PANEL_NAMES = {
  library: '组件库',
  layers: '图层',
  page: '页面属性',
  widget: '组件属性',
};
function panelStorageKey(name) { return `sd.panel.${name}`; }
function setPanelCollapsed(section, collapsed, { persist = true } = {}) {
  if (!section) return;
  section.classList.toggle('panel-collapsed', collapsed);
  const toggle = section.querySelector('[data-panel-toggle]');
  const contentId = toggle?.getAttribute('aria-controls');
  const content = contentId ? document.getElementById(contentId) : section.querySelector(':scope > .panel-content');
  if (content) content.hidden = collapsed;
  const key = section.dataset.panel;
  const name = PANEL_NAMES[key] || section.querySelector('.panel-name')?.textContent || '面板';
  const action = collapsed ? '展开' : '折叠';
  section.querySelectorAll('[data-panel-toggle]').forEach((button) => {
    button.setAttribute('aria-expanded', String(!collapsed));
    button.title = `${action}${name}面板`;
    if (button.classList.contains('panel-collapse-toggle')) button.setAttribute('aria-label', `${action}${name}面板`);
    const arrow = button.querySelector('.panel-arrow');
    if (arrow) arrow.textContent = collapsed ? '▸' : '▾';
  });
  if (!persist) return;
  try { localStorage.setItem(panelStorageKey(key), collapsed ? '1' : '0'); } catch (e) { /* 忽略 */ }
}
function togglePanelSection(button) {
  const section = button.closest('.panel-section[data-panel]');
  if (!section) return;
  delete section.dataset.autoFold;
  setPanelCollapsed(section, !section.classList.contains('panel-collapsed'));
}
function initPanelFolding() {
  document.querySelectorAll('.panel-section[data-panel]').forEach((section) => {
    let collapsed = false;
    try {
      const saved = localStorage.getItem(panelStorageKey(section.dataset.panel));
      collapsed = saved === '1' || saved === 'true';
    } catch (e) { collapsed = false; }
    setPanelCollapsed(section, collapsed, { persist: false });
    section.querySelectorAll('[data-panel-toggle]').forEach((button) => {
      button.addEventListener('click', (event) => {
        event.preventDefault();
        togglePanelSection(button);
      });
    });
  });
}
// ---------- 抽屉折叠 ----------
function toggleDrawer(side) {
  const isLeft = side === 'left';
  const panel = isLeft ? els.leftPanel : els.rightPanel;
  const workspace = els.workspace;
  const collapsed = panel.classList.toggle('collapsed');
  workspace.classList.toggle(isLeft ? 'left-collapsed' : 'right-collapsed', collapsed);
  const both = els.leftPanel.classList.contains('collapsed') && els.rightPanel.classList.contains('collapsed');
  workspace.classList.toggle('both-collapsed', both);
  if (isLeft && els.leftDrawerToggle) els.leftDrawerToggle.title = collapsed ? '展开左侧面板' : '折叠左侧面板';
  if (!isLeft && els.rightDrawerToggle) els.rightDrawerToggle.title = collapsed ? '展开右侧面板' : '折叠右侧面板';
  // 保存到 localStorage，重启后恢复
  try {
    const prefs = JSON.parse(localStorage.getItem('screendash.panels') || '{}');
    prefs[isLeft ? 'left' : 'right'] = collapsed;
    localStorage.setItem('screendash.panels', JSON.stringify(prefs));
  } catch (e) { /* 忽略 */ }
  window.setTimeout(refreshScale, 240);
}
function restorePanelState() {
  try {
    const prefs = JSON.parse(localStorage.getItem('screendash.panels') || '{}');
    if (prefs.left) { els.leftPanel.classList.add('collapsed'); els.workspace.classList.add('left-collapsed'); }
    if (prefs.right) { els.rightPanel.classList.add('collapsed'); els.workspace.classList.add('right-collapsed'); }
    if (prefs.left && prefs.right) els.workspace.classList.add('both-collapsed');
  } catch (e) { /* 忽略 */ }
}
// ---------- 浮动快捷操作条（WPS 风格紧凑版） ----------
const QA_COLOR_KEYS = ['color', 'fill', 'value_color', 'text_color', 'line_color', 'theme_color', 'accent'];
function qaColorKey(w) {
  const props = w && w.props;
  if (!props) return 'color';
  return QA_COLOR_KEYS.find((key) => key in props) || 'color';
}
function qaColorOf(w) {
  const value = w && w.props ? w.props[qaColorKey(w)] : null;
  return typeof value === 'string' && /^#[0-9a-fA-F]{6}$/.test(value) ? value.toUpperCase() : '#E8EEF8';
}
function qaHasFont(w) { return !!(w && w.props && 'font_size' in w.props); }
function qaHasBold(w) { return !!(w && w.props && 'bold' in w.props); }
function qaClosePops() {
  els.quickActionBar?.querySelectorAll('.qa-pop').forEach((el) => el.classList.add('hidden'));
}
function qaTogglePop(selector) {
  const pop = els.quickActionBar?.querySelector(selector);
  if (!pop) return;
  const willShow = pop.classList.contains('hidden');
  qaClosePops();
  if (willShow) pop.classList.remove('hidden');
}
function updateQuickActionBar() {
  const bar = els.quickActionBar;
  if (!bar) return;
  const widget = currentWidget();
  if (!widget || widget.props.locked || !state.page || suspended()) { qaHide(); return; }
  const sizeGroup = bar.querySelector('[data-qa-group="text"]');
  const sizeInput = bar.querySelector('[data-qa="size"]');
  const boldBtn = bar.querySelector('[data-qa="bold"]');
  const swatch = bar.querySelector('#qa-swatch');
  const hasFont = qaHasFont(widget);
  if (sizeGroup) sizeGroup.hidden = !hasFont;
  if (sizeInput && hasFont && document.activeElement !== sizeInput) {
    sizeInput.value = String(Math.round(widget.props.font_size ?? 36));
  }
  if (boldBtn) {
    boldBtn.hidden = !qaHasBold(widget);
    boldBtn.classList.toggle('active', !!(widget.props && widget.props.bold));
  }
  if (swatch) swatch.style.background = qaColorOf(widget);
  bar.querySelector('[data-qa="color"]').parentElement.hidden = !(qaColorKey(widget) in widget.props);
  bar.classList.remove('hidden');
}
function qaStepSize(widget, delta) {
  if (!qaHasFont(widget)) return;
  const current = Number(widget.props.font_size ?? 36);
  const next = Math.max(6, Math.min(400, Math.round(current + delta)));
  if (next === current) return;
  mutateWidget(widget.id, () => { widget.props.font_size = next; }, { render: true, history: true });
  renderWidgetProps();
  updateQuickActionBar();
}
function qaCommitSize(widget) {
  const input = els.quickActionBar?.querySelector('[data-qa="size"]');
  if (!input || !qaHasFont(widget)) return;
  const raw = Number(String(input.value).replace(/[^\d.-]/g, ''));
  if (!Number.isFinite(raw)) { input.value = String(Math.round(widget.props.font_size ?? 36)); return; }
  const next = Math.max(6, Math.min(400, Math.round(raw)));
  input.value = String(next);
  if (next === widget.props.font_size) return;
  mutateWidget(widget.id, () => { widget.props.font_size = next; }, { render: true, history: true });
  renderWidgetProps();
  updateQuickActionBar();
}
function qaApplyColor(widget, hex) {
  if (!/^#[0-9a-fA-F]{6}$/.test(hex)) return;
  const key = qaColorKey(widget);
  const value = hex.toUpperCase();
  mutateWidget(widget.id, () => { widget.props[key] = value; }, { render: true, history: true });
  renderWidgetProps();
  updateQuickActionBar();
}
function quickActionClick(event) {
  const btn = event.target.closest('[data-qa], [data-color]');
  if (!btn) return;
  const widget = currentWidget();
  if (!widget || !state.page) return;
  const qa = btn.dataset.qa;
  const page = state.page;
  if (btn.dataset.color) { qaApplyColor(widget, btn.dataset.color); qaClosePops(); return; }
  switch (qa) {
    case 'size-dec': qaStepSize(widget, -2); break;
    case 'size-inc': qaStepSize(widget, 2); break;
    case 'bold':
      if (!qaHasBold(widget)) break;
      mutateWidget(widget.id, () => { widget.props.bold = !widget.props.bold; }, { render: true, history: true });
      renderWidgetProps();
      updateQuickActionBar();
      break;
    case 'color': event.stopPropagation(); qaTogglePop('#qa-colors'); break;
    case 'more': event.stopPropagation(); qaTogglePop('#qa-menu'); break;
    case 'duplicate': cloneWidget(widget.id); break;
    case 'delete': deleteWidget(widget.id); break;
    case 'align-left':
    case 'align-center':
    case 'align-right':
    case 'align-top':
    case 'align-middle':
    case 'align-bottom':
      alignSelected(qa.slice(6));
      qaClosePops();
      renderWidgetProps();
      updateQuickActionBar();
      break;
    case 'bring-front':
      mutateWidget(widget.id, () => { widget.z = nextZ(page.widgets); }, { render: true, history: true });
      qaClosePops();
      break;
    case 'send-back':
      mutateWidget(widget.id, () => { widget.z = Math.min(...page.widgets.map((w) => w.z)) - 1; }, { render: true, history: true });
      qaClosePops();
      break;
    case 'copy-color': copySelectedColor(); qaClosePops(); break;
    case 'drag': break;
  }
}
function bindQuickBar() {
  const bar = els.quickActionBar;
  if (!bar) return;
  $('panel-widget-content').prepend(bar);
  const sizeInput = bar.querySelector('[data-qa="size"]');
  sizeInput?.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') { event.preventDefault(); sizeInput.blur(); }
    if (event.key === 'Escape') sizeInput.blur();
  });
  sizeInput?.addEventListener('change', () => { const w = currentWidget(); if (w) qaCommitSize(w); });
  sizeInput?.addEventListener('blur', () => { const w = currentWidget(); if (w) qaCommitSize(w); });
  bar.querySelector('[data-qa="color-input"]')?.addEventListener('change', (event) => {
    const w = currentWidget();
    if (w) { qaApplyColor(w, event.target.value); qaClosePops(); }
  });
  // 点击工具条以外的地方收起下拉层
  document.addEventListener('pointerdown', (event) => {
    if (!els.quickActionBar || els.quickActionBar.classList.contains('hidden')) return;
    if (!els.quickActionBar.contains(event.target)) qaClosePops();
  }, true);
}
function qaHide() {
  els.quickActionBar?.classList.add('hidden');
  qaClosePops();
}
initTheme();
initTooltips();
initLibraryGroups();
initPanelFolding();
bindEvents();
initialize();
