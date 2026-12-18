/**
 * geom.js —— 编辑器里所有可以被 node 单测的纯函数。
 *
 * 这个模块不碰 DOM、不碰网络、不依赖任何第三方库，只做：
 *   1. 坐标/尺寸约束与网格吸附
 *   2. 缩放比例换算（页面逻辑坐标 ↔ 屏幕像素）
 *   3. 8 个缩放手柄的命中判定与 resize 计算
 *   4. 拖动（含 Shift 轴向锁定）
 *   5. 撤销/重做栈
 *   6. #RGB / #RRGGBB / #RRGGBBAA 颜色拆分与合并
 *   7. 图层 z 排序、命中测试、组件描述等小工具
 *
 * 单元测试：node tools/test_editor_js.mjs
 */

/** 页面最小边长（与 src/schema.py 的 Page.normalized 一致）。 */
export const PAGE_MIN = 16;
/** 页面最大边长（与 src/schema.py 的 Page.normalized 一致）。 */
export const PAGE_MAX = 4096;
/** 组件最小宽高（与 src/schema.py 的 clamp_widget 一致）。 */
export const WIDGET_MIN = 4;
/** 8 个缩放手柄，顺序固定：四角 + 四边。 */
export const HANDLES = Object.freeze(['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w']);

/** 数值区间收敛。 */
export function clamp(value, min, max) {
  const n = Number(value);
  if (!Number.isFinite(n)) return min;
  return Math.min(max, Math.max(min, n));
}

/** 页面边长收敛到 16..4096 的整数；非法输入回落到 fallback。 */
export function clampPageSize(value, fallback = 480) {
  const n = Number(value);
  if (!Number.isFinite(n)) return clamp(fallback, PAGE_MIN, PAGE_MAX);
  return Math.round(clamp(n, PAGE_MIN, PAGE_MAX));
}

/**
 * 网格吸附。grid <= 1 时只保留两位小数（等价于不吸附）。
 * 负数按远离零的方向四舍五入，保证拖动到页面外时吸附结果可预期。
 */
export function snapValue(value, grid = 4) {
  const n = Number(value);
  if (!Number.isFinite(n)) return 0;
  const g = Number(grid);
  if (!(g > 1)) return Math.round(n * 100) / 100;
  return Math.round(n / g) * g;
}

/**
 * 计算「适应容器」的等比缩放。
 * 规则与需求一致：最大 100%（不放大），最小 10%（再小也保持 10%，允许滚动）。
 * 返回值向下取整到 0.1%，避免因为浮点误差出现 1px 溢出。
 */
export function computeScale(availW, availH, pageW, pageH, min = 0.1, max = 1) {
  const w = Number(pageW);
  const h = Number(pageH);
  if (!(w > 0) || !(h > 0)) return max;
  const aw = Math.max(0, Number(availW) || 0);
  const ah = Math.max(0, Number(availH) || 0);
  const raw = Math.min(aw / w, ah / h);
  if (!Number.isFinite(raw) || raw <= 0) return min;
  const floored = Math.floor(raw * 1000) / 1000;
  return clamp(floored, min, max);
}

/** 把盒子限制在页面内；尺寸不足最小值时抬到最小值。 */
export function clampBoxToPage(box, pageW, pageH, minSize = WIDGET_MIN) {
  const m = Math.max(1, Number(minSize) || WIDGET_MIN);
  const pw = Math.max(m, Number(pageW) || m);
  const ph = Math.max(m, Number(pageH) || m);
  const w = clamp(Number(box && box.w) || m, m, pw);
  const h = clamp(Number(box && box.h) || m, m, ph);
  const x = clamp(Number(box && box.x) || 0, 0, Math.max(0, pw - w));
  const y = clamp(Number(box && box.y) || 0, 0, Math.max(0, ph - h));
  return { x, y, w, h };
}

