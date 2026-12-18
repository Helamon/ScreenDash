#!/usr/bin/env node
/**
 * 编辑器前端自测（无需浏览器、无需第三方依赖）。
 *
 *   node tools/test_editor_js.mjs            # 纯函数 + 静态资源 + mock 接口
 *   node tools/test_editor_js.mjs --serve    # 只启动 mock 服务，供手动/无头浏览器检查
 *
 * 覆盖：
 *   1. geom.js 全部可测纯函数（吸附、缩放、手柄、resize、撤销栈、颜色拆分合并等）
 *   2. index.html / editor.js / editor.css / geom.js 的引用完整性与 id 对应关系
 *   3. 一个最小 mock 服务器：静态文件 + 契约里的全部 JSON 接口，确认无 404
 *   4. 若本机有 Edge/Chrome，额外用无头浏览器加载页面并检查渲染结果
 */
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { spawn, spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, existsSync, rmSync, openSync, closeSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, '..');
const web = path.join(root, 'src', 'web');

let checks = 0;
async function check(name, fn) {
  await fn();
  checks += 1;
  console.log(`  \u2713 ${name}`);
}
function section(title) {
  console.log(`\n${title}`);
}

// ---------------------------------------------------------------- 载入 geom.js
// 项目没有 package.json，直接 import .js 会被 node 当成 CommonJS；
// 这里把源码转成 data: URL 再 import，浏览器里仍然是普通 ES 模块。
const geomSource = readFileSync(path.join(web, 'geom.js'), 'utf8');
const geomUrl = `data:text/javascript;base64,${Buffer.from(geomSource, 'utf8').toString('base64')}`;
const geom = await import(geomUrl);
const {
  PAGE_MIN, PAGE_MAX, WIDGET_MIN, HANDLES, clamp, clampPageSize, snapValue, computeScale,
  clampBoxToPage, axisFromDelta, applyDrag, handlePoints, hitHandle, resizeBox, hitTestWidgets,
  centerPlacement, normalizeZ, nextZ, reorderWidget, createHistory, normalizeHex, splitColor,
  joinColor, formatBindingValue, describeWidget, sizeText, screenMatches, confirmedDelivery,
} = geom;

// ---------------------------------------------------------------- 纯函数测试
section('geom.js 纯函数');

await check('clamp 收敛数值，非法输入回落到 min', () => {
  assert.equal(clamp(5, 0, 10), 5);
  assert.equal(clamp(-5, 0, 10), 0);
  assert.equal(clamp(15, 0, 10), 10);
  assert.equal(clamp('abc', 3, 9), 3);
});

await check('clampPageSize 取整并限制在 16..4096', () => {
  assert.equal(PAGE_MIN, 16);
  assert.equal(PAGE_MAX, 4096);
  assert.equal(clampPageSize(480), 480);
  assert.equal(clampPageSize(10), 16);
  assert.equal(clampPageSize(9999), 4096);
  assert.equal(clampPageSize(100.6), 101);
  assert.equal(clampPageSize('oops', 360), 360);
});

await check('snapValue 按网格吸附，grid<=1 时保留两位小数', () => {
  assert.equal(snapValue(13, 4), 12);
  assert.equal(snapValue(14, 4), 16);
  assert.equal(snapValue(13, 10), 10);
  assert.equal(snapValue(-6, 4), -4);
  assert.equal(snapValue(1.234, 0), 1.23);
  assert.equal(snapValue('x', 4), 0);
});

await check('computeScale 等比适应、最大 100%、最小 10%', () => {
  assert.equal(computeScale(960, 960, 480, 480), 1);
  assert.equal(computeScale(480, 480, 480, 480), 1);
  assert.equal(computeScale(100, 100, 480, 480), 0.208);
  assert.equal(computeScale(10, 10, 480, 480), 0.1);
  assert.equal(computeScale(0, 0, 480, 480), 0.1);
  assert.equal(computeScale(500, 500, 0, 0), 1);
  assert.equal(computeScale(500, 500, 360, 960), 0.52);
});

await check('clampBoxToPage 把盒子收回页面并抬到最小尺寸', () => {
  assert.deepEqual(clampBoxToPage({ x: -20, y: 900, w: 50, h: 50 }, 480, 480), { x: 0, y: 430, w: 50, h: 50 });
  assert.deepEqual(clampBoxToPage({ x: 10, y: 10, w: 999, h: 999 }, 480, 480), { x: 0, y: 0, w: 480, h: 480 });
  assert.deepEqual(clampBoxToPage({ x: 0, y: 0, w: 1, h: 1 }, 480, 480), { x: 0, y: 0, w: WIDGET_MIN, h: WIDGET_MIN });
});

await check('axisFromDelta 判断 Shift 锁定轴', () => {
  assert.equal(axisFromDelta(10, 3), 'x');
  assert.equal(axisFromDelta(3, 10), 'y');
  assert.equal(axisFromDelta(5, 5), 'x');
  assert.equal(axisFromDelta(0, 0), null);
});

await check('applyDrag 移动、Shift 轴向锁定、网格吸附与页面边界', () => {
  assert.deepEqual(applyDrag({ x: 10, y: 20, w: 50, h: 30 }, 7, 5), { x: 17, y: 25, w: 50, h: 30 });
  assert.deepEqual(applyDrag({ x: 10, y: 20, w: 50, h: 30 }, 7, 5, { axis: 'x' }), { x: 17, y: 20, w: 50, h: 30 });
  assert.deepEqual(applyDrag({ x: 10, y: 20, w: 50, h: 30 }, -100, 5, { pageW: 480, pageH: 480 }), { x: 0, y: 25, w: 50, h: 30 });
  assert.deepEqual(applyDrag({ x: 13, y: 13, w: 50, h: 30 }, 0, 0, { grid: 4 }), { x: 12, y: 12, w: 50, h: 30 });
});

await check('handlePoints 返回 8 个手柄且位置正确', () => {
  const points = handlePoints({ x: 10, y: 20, w: 100, h: 60 });
  assert.equal(points.length, 8);
  assert.deepEqual(points.map((p) => p.id), [...HANDLES]);
  assert.deepEqual(points.find((p) => p.id === 'nw'), { id: 'nw', x: 10, y: 20 });
  assert.deepEqual(points.find((p) => p.id === 'se'), { id: 'se', x: 110, y: 80 });
  assert.deepEqual(points.find((p) => p.id === 'n'), { id: 'n', x: 60, y: 20 });
});

await check('hitHandle 命中最近手柄、超出容差返回 null', () => {
  const box = { x: 10, y: 20, w: 100, h: 60 };
  assert.equal(hitHandle(10, 20, box, 8), 'nw');
  assert.equal(hitHandle(110, 80, box, 8), 'se');
  assert.equal(hitHandle(60, 20, box, 8), 'n');
  assert.equal(hitHandle(60, 50, box, 8), null);
  assert.equal(hitHandle(200, 200, box, 8), null);
});

await check('resizeBox 四角/四边缩放与最小尺寸、页面边界', () => {
  const box = { x: 10, y: 10, w: 50, h: 50 };
  assert.deepEqual(resizeBox(box, 'se', 10, 10), { x: 10, y: 10, w: 60, h: 60 });
  assert.deepEqual(resizeBox(box, 'nw', 10, 10), { x: 20, y: 20, w: 40, h: 40 });
  assert.deepEqual(resizeBox(box, 'e', 20, 0), { x: 10, y: 10, w: 70, h: 50 });
  assert.deepEqual(resizeBox(box, 'n', 0, -20), { x: 10, y: 0, w: 50, h: 60 });
  assert.deepEqual(resizeBox(box, 'e', -100, 0), { x: 10, y: 10, w: WIDGET_MIN, h: 50 });
  assert.deepEqual(resizeBox(box, 'se', 1000, 1000, { pageW: 100, pageH: 100 }), { x: 10, y: 10, w: 90, h: 90 });
});