/** 由总位移判断 Shift 锁定轴：横向位移更大返回 'x'，否则 'y'；为零返回 null。 */
export function axisFromDelta(dx, dy) {
  const x = Number(dx) || 0;
  const y = Number(dy) || 0;
  if (x === 0 && y === 0) return null;
  return Math.abs(x) >= Math.abs(y) ? 'x' : 'y';
}

/**
 * 拖动位移：保持宽高不变，只改 x/y。
 * axis 为 'x'/'y' 时只允许该方向移动（Shift 锁定）；
 * grid > 1 时对结果位置吸附；最后限制在页面内。
 */
export function applyDrag(box, dx, dy, options = {}) {
  const axis = options.axis || null;
  const grid = Number(options.grid) || 0;
  const pageW = options.pageW === undefined ? Infinity : Number(options.pageW);
  const pageH = options.pageH === undefined ? Infinity : Number(options.pageH);
  let mx = Number(dx) || 0;
  let my = Number(dy) || 0;
  if (axis === 'x') my = 0;
  else if (axis === 'y') mx = 0;
  let x = (Number(box && box.x) || 0) + mx;
  let y = (Number(box && box.y) || 0) + my;
  if (grid > 1) {
    x = snapValue(x, grid);
    y = snapValue(y, grid);
  }
  const w = Math.max(WIDGET_MIN, Number(box && box.w) || WIDGET_MIN);
  const h = Math.max(WIDGET_MIN, Number(box && box.h) || WIDGET_MIN);
  const maxX = Number.isFinite(pageW) ? Math.max(0, pageW - w) : Infinity;
  const maxY = Number.isFinite(pageH) ? Math.max(0, pageH - h) : Infinity;
  return {
    x: Math.round(clamp(x, 0, maxX) * 100) / 100,
    y: Math.round(clamp(y, 0, maxY) * 100) / 100,
    w,
    h,
  };
}

/** 8 个手柄的中心点（页面逻辑坐标）。 */
export function handlePoints(box) {
  const x = Number(box && box.x) || 0;
  const y = Number(box && box.y) || 0;
  const w = Math.max(WIDGET_MIN, Number(box && box.w) || WIDGET_MIN);
  const h = Math.max(WIDGET_MIN, Number(box && box.h) || WIDGET_MIN);
  const cx = x + w / 2;
  const cy = y + h / 2;
  return [
    { id: 'nw', x, y },
    { id: 'n', x: cx, y },
    { id: 'ne', x: x + w, y },
    { id: 'e', x: x + w, y: cy },
    { id: 'se', x: x + w, y: y + h },
    { id: 's', x: cx, y: y + h },
    { id: 'sw', x, y: y + h },
    { id: 'w', x, y: cy },
  ];
}

/**
 * 手柄命中：在 tolerance（页面坐标）范围内找最近的角点。
 * tolerance 由调用方按「屏幕像素 / 缩放」换算，保证手感不随缩放变化。
 */
export function hitHandle(px, py, box, tolerance = 6) {
  const tol = Math.max(0, Number(tolerance) || 0);
  let best = null;
  let bestD = Infinity;
  for (const p of handlePoints(box)) {
    const dx = Math.abs((Number(px) || 0) - p.x);
    const dy = Math.abs((Number(py) || 0) - p.y);
    if (dx <= tol && dy <= tol) {
      const d = dx * dx + dy * dy;
      if (d < bestD) {
        bestD = d;
        best = p.id;
      }
    }
  }
  return best;
}

/**
 * 缩放手柄拖动计算。handle 决定拖动哪条边/哪个角：
 *   'nw' 同时改 left/top，'e' 只改 right，等等。
 * 约束顺序：网格吸附 → 最小尺寸 → 页面边界 → 再次保证最小尺寸。
 */