await check('hitTestWidgets 按 z 从上到下命中', () => {
  const widgets = [
    { id: 'a', x: 0, y: 0, w: 100, h: 100, z: 1 },
    { id: 'b', x: 0, y: 0, w: 100, h: 100, z: 2 },
    { id: 'c', x: 200, y: 200, w: 20, h: 20, z: 0 },
  ];
  assert.equal(hitTestWidgets(widgets, 50, 50), 'b');
  assert.equal(hitTestWidgets(widgets, 210, 210), 'c');
  assert.equal(hitTestWidgets(widgets, 150, 150), null);
  assert.equal(hitTestWidgets([], 1, 1), null);
});

await check('锁定图层允许点选下层，不可命中锁定对象', () => {
  const base = { id: 'base', z: 1, x: 0, y: 0, w: 100, h: 100 };
  const lock = { ...base, id: 'top', z: 2, props: { locked: true } };
  assert.equal(hitTestWidgets([base, lock], 10, 10), 'base');
  assert.equal(hitTestWidgets([lock], 10, 10), null);
});

await check('USB 确认必须同时匹配活动作品、面板形状、设备和确切版本', () => {
  const page = { id: 'p1', width: 960, height: 360, target: { serial: 'case' } };
  const saved = { revision: 12, livePages: { tall: page } };
  const device = { connected: true, serial: 'case', model: 'MCVKC03', panel: [360, 960], delivered: ['p1', 12] };
  assert.ok(confirmedDelivery(saved, page, [device]));
  for (const fault of [{ delivered: ['p1', 11] }, { delivered: ['p1', 13] }, { delivered: ['p2', 12] },
    { delivered: undefined }, { serial: 'other' }, { panel: [480, 480] }, { panel: null }, { connected: false }, { paused: true }]) {
    assert.equal(confirmedDelivery(saved, page, [{ ...device, ...fault }]), false);
  }
  assert.equal(confirmedDelivery({ revision: 12, livePages: { square: page } }, page, [device]), false);
  assert.equal(confirmedDelivery({ revision: 12, livePages: { tall: { ...page, id: 'p2' } } }, page, [device]), false);
  assert.equal(confirmedDelivery({ revision: 12 }, page, [device]), false);
  assert.ok(screenMatches({ ...page, target: { serial: 'model:MCVKC03' } }, device));
  assert.equal(screenMatches({ ...page, target: { serial: 'model:VMAXB01' } }, device), false);
  assert.ok(screenMatches({ ...page, target: {} }, device));
});

await check('centerPlacement 居中放置并限制在页面内', () => {
  assert.deepEqual(centerPlacement(480, 480, 100, 40), { x: 190, y: 220, w: 100, h: 40 });
  assert.deepEqual(centerPlacement(480, 480, 999, 999), { x: 0, y: 0, w: 480, h: 480 });
  assert.deepEqual(centerPlacement(360, 960, 360, 100), { x: 0, y: 430, w: 360, h: 100 });
});

await check('normalizeZ 稳定排序并重新编号 0..n-1', () => {
  const result = normalizeZ([
    { id: 'a', z: 5 },
    { id: 'b', z: 1 },
    { id: 'c', z: 3 },
  ]);
  assert.deepEqual(result.map((w) => w.id), ['b', 'c', 'a']);
  assert.deepEqual(result.map((w) => w.z), [0, 1, 2]);
});

await check('nextZ 给出下一个层级', () => {
  assert.equal(nextZ([]), 0);
  assert.equal(nextZ([{ z: 0 }, { z: 4 }]), 5);
  assert.equal(nextZ([{ z: 2 }, { z: 7 }]), 8);
});

await check('reorderWidget 上移/下移/边界', () => {
  const widgets = [
    { id: 'a', z: 0 }, { id: 'b', z: 1 }, { id: 'c', z: 2 },
  ];
  const up = reorderWidget(widgets, 'b', 1);
  assert.equal(up.moved, true);
  assert.deepEqual(up.widgets.map((w) => w.id), ['a', 'c', 'b']);
  const down = reorderWidget(widgets, 'a', -1);
  assert.equal(down.moved, false);
  const top = reorderWidget(widgets, 'c', 5);
  assert.equal(top.moved, false);
  assert.equal(reorderWidget(widgets, 'nope', 1).moved, false);
});

await check('createHistory 撤销/重做/清空/容量上限', () => {
  const history = createHistory(3);
  history.push({ n: 1 });
  history.push({ n: 2 });
  assert.equal(history.undoLength, 2);
  assert.equal(history.canUndo(), true);
  assert.deepEqual(history.undo({ n: 3 }), { n: 2 });
  assert.equal(history.canRedo(), true);
  assert.deepEqual(history.redo({ n: 2 }), { n: 3 });
  history.push({ n: 4 });
  history.push({ n: 5 });
  history.push({ n: 6 });
  assert.equal(history.undoLength, 3);
  history.clear();
  assert.equal(history.canUndo(), false);
  assert.equal(history.undo({}), null);
});

await check('normalizeHex 支持 3/4/6/8 位并拒绝非法值', () => {
  assert.equal(normalizeHex('#abc'), '#AABBCC');
  assert.equal(normalizeHex('f0a8'), '#FF00AA88');
  assert.equal(normalizeHex('#11223344'), '#11223344');
  assert.equal(normalizeHex('#12345'), null);
  assert.equal(normalizeHex(''), null);
  assert.equal(normalizeHex(null), null);
});

await check('splitColor 拆出 6 位 RGB 与 alpha（4 位先展开）', () => {
  assert.deepEqual(splitColor('#11223344'), { rgb: '#112233', alpha: 68 });
  assert.deepEqual(splitColor('#abc'), { rgb: '#AABBCC', alpha: 255 });
  assert.deepEqual(splitColor('#f0a8'), { rgb: '#FF00AA', alpha: 136 });
  assert.deepEqual(splitColor('12345', '#123456'), { rgb: '#123456', alpha: 255 });
});

await check('joinColor 合并 alpha，255 时保持 6 位', () => {
  assert.equal(joinColor('#112233', 68), '#11223344');
  assert.equal(joinColor('#112233', 255), '#112233');
  assert.equal(joinColor('#abc', 0), '#AABBCC00');
  assert.equal(joinColor('#112233', 300), '#112233');
});

await check('formatBindingValue 处理 none、整数、小数与单位', () => {
  const bindings = { cpu: { unit: '%' }, gpu: { unit: '℃' } };
  assert.equal(formatBindingValue('none', 1), '—');
  assert.equal(formatBindingValue('cpu', null, bindings), '—');
  assert.equal(formatBindingValue('cpu', 23, bindings), '23%');
  assert.equal(formatBindingValue('cpu', 23.46, bindings), '23.5%');
  assert.equal(formatBindingValue('gpu', 55, bindings), '55℃');
  assert.equal(formatBindingValue('time', '21:30', {}), '21:30');
});

await check('describeWidget 优先显示绑定名，再回退到文字/文件名/z', () => {
  const bindings = { cpu: { label: 'CPU 占用率' } };
  assert.equal(describeWidget({ props: { bind: 'cpu' }, z: 1 }, bindings), 'CPU 占用率');
  assert.equal(describeWidget({ props: { text: '  Hello  ' }, z: 1 }), 'Hello');
  assert.equal(describeWidget({ props: { path: 'assets/dir/pic.png' }, z: 1 }), 'pic.png');
  assert.equal(describeWidget({ props: { bind: 'none' }, z: 1 }), '固定内容');
  assert.equal(describeWidget({ props: {}, z: 3 }), 'z3');
});

await check('sizeText 输出「宽 × 高 px」', () => {
  assert.equal(sizeText(480, 480), '480 × 480 px');
  assert.equal(sizeText(360.4, 960.6), '360 × 961 px');
  assert.equal(sizeText(undefined, null), '0 × 0 px');
});