export function resizeBox(box, handle, dx, dy, options = {}) {
  const minSize = Math.max(1, Number(options.minSize) || WIDGET_MIN);
  const grid = Number(options.grid) || 0;
  const pageW = options.pageW === undefined ? Infinity : Number(options.pageW);
  const pageH = options.pageH === undefined ? Infinity : Number(options.pageH);
  const sw = Math.max(minSize, Number(box && box.w) || minSize);
  const sh = Math.max(minSize, Number(box && box.h) || minSize);
  let left = Number(box && box.x) || 0;
  let top = Number(box && box.y) || 0;
  let right = left + sw;
  let bottom = top + sh;

  const id = String(handle || '');
  const west = id.includes('w');
  const east = id.includes('e');
  const north = id.includes('n');
  const south = id.includes('s');
  if (!west && !east && !north && !south) return { x: left, y: top, w: sw, h: sh };

  const ddx = Number(dx) || 0;
  const ddy = Number(dy) || 0;
  if (west) left += ddx;
  if (east) right += ddx;
  if (north) top += ddy;
  if (south) bottom += ddy;

  if (grid > 1) {
    if (west) left = snapValue(left, grid);
    if (east) right = snapValue(right, grid);
    if (north) top = snapValue(top, grid);
    if (south) bottom = snapValue(bottom, grid);
  }

  if (right - left < minSize) {
    if (west) left = right - minSize;
    else right = left + minSize;
  }
  if (bottom - top < minSize) {
    if (north) top = bottom - minSize;
    else bottom = top + minSize;
  }

  if (west) left = Math.max(0, left);
  if (north) top = Math.max(0, top);
  if (east) right = Math.min(pageW, right);
  if (south) bottom = Math.min(pageH, bottom);

  if (west) left = Math.min(left, right - minSize);
  if (east) right = Math.max(right, left + minSize);
  if (north) top = Math.min(top, bottom - minSize);
  if (south) bottom = Math.max(bottom, top + minSize);
  if (Number.isFinite(pageW)) right = Math.min(right, pageW);
  if (Number.isFinite(pageH)) bottom = Math.min(bottom, pageH);

  const round = (v) => Math.round(v * 100) / 100;
  return {
    x: round(left),
    y: round(top),
    w: round(Math.max(minSize, right - left)),
    h: round(Math.max(minSize, bottom - top)),
  };
}

/**
 * 命中测试：从最上层（z 最大）开始找包含点的组件，返回组件 id 或 null。
 * z 相同时数组靠后的视为后绘制，优先命中。
 */
export function hitTestWidgets(widgets, px, py) {
  const x = Number(px) || 0;
  const y = Number(py) || 0;
  const order = (Array.isArray(widgets) ? widgets : [])
    .map((w, i) => ({ w, i }))
    .sort((a, b) => (Number(b.w.z) || 0) - (Number(a.w.z) || 0) || b.i - a.i);
  for (const { w } of order) {
    if (w.props?.locked) continue;
    const wx = Number(w.x) || 0;
    const wy = Number(w.y) || 0;
    const ww = Math.max(WIDGET_MIN, Number(w.w) || WIDGET_MIN);
    const wh = Math.max(WIDGET_MIN, Number(w.h) || WIDGET_MIN);
    if (x >= wx && x <= wx + ww && y >= wy && y <= wy + wh) return w.id;
  }
  return null;
}

// Both the server's active route and an exact device/revision receipt are required.
// A later delivery for the same page may already be a different edit.
export function screenMatches(page, screen) {
  const [width, height] = screen?.panel || [];
  if (![width, height, page?.width, page?.height].every(v => Number.isFinite(v) && v > 0)) return false;
  if ((width === height) !== (page.width === page.height)) return false;
  const serial = page.target?.serial;
  if (!serial) return true;
  if (serial.startsWith('model:')) return Boolean(screen.model) && serial === `model:${screen.model}`;
  return screen.serial === serial;
}
export function confirmedDelivery(saved, page, screens) {
  if (!page?.id || !Number.isSafeInteger(saved?.revision) || saved.revision < 0) return false;
  const route = saved.livePages?.[page.width === page.height ? 'square' : 'tall'];
  if (route?.id !== page.id || !Array.isArray(screens)) return false;
  return screens.some(s => s?.connected && !s.paused && !s.error && screenMatches(page, s) && screenMatches(route, s)
    && s.delivered?.[0] === page.id && s.delivered[1] === saved.revision);
}