await check('HANDLES 顺序为四角 + 四边', () => {
  assert.deepEqual([...HANDLES], ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w']);
});

// ---------------------------------------------------------------- 静态资源
section('静态资源与 id 完整性');

const html = readFileSync(path.join(web, 'index.html'), 'utf8');
const css = readFileSync(path.join(web, 'editor.css'), 'utf8');
const js = readFileSync(path.join(web, 'editor.js'), 'utf8');

await check('index.html 引用 editor.css 与 editor.js（module）', () => {
  assert.match(html, /href="\.\/editor\.css(\?[^"]*)?"/);
  assert.match(html, /<script[^>]+type="module"[^>]+src="\.\/editor\.js(\?[^"]*)?"/);
});

await check('editor.js 从 ./geom.js 导入，且四个文件都不为空', () => {
  assert.match(js, /from '\.\/geom\.js'/);
  for (const file of ['index.html', 'editor.css', 'editor.js', 'geom.js']) {
    assert.ok(readFileSync(path.join(web, file)).length > 0, `${file} 不应为空`);
  }
});

await check('editor.js 通过 $() 引用的每个 id 都存在于 index.html', () => {
  const htmlIds = new Set([...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]));
  const used = [...js.matchAll(/\$\('([^']+)'\)/g)].map((m) => m[1]);
  const missing = [...new Set(used)].filter((id) => !htmlIds.has(id));
  assert.deepEqual(missing, [], `缺少的 id: ${missing.join(', ')}`);
});

await check('editor.css 使用约定配色', () => {
  const upper = css.toUpperCase();
  for (const color of ['#101215', '#191C20', '#333940', '#66E2C2', '#092019', '#F2F5F7', '#9DA8B5']) {
    assert.ok(upper.includes(color), `缺少颜色 ${color}`);
  }
});

await check('index.html 没有外链资源（不联网、不用 CDN）', () => {
  const refs = [...html.matchAll(/(?:src|href)="([^"]+)"/g)].map((m) => m[1]);
  const external = refs.filter((ref) => /^(https?:)?\/\//i.test(ref));
  assert.deepEqual(external, []);
});

// ---------------------------------------------------------------- mock 服务器
section('mock 接口与页面资源（无 404）');

const schema = {
  widgetTypes: {
    text: {
      label: '文本', size: [120, 40],
      fields: [
        { key: 'bind', label: '绑定数据', type: 'bind', default: 'none' },
        { key: 'text', label: '固定文字', type: 'text', default: 'Hello' },
        { key: 'color', label: '颜色', type: 'color', default: '#22D3EEFF' },
        { key: 'size', label: '字号', type: 'int', default: 20, min: 8, max: 96 },
        { key: 'bold', label: '加粗', type: 'bool', default: true },
        { key: 'align', label: '对齐', type: 'enum', default: 'left', options: ['left', 'center', 'right'] },
      ],
    },
    image: {
      label: '图片', size: [120, 120],
      fields: [{ key: 'path', label: '图片文件', type: 'path', default: '' }],
    },
  },
  bindings: {
    none: { label: '（不绑定）', group: '系统', unit: '' },
    cpu: { label: 'CPU 占用率', group: 'CPU', unit: '%' },
    gpu: { label: 'GPU 占用率', group: 'GPU', unit: '%' },
  },
  textBindings: { cpu: 'CPU 占用率' },
  backgroundTypes: ['纯色', '渐变', '图片', '动图'],
  fitModes: ['contain', 'cover', 'stretch', 'tile'],
  backgroundDefault: { type: '渐变', color: '#0B0E1A', color2: '#04060E', path: '', fit: 'cover', opacity: 255, dim: 0 },
  targetDefault: { serial: '', rotate: 0, color: 'uyvy', fps: 30 },
};
const page = {
  id: 'p1', name: '冷头屏', width: 480, height: 480,
  background: { type: '渐变', color: '#0B0E1A', color2: '#04060E', path: '', fit: 'cover', opacity: 255, dim: 0 },
  target: { serial: 'SCREEN-1', rotate: 0, color: 'uyvy', fps: 30 },
  widgets: [],
};
const tallPage = {
  ...page, id: 'p2', name: '机箱屏', width: 360, height: 960,
  target: { serial: 'SCREEN-2', rotate: 0, color: 'bgr888', fps: 30 },
};
let pages = [page, tallPage];
const requests = [];
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64');

function sendJson(res, status, value) {
  const body = Buffer.from(JSON.stringify(value));
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Content-Length': body.length });
  res.end(body);
}
function readBody(req) {
  return new Promise((resolve) => {
    const chunks = [];
    req.on('data', (chunk) => chunks.push(chunk));
    req.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')));
  });
}

const server = createServer(async (req, res) => {
  const url = new URL(req.url, 'http://127.0.0.1');
  requests.push({ method: req.method, path: url.pathname, status: 0 });
  const entry = requests[requests.length - 1];
  try {
    if (url.pathname === '/') {
      const body = readFileSync(path.join(web, 'index.html'));
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      res.end(body); entry.status = 200; return;
    }
    if (['/editor.js', '/editor.css', '/geom.js', '/studio.js', '/studio.css', '/studio-media.js', '/studio-pair.js', '/studio-themes.js', '/screendash.svg'].includes(url.pathname)) {
      const file = url.pathname.slice(1);
      const type = file.endsWith('.svg') ? 'image/svg+xml' : file.endsWith('.css') ? 'text/css; charset=utf-8' : 'text/javascript; charset=utf-8';
      const body = readFileSync(path.join(web, file));
      res.writeHead(200, { 'Content-Type': type });
      res.end(body); entry.status = 200; return;
    }
    if (url.pathname === '/api/bootstrap') {
      sendJson(res, 200, {
        schema, pages, currentId: 'p1', revision: 1, draftIds: [], previousPages: {},
        livePages: { square: page, tall: tallPage }, library: { favorites: [], hidden: [] },
        themes: { tide: { square: page, tall: tallPage } },
        screens: [
          { index: 0, serial: 'SCREEN-1', model: 'VMAXB01', panel: [480, 480] },
          { index: 1, serial: 'SCREEN-2', model: 'MCVKC03', panel: [360, 960] },
        ],
        assets: [], data: { cpu: 23, gpu: 7 },
      });
      entry.status = 200; return;
    }
    if (url.pathname === '/api/data') { sendJson(res, 200, { cpu: 26, gpu: 8 }); entry.status = 200; return; }
    if (url.pathname === '/api/preview') {
      await readBody(req);
      res.writeHead(200, { 'Content-Type': 'image/png' });
      res.end(PNG); entry.status = 200; return;
    }
    if (url.pathname === '/api/save') {
      const body = JSON.parse(await readBody(req) || '{}');
      if (!body.page) throw new Error('缺少 page');
      pages = pages.map((item) => (item.id === body.page.id ? body.page : item));
      sendJson(res, 200, { ok: true, pages, currentId: body.page.id });
      entry.status = 200; return;
    }
    if (url.pathname === '/api/pages') {
      const body = JSON.parse(await readBody(req) || '{}');
      if (body.action === 'create') {
        const tall = body.template === 'tall';
        pages = [...pages, {
          ...page, id: `p${pages.length + 1}`, name: body.name || '新页面',
          width: tall ? 360 : 480, height: tall ? 960 : 480,
        }];
        sendJson(res, 200, { ok: true, pages, currentId: pages[pages.length - 1].id });
      } else if (body.action === 'duplicate') {
        pages = [...pages, { ...pages.find((item) => item.id === body.id), id: `p${pages.length + 1}`, name: '副本' }];
        sendJson(res, 200, { ok: true, pages, currentId: pages[pages.length - 1].id });
      } else if (body.action === 'delete') {
        pages = pages.filter((item) => item.id !== body.id);
        sendJson(res, 200, { ok: true, pages, currentId: pages[0].id });
      } else if (body.action === 'rename') {
        pages = pages.map((item) => (item.id === body.id ? { ...item, name: body.name } : item));
        sendJson(res, 200, { ok: true, pages, currentId: body.id });
      } else if (body.action === 'assign') {
        pages = pages.map((item) => (item.id === body.id ? { ...item, target: { ...item.target, serial: body.serial } } : item));
        sendJson(res, 200, { ok: true, pages, currentId: body.id });
      } else {
        sendJson(res, 400, { error: '未知 action' });
      }
      entry.status = 200; return;
    }
    if (url.pathname === '/api/upload') {
      const raw = await readBody(req);
      const name = decodeURIComponent(req.headers['x-filename'] || 'upload.bin');
      if (!raw.length) throw new Error('空文件');
      sendJson(res, 200, { ok: true, path: `assets/${name}` });
      entry.status = 200; return;
    }
    if (url.pathname === '/api/reload') { sendJson(res, 200, { ok: true }); entry.status = 200; return; }
    if (url.pathname === '/api/status') {
      sendJson(res, 200, {
        pusher: {
          running: true, fps: 29.8, frames: 1234, errors: 0,
          screens: [
            { connected: true, serial: 'SCREEN-1', model: 'VMAXB01', panel: [480, 480], fps: 29.8, sent: 1234 },
            { connected: true, serial: 'SCREEN-2', model: 'MCVKC03', panel: [360, 960], fps: 30, sent: 1200 },
          ],
        },
        version: 'test',
      });
      entry.status = 200; return;
    }
    sendJson(res, 404, { error: 'not found' });
    entry.status = 404;
  } catch (error) {
    sendJson(res, 500, { error: error.message });
    entry.status = 500;
  }
});

await new Promise((resolve) => server.listen(Number(process.env.EDITOR_MOCK_PORT) || 0, '127.0.0.1', resolve));
const base = `http://127.0.0.1:${server.address().port}`;
console.log(`  mock 服务：${base}`);

if (process.argv.includes('--serve')) {
  console.log('  按 Ctrl+C 结束。');
} else {
  const fetchStatus = async (url) => {
    const response = await fetch(url);
    return { status: response.status, type: response.headers.get('content-type') || '' };
  };

  await check('GET / 返回 HTML 且加载 editor.js', async () => {
    const result = await fetchStatus(`${base}/`);
    assert.equal(result.status, 200);
    assert.match(result.type, /text\/html/);
    const body = await (await fetch(`${base}/`)).text();
    assert.match(body, /editor\.js/);
  });

  await check('编辑器静态资源全部 200（index/css/js/geom）', async () => {
    for (const [url, type] of [
      ['/editor.js', /javascript/], ['/geom.js', /javascript/], ['/editor.css', /text\/css/],
      ['/screendash.svg', /image\/svg\+xml/],
      ['/studio.js', /javascript/], ['/studio-media.js', /javascript/], ['/studio-pair.js', /javascript/], ['/studio-themes.js', /javascript/], ['/studio.css', /text\/css/],
    ]) {
      const result = await fetchStatus(`${base}${url}`);
      assert.equal(result.status, 200, `${url} 应返回 200`);
      assert.match(result.type, type, `${url} 的 Content-Type 不符`);
    }
  });

  await check('页面里引用的每个相对资源都返回 200', async () => {
    const refs = [...html.matchAll(/(?:src|href)="([^"]+)"/g)]
      .map((m) => m[1])
      .filter((ref) => !/^(#|data:|https?:|\/\/)/i.test(ref));
    for (const ref of refs) {
      const response = await fetch(new URL(ref, `${base}/`));
      assert.equal(response.status, 200, `${ref} 返回 ${response.status}`);
    }
  });

  await check('bootstrap 返回 schema / pages / screens / data', async () => {
    const bootstrap = await (await fetch(`${base}/api/bootstrap`)).json();
    assert.ok(bootstrap.schema.widgetTypes.text);
    assert.equal(bootstrap.pages.length, 2);
    assert.equal(bootstrap.screens.length, 2);
    assert.equal(typeof bootstrap.data.cpu, 'number');
  });

  await check('preview 返回 PNG 二进制', async () => {
    const response = await fetch(`${base}/api/preview`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ page }),
    });
    assert.equal(response.status, 200);
    assert.match(response.headers.get('content-type'), /image\/png/);
    const bytes = new Uint8Array(await response.arrayBuffer());
    assert.ok(bytes.length > 0 && bytes[0] === 0x89, 'PNG 魔数不对');
  });

  await check('save / pages / upload / reload / status 接口可用', async () => {
    const saved = await (await fetch(`${base}/api/save`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ page }),
    })).json();
    assert.equal(saved.ok, true);
    const renamed = await (await fetch(`${base}/api/pages`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'rename', id: 'p1', name: '机箱屏改名' }),
    })).json();
    assert.equal(renamed.pages.find((item) => item.id === 'p1').name, '机箱屏改名');
    const uploaded = await (await fetch(`${base}/api/upload`, {
      method: 'POST', headers: { 'X-Filename': encodeURIComponent('测试 图.png') }, body: PNG,
    })).json();
    assert.equal(uploaded.path, 'assets/测试 图.png');
    const reloaded = await (await fetch(`${base}/api/reload`, { method: 'POST' })).json();
    assert.equal(reloaded.ok, true);
    const status = await (await fetch(`${base}/api/status`)).json();
    assert.equal(status.pusher.running, true);
  });

  await check('整个流程没有 404', () => {
    const missing = requests.filter((request) => request.status === 404);
    assert.deepEqual(missing, [], `404: ${missing.map((item) => item.path).join(', ')}`);
    console.log(`      共 ${requests.length} 个请求，全部命中`);
  });

  // ------------------------------------------------------------ 无头浏览器
  section('无头浏览器渲染（可选）');
  const candidates = [
    process.env.EDITOR_BROWSER,
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
    'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
  ].filter(Boolean);
  const browser = candidates.find((candidate) => existsSync(candidate));
  if (!browser) {
    console.log('  未找到 Edge/Chrome，跳过（静态与接口检查已覆盖资源可达性）。');
  } else {
    const profile = mkdtempSync(path.join(tmpdir(), 'editor-headless-'));
    const domFile = path.join(profile, 'dom.html');
    const fd = openSync(domFile, 'w');
    // 沙箱环境下子进程管道 stdio 受限，直接把 stdout 写进文件更稳；
    // 异步 spawn + 硬超时，避免无头浏览器不退出时拖住整个自测。
    const exitCode = await new Promise((resolve) => {
      const child = spawn(browser, [
        '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
        `--user-data-dir=${profile}`, '--virtual-time-budget=6000', '--dump-dom', `${base}/`,
      ], { stdio: ['ignore', fd, 'ignore'] });
      const timer = setTimeout(() => { child.kill(); resolve(null); }, 30000);
      child.on('error', () => { clearTimeout(timer); resolve(null); });
      child.on('exit', (code) => { clearTimeout(timer); resolve(code); });
    });
    closeSync(fd);
    const dom = existsSync(domFile) ? readFileSync(domFile, 'utf8') : '';
    rmSync(profile, { recursive: true, force: true });
    try {
      assert.equal(exitCode, 0, `浏览器退出码 ${exitCode}`);
      assert.match(dom, /library-item/, '组件库没有渲染出来（bootstrap 可能失败）');
      assert.match(dom, /fatal-overlay hidden/, '页面显示了致命错误遮罩');
      assert.match(dom, /data-editor-ready="1"/, '编辑器未加载');
      assert.match(dom, /data-unsaved="0"/, '初始草稿状态不正确');
      assert.match(dom, /2 屏在线/, '状态条没有显示设备状态');
      assert.match(dom, /s-hero/, '主题大厅未加载');
      assert.match(dom, /480 × 480 px/, '顶栏没有显示当前页面尺寸');
      checks += 1;
      console.log(`  已用无头浏览器加载 ${base}/，组件库、状态条与页面尺寸均渲染成功。`);
    } catch (error) {
      if (exitCode === 0) throw error;
      console.log(`  浏览器启动失败，未执行渲染检查：${error.message}`);
    }
  }

  server.close();
}

console.log(`\n全部通过：${checks} 项检查。`);