/** 新组件在页面中央放置，尺寸超出版面时缩到版面大小。 */
export function centerPlacement(pageW, pageH, w, h) {
  const pw = Math.max(WIDGET_MIN, Number(pageW) || WIDGET_MIN);
  const ph = Math.max(WIDGET_MIN, Number(pageH) || WIDGET_MIN);
  const width = clamp(Number(w) || WIDGET_MIN, WIDGET_MIN, pw);
  const height = clamp(Number(h) || WIDGET_MIN, WIDGET_MIN, ph);
  return {
    x: Math.round((pw - width) / 2),
    y: Math.round((ph - height) / 2),
    w: width,
    h: height,
  };
}

/** 按 z 稳定排序并重新编号 0..n-1，返回新数组（不修改入参）。 */
export function normalizeZ(widgets) {
  return (Array.isArray(widgets) ? widgets : [])
    .map((w, i) => ({ w, i }))
    .sort((a, b) => (Number(a.w.z) || 0) - (Number(b.w.z) || 0) || a.i - b.i)
    .map(({ w }, index) => ({ ...w, z: index }));
}

/** 下一个可用的 z（空数组时为 0）。 */
export function nextZ(widgets) {
  return (Array.isArray(widgets) ? widgets : []).reduce(
    (m, w) => Math.max(m, Number(w && w.z) || 0),
    -1,
  ) + 1;
}

/**
 * 图层上移/下移。delta 为正 = 更靠上层（z 更大）。
 * 先按 z 归一化，再交换位置，最后重新编号。
 */
export function reorderWidget(widgets, id, delta) {
  const arranged = normalizeZ(widgets);
  const index = arranged.findIndex((w) => w.id === id);
  if (index < 0) return { widgets: arranged, moved: false };
  const to = clamp(index + (Number(delta) || 0), 0, arranged.length - 1);
  if (to === index) return { widgets: arranged, moved: false };
  const [item] = arranged.splice(index, 1);
  arranged.splice(to, 0, item);
  // 按插入后的顺序重新编号：此时 z 值已被打乱，不能再按旧 z 排序。
  return {
    widgets: arranged.map((w, position) => ({ ...w, z: position })),
    moved: true,
  };
}

/**
 * 撤销/重做栈。
 *   push(snapshot) —— 在一次修改「之前」把当前完整页面快照压入撤销栈。
 *   undo(current)  —— 取出上一步快照，同时把 current 压入重做栈；没有可撤销时返回 null。
 *   redo(current)  —— 反向操作。
 * 栈保存的是深拷贝后的普通 JSON 对象，由调用方负责克隆。
 */
export function createHistory(limit = 100) {
  const cap = Math.max(1, Math.floor(Number(limit) || 100));
  let undoStack = [];
  let redoStack = [];
  return {
    push(snapshot) {
      undoStack.push(snapshot);
      if (undoStack.length > cap) undoStack.shift();
      redoStack = [];
    },
    undo(current) {
      if (undoStack.length === 0) return null;
      const prev = undoStack.pop();
      redoStack.push(current);
      return prev;
    },
    redo(current) {
      if (redoStack.length === 0) return null;
      const next = redoStack.pop();
      undoStack.push(current);
      return next;
    },
    canUndo() {
      return undoStack.length > 0;
    },
    canRedo() {
      return redoStack.length > 0;
    },
    clear() {
      undoStack = [];
      redoStack = [];
    },
    get undoLength() {
      return undoStack.length;
    },
    get redoLength() {
      return redoStack.length;
    },
  };
}

const HEX_RE = /^#?([0-9a-f]{3}|[0-9a-f]{4}|[0-9a-f]{6}|[0-9a-f]{8})$/i;

/**
 * 把任意合法 hex 规范成 #RRGGBB 或 #RRGGBBAA（大写）。
 *   #RGB → #RRGGBB
 *   #RGBA → #RRGGBBAA
 * 非法返回 null。后端 schema.HEX_RE 只接受 3/6/8 位，4 位在这里统一展开成 8 位。
 */
export function normalizeHex(value) {
  if (typeof value !== 'string') return null;
  const m = value.trim().match(HEX_RE);
  if (!m) return null;
  let hex = m[1].toLowerCase();
  if (hex.length === 3) {
    hex = hex.split('').map((c) => c + c).join('');
  } else if (hex.length === 4) {
    hex = hex.split('').map((c) => c + c).join('');
  }
  return ('#' + hex).toUpperCase();
}

/**
 * 拆成「颜色控件能吃的 6 位 RGB」+ alpha。
 * 颜色控件 input[type=color] 不支持 alpha，所以 8 位色必须这样拆。
 */
export function splitColor(value, fallback = '#000000') {
  let norm = normalizeHex(value);
  if (!norm) norm = normalizeHex(fallback);
  if (!norm) norm = '#000000';
  let hex = norm.slice(1);
  let alpha = 255;
  if (hex.length === 8) {
    alpha = parseInt(hex.slice(6, 8), 16);
    hex = hex.slice(0, 6);
  }
  return { rgb: '#' + hex, alpha };
}

/**
 * 合并 RGB 与 alpha。alpha >= 255 输出 6 位，否则输出 8 位 #RRGGBBAA。
 * 这样普通颜色不会莫名变成 8 位，带透明度的颜色也不会丢 alpha。
 */
export function joinColor(rgb, alpha = 255) {
  const base = splitColor(rgb).rgb;
  const n = Math.round(Number(alpha));
  const a = Number.isFinite(n) ? clamp(n, 0, 255) : 255;
  if (a >= 255) return base;
  return base + a.toString(16).toUpperCase().padStart(2, '0');
}

/** 绑定值格式化：「23.4%」「55℃」「21:30」。 */
export function formatBindingValue(key, value, bindings = {}) {
  if (key === 'none') return '—';
  if (value === null || value === undefined || value === '') return '—';
  const meta = bindings && bindings[key];
  const unit = (meta && meta.unit) || '';
  if (typeof value === 'number' && Number.isFinite(value)) {
    let text;
    if (Number.isInteger(value)) text = String(value);
    else {
      text = value.toFixed(1);
      if (text.endsWith('.0')) text = text.slice(0, -2);
    }
    return text + unit;
  }
  return String(value) + unit;
}

/**
 * 图层列表的第二行描述。优先显示绑定数据的中文名，其次固定文字、图片文件名、
 * 卡片标题，最后回退到 z。全部由数据驱动，不针对具体组件硬编码表单。
 */
export function describeWidget(widget, bindings = {}) {
  const props = (widget && widget.props) || {};
  const bind = props.bind;
  if (bind && bind !== 'none' && bindings && bindings[bind] && bindings[bind].label) {
    return bindings[bind].label;
  }
  if (typeof props.text === 'string' && props.text.trim()) return props.text.trim();
  if (typeof props.title === 'string' && props.title.trim()) return props.title.trim();
  if (typeof props.path === 'string' && props.path.trim()) {
    const parts = props.path.split(/[\\/]/);
    return parts[parts.length - 1];
  }
  if (bind === 'none') return '固定内容';
  return 'z' + (Number(widget && widget.z) || 0);
}

/** 「宽 × 高 px」文本。 */
export function sizeText(w, h) {
  return `${Math.round(Number(w) || 0)} × ${Math.round(Number(h) || 0)} px`;
}
