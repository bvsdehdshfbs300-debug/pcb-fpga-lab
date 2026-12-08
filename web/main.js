import { Stage, level } from './stage.js';
import { Waves, fmt } from './waves.js';
import { revisionDiff } from './revision-diff.js';

const $ = (s) => document.querySelector(s);
const node = (tag, text, cls) => {
  const e = document.createElement(tag);
  if (text != null) e.textContent = text;
  if (cls) e.className = cls;
  return e;
};
const names = {
  fpga: 'FPGA',
  button: '轻触按键',
  dip: '拨码开关',
  led: '发光二极管',
  sevenseg: '七段数码管',
  resistor: '电阻',
  fiducial: '基准点',
};
let catalog = { boards: [], designs: [] },
  pkg = null,
  boardId = '',
  designId = '',
  customRTL = null,
  state = null,
  ref = '',
  signal = '',
  cursor = null,
  playing = false,
  locked = false,
  queue = Promise.resolve(),
  clockPending = false,
  bindings = null,
  comparison = null,
  changedRefs = [],
  draftToken = 0,
  generation = 0;
let visibleSignals = new Set(),
  lastFrame = null,
  selectedBoardBeforeError = false;
const stage = new Stage({ bind: bindComponent }),
  waves = new Waves(selectSignal, seek);
const activePart = () => pkg?.board.components.find((c) => c.ref === ref);
const current = () =>
  state?.history?.[cursor ?? state.history.length - 1]?.values ?? state?.values ?? {};
function errorText(error) {
  return (error?.message || String(error)).slice(0, 2400);
}
function message(text = '', reconnect = false) {
  const e = $('#notice');
  e.hidden = !text;
  e.textContent = text;
  if (reconnect && state) {
    const b = node('button', '重新连接并重播');
    b.style.marginLeft = '8px';
    b.onclick = async () => {
      try {
        const previous = state;
        await installSession(
          boardId,
          designId,
          pkg,
          customRTL,
          bindings,
          previous.events,
          false,
          (s) => s.trace_sha256 === previous.trace_sha256,
        );
        message('会话已恢复，重播轨迹校验通过。');
      } catch (err) {
        message(errorText(err), true);
      }
    };
    e.append(b);
  }
}
async function api(path, data, options = {}) {
  const opts = { method: data === undefined ? 'GET' : 'POST', ...options };
  if (data !== undefined) {
    opts.body = data instanceof Blob ? data : JSON.stringify(data);
    opts.headers = {
      'Content-Type': data instanceof Blob ? 'application/zip' : 'application/json',
      ...opts.headers,
    };
  }
  const res = await fetch('/api' + path, opts);
  if (!res.ok) {
    let m;
    try {
      m = (await res.json()).error;
    } catch {}
    throw new Error(m || '服务返回 ' + res.status);
  }
  if (res.status === 204) return;
  return res.json();
}
function setPlaying(next) {
  playing = next;
  $('#play').textContent = next ? 'Ⅱ 暂停' : '▶ 运行';
  if (state) renderControls();
}
function enqueue(fn) {
  const job = queue.then(fn);
  queue = job.catch((e) => {
    setPlaying(false);
    message(errorText(e), true);
  });
  return queue;
}
function renderControls() {
  const ready = !!state && !locked,
    past = cursor !== null;
  $('#signals').disabled = !ready;
  for (const id of ['play', 'step', 'reset', 'replay', 'export'])
    $('#' + id).disabled = !ready || (past && ['step'].includes(id));
  for (const id of ['settings', 'import', 'archive-open', 'revision-diff', 'design']) $('#' + id).disabled = locked;
  for (const e of $('#revisions').children) e.disabled = locked;
  for (const e of $('#inputs').querySelectorAll('button')) e.disabled = !ready || past;
  $('#live').className = 'live ' + (playing ? 'on' : 'off');
  $('#live').textContent = locked
    ? '载入中'
    : past
      ? '历史采样'
      : playing
        ? '运行中'
        : state
          ? '已暂停'
          : '待连接';
}
function setSnapshot(s, retainCursor = false) {
  if (!s || !Array.isArray(s.history)) throw new Error('仿真服务未返回采样记录');
  const oldTick = retainCursor && cursor != null ? state?.history[cursor]?.tick : null;
  state = s;
  cursor =
    oldTick == null
      ? null
      : Math.max(
          0,
          s.history.findIndex((f) => f.tick === oldTick),
        );
  render();
}
function step(inputs = {}, cycles = 1) {
  if (!state || locked || cursor !== null) return Promise.resolve();
  const g = generation,
    id = state.id;
  return enqueue(async () => {
    if (g !== generation || id !== state?.id || cursor !== null) return;
    const changes = typeof inputs === 'function' ? inputs(state.values) : inputs;
    const s = await api('/sessions/' + encodeURIComponent(id) + '/step', { inputs: changes, cycles });
    if (g === generation) setSnapshot(s, true);
  });
}
function bindComponent(b, c, hotspot) {
  const sig = c.signals?.find((s) => pkg?.bindings?.ports?.[s.port]?.direction === 'input');
  const interactive = !!sig && ['button', 'dip'].includes(c.kind);
  const choose = () => selectPart(c.ref, !!hotspot);
  if (!interactive) {
    b.onclick = choose;
    return;
  }
  let held = false,
    suppress = false;
  const write = (on) => {
    if (!state || locked || cursor !== null) {
      if (cursor !== null) message('正在查看历史采样。点「最新」回到会话末尾后可操作输入。');
      return;
    }
    step((values) => {
      const liveValue = Number(values[sig.port] ?? 0),
        mask = 1 << (sig.bit ?? 0);
      const logical = Number(on == null ? level(c, values) !== 1 : on) ^ Number(Boolean(sig.activeLow));
      return { [sig.port]: logical ? liveValue | mask : liveValue & ~mask };
    });
  };
  const down = () => {
    choose();
    if (c.kind === 'button' && !held) {
      held = true;
      write(true);
    }
  };
  const up = () => {
    if (held) {
      held = false;
      write(false);
    }
  };
  b.onpointerdown = (e) => {
    if (e.button !== 0) return;
    suppress = true;
    b.setPointerCapture(e.pointerId);
    down();
  };
  b.onpointerup = () => {
    if (c.kind === 'dip') write(null);
    up();
  };
  b.onpointercancel = b.onlostpointercapture = up;
  b.onkeydown = (e) => {
    if (e.key === ' ' || e.key === 'Enter') {
      e.preventDefault();
      if (e.repeat) return;
      suppress = true;
      down();
    }
  };
  b.onkeyup = (e) => {
    if (e.key === ' ' || e.key === 'Enter') {
      e.preventDefault();
      if (c.kind === 'dip') write(null);
      up();
    }
  };
  b.onblur = up;
  b.onclick = () => {
    choose();
    if (!suppress) {
      if (c.kind === 'dip') write(null);
      else {
        write(true);
        write(false);
      }
    }
    suppress = false;
  };
}
function selectPart(next, fromBoard = false) {
  const c = pkg?.board.components.find((v) => v.ref === next);
  if (!c) return;
  ref = c.ref;
  signal = c.signals?.some((s) => s.port === signal) ? signal : c.signals?.[0]?.port || '';
  if (signal) visibleSignals.add(signal);
  if (fromBoard && innerWidth <= 740) $('.inspector').classList.remove('collapsed');
  render();
}
function selectSignal(k) {
  signal = k;
  const parts = pkg?.board.components.filter((c) => c.signals?.some((s) => s.port === k)) || [];
  const matching =
    parts.find((c) => c.ref === ref) ||
    parts.find((c) => ['button', 'dip', 'led', 'sevenseg'].includes(c.kind)) ||
    parts[0];
  ref = matching?.ref || '';
  render();
}
function seek(idx) {
  if (!state?.history.length) return;
  setPlaying(false);
  cursor = Math.max(0, Math.min(state.history.length - 1, idx));
  render();
}
function renderBoard() {
  $('#part-list').replaceChildren(
    ...pkg.board.components.map((c) => {
      const opt = node('option', c.ref);
      opt.value = c.ref;
      return opt;
    }),
  );
  if (!pkg.board.components.some((c) => c.ref === ref))
    ref =
      pkg.board.components.find((c) => c.kind === 'led' && c.signals?.length)?.ref ||
      pkg.board.components[0]?.ref ||
      '';
  signal = activePart()?.signals?.[0]?.port || '';
  stage.bindBoard(pkg);
  stage.setCompare(changedRefs);
  const input = $('#inputs');
  input.replaceChildren();
  for (const c of pkg.board.components.filter((c) => ['button', 'dip'].includes(c.kind))) {
    const b = node('button', c.kind === 'button' ? '按住 ' + c.ref : '拨动 ' + c.ref);
    bindComponent(b, c, false);
    input.append(b);
  }
  if (designId === 'counter' && customRTL == null) {
    const b = node('button', '注入按键抖动');
    b.title = '松开、快速抖动并稳定按下四个周期，再松开';
    b.onclick = async () => {
      if (locked || cursor !== null) return;
      setPlaying(false);
      for (const [on, n] of [
        [0, 4],
        [1, 1],
        [0, 1],
        [1, 4],
        [0, 4],
      ])
        step({ key_i: on }, n);
    };
    input.append(b);
  }
  renderRevisions();
}
function renderRevisions() {
  if (pkg) $('#project-name').textContent = pkg.manifest.boardId + '  /  REV ' + pkg.manifest.revision;
  const el = $('#revisions');
  el.replaceChildren();
  for (const item of catalog.boards) {
    const b = node('button', item.revision || item.label || item.id);
    b.title = item.label || item.id;
    b.setAttribute('aria-pressed', item.id === boardId);
    b.onclick = () => {
      if (item.id !== boardId) switchBoard(item.id);
    };
    el.append(b);
  }
  if (boardId && !catalog.boards.some((b) => b.id === boardId)) {
    const b = node('button', pkg?.manifest.revision || '导入');
    b.setAttribute('aria-pressed', 'true');
    el.append(b);
  }
}
function inspection(values) {
  const host = $('#inspection');
  host.replaceChildren();
  const c = activePart();
  if (!c) {
    host.append(
      node('p', signal ? '当前信号未关联板上交互器件。' : '从板卡或位号列表选择器件。', 'empty'),
    );
    return;
  }
  const signals = c.signals || [],
    value = level(c, values),
    head = node('div', null, 'ins-title'),
    title = node('div');
  title.append(node('h3', c.ref), node('small', names[c.kind] || c.kind));
  const statuses = {
    led: value ? '亮' : '灭',
    button: value ? '按下' : '松开',
    dip: value ? '接通' : '断开',
    sevenseg: fmt(value),
  };
  const status = !signals.length ? '未绑定' : value == null ? '未知' : (statuses[c.kind] ?? fmt(value));
  head.append(title, node('span', status, 'pill' + (value != null && value ? ' lit' : '')));
  host.append(head, node('div', '电气连接', 'ins-heading'));
  if (signals.length) {
    for (const s of signals) {
      const card = node('div', null, 'path-card');
      card.append(node('strong', c.ref + '.' + s.pin + ' → ' + s.net));
      card.append(
        node(
          'small',
          (s.via?.length ? '经 ' + s.via.join(' → ') + ' → ' + s.boundNet + ' · ' : '') +
            s.port +
            ((pkg.bindings.ports[s.port]?.width || 1) > 1 ? '[' + (s.bit ?? 0) + ']' : '') +
            ' · ' +
            (s.activeLow ? '低有效' : '高有效'),
        ),
      );
      host.append(card);
    }
  } else {
    host.append(
      node(
        'p',
        Object.entries(c.pins || {})
          .map(([p, n]) => p + ' → ' + n)
          .join(' · ') || '无电气引脚',
        'empty',
      ),
    );
  }
  host.append(node('div', '工程来源', 'ins-heading'));
  const dl = node('dl', null, 'kv'),
    add = (k, v, source = null) => {
      const dd = node('dd');
      if (source) {
        const link = node('button', v, 'source-link');
        link.onclick = () => openSource(source, c);
        dd.append(link);
      } else dd.textContent = v;
      dl.append(node('dt', k), dd);
    };
  if (c.modelSource) add('外观', c.modelSource);
  add('位置', c.x + ' / ' + c.y + ' mm');
  add('板面 / 旋转', (c.side === 'bottom' ? '底面' : '顶面') + ' / ' + (c.rotation || 0) + '°');
  for (const [label, val] of [
    [
      '网表',
      c.netlistSource ||
        pkg.board.netlistSource ||
        sourceName('netlist') + (signals[0]?.netlistLine ? ' L' + signals[0].netlistLine : ''),
    ],
    [
      '坐标',
      c.positionSource ||
        pkg.board.positionSource ||
        sourceName('position') + (c.placementLine ? ' L' + c.placementLine : ''),
    ],
    ['板卡', pkg.manifest.boardId + ' · ' + pkg.manifest.revision],
  ])
    if (val) add(label, val, label === '网表' ? 'netlist' : label === '坐标' ? 'placements' : null);
  host.append(dl);
  if (comparison && changedRefs.includes(ref)) {
    const prior = comparison.board.components.find((p) => p.ref === ref);
    if (prior) {
      host.append(node('div', '同一 RTL · 改线对照', 'ins-heading'));
      const lines = node('div', null, 'path-card');
      for (const [revision, part] of [
        [comparison.manifest.revision, prior],
        [pkg.manifest.revision, c],
      ]) {
        const v = level(part, values),
          net = part.signals?.[0]?.boundNet || '未绑定';
        lines.append(
          node('small', revision + ' · ' + net + ' → ' + (v == null ? '未绑定' : v ? '亮' : '灭')),
        );
      }
      host.append(lines);
    }
  }
  if (c.modelPresent === false) host.append(node('p', '缺少外观模型', 'model-warn'));
}
async function openSource(kind, c) {
  const coordinate = kind === 'placements',
    token = showDialog((coordinate ? '坐标原文' : '网表原文') + ' · ' + c.ref);
  setPlaying(false);
  const host = node('div', null, 'modal-inner'),
    status = node('p', '正在读取来源文件…', 'empty');
  host.append(status);
  $('#modal-body').append(host);
  try {
    const response = await fetch('/api/boards/' + encodeURIComponent(boardId) + '/sources/' + kind);
    if (!response.ok) throw new Error('读取失败（HTTP ' + response.status + '）');
    const source = await response.text();
    if (draftToken !== token || !$('#modal').open) return;
    const lines = source.split(/\r?\n/),
      indices = new Set();
    if (coordinate && c.placementLine) indices.add(c.placementLine - 1);
    for (const sig of coordinate ? [] : c.signals || []) {
      if (sig.netlistLine) indices.add(sig.netlistLine - 1);
      const terms = new Set([sig.net, sig.boundNet, ...(sig.via || [])]);
      for (const [i, line] of lines.entries())
        if (
          line
            .trim()
            .split(/[\s.,;()=]+/)
            .some((t) => terms.has(t))
        )
          indices.add(i);
    }
    if (!indices.size) {
      for (const [i, line] of lines.entries()) if (line.includes(c.ref)) indices.add(i);
    }
    const context = new Set();
    for (const n of indices)
      for (let i = Math.max(0, n - 2); i <= Math.min(lines.length - 1, n + 2); i++) context.add(i);
    const toggle = node('button', '显示整份文件'),
      box = node('div', null, 'source-lines');
    let all = false;
    function draw() {
      const shown = all ? lines.map((_, i) => i) : [...context].sort((a, b) => a - b);
      box.replaceChildren();
      let prior = -1;
      for (const i of shown) {
        if (prior >= 0 && i > prior + 1) box.append(node('div', '…', 'source-gap'));
        const row = node('div', null, 'source-line' + (indices.has(i) ? ' match' : ''));
        row.append(node('span', i + 1), node('code', lines[i] || ' '));
        box.append(row);
        prior = i;
      }
      if (!shown.length) box.append(node('p', '没有找到匹配行。', 'empty'));
      toggle.textContent = all ? '仅查看相关行' : '显示整份文件';
    }
    status.textContent = sourceName(coordinate ? 'position' : 'netlist') + ' · ' + pkg.manifest.revision;
    toggle.onclick = () => {
      all = !all;
      draw();
    };
    host.append(toggle, box);
    draw();
  } catch (e) {
    if (draftToken === token) status.textContent = errorText(e);
  }
}
function sourceName(kind) {
  const src = pkg?.manifest?.assets;
  if (!src) return '';
  const paths = Array.isArray(src) ? src.map((a) => a.path || a.name || '') : Object.keys(src);
  const asset = kind === 'netlist' ? 'raw/netlist.net' : 'raw/placements.csv';
  if (paths.includes(asset)) return asset;
  return (
    paths.find((p) =>
      (kind === 'netlist' ? /netlist|\.enet$|\.net$/i : /position|placement|pick|coordinate/i).test(p),
    ) || ''
  );
}
function render() {
  if (!pkg) return;
  const values = current();
  stage.update(values, ref);
  $('#part-list').value = ref || '';
  const history = state?.history || [],
    idx = cursor ?? history.length - 1;
  const keys = Object.keys(state?.values ?? {}).filter((k) => visibleSignals.has(k));
  const order = ['clk_i', 'key_i', 'sw_i', 'led_o', 'stable_o', 'count_o', 'seg_o', 'digit_o', 'rst_i'];
  keys.sort(
    (a, b) => (order.includes(a) ? order.indexOf(a) : 20) - (order.includes(b) ? order.indexOf(b) : 20),
  );
  const sigKey = JSON.stringify([
    boardId,
    ref,
    activePart()?.signals,
    level(activePart(), values),
    pkg.manifest.revision,
  ]);
  if (lastFrame !== sigKey) {
    inspection(values);
    lastFrame = sigKey;
  }
  waves.update(history, keys, state?.signal_widths || {}, signal, idx);
  if (state) {
    const tick = history[idx]?.tick ?? state.tick;
    $('#stage-time').textContent = 't = ' + tick + ' tick';
    $('#engine').textContent =
      (typeof state.engine === 'string'
        ? state.engine.split(' ').slice(0, 2).join(' ')
        : state.engine?.name || '仿真') +
      ' · ' +
      (state.encoding === 'two-state' ? '两态' : '采样');
    $('#run-id').textContent = 'RUN ' + String(state.run_id || state.id).slice(0, 12);
    $('#cursor-note').textContent =
      cursor === null
        ? '1 tick = ' + (state.time_unit || '1ns') + ' · 每周期 ' + (state.period_ticks || 2) + ' tick'
        : '历史游标 · t = ' + tick + ' tick';
    $('#trace-note').textContent =
      (state.result_type === 'replay' ? '重播' : '实时采样') + ' · 最近 ' + history.length + ' 点';
    $('#branch').hidden = cursor === null;
  }
  renderControls();
}
async function installSession(
  id,
  design,
  board,
  rtl = null,
  edited = null,
  replay = null,
  auto = true,
  verify = null,
) {
  if (locked) throw new Error('请等待当前操作完成');
  locked = true;
  generation++;
  setPlaying(false);
  renderControls();
  await queue;
  const old = state;
  let next = null;
  try {
    next = await api('/sessions', {
      board: id,
      design,
      ...(rtl != null ? { rtl } : {}),
      ...(edited ? { bindings: edited } : {}),
    });
    if (replay?.length)
      next = await api('/sessions/' + encodeURIComponent(next.id) + '/replay', { events: replay });
    if (verify && !verify(next)) throw new Error('重播轨迹与所选记录不一致');
    if (designId !== design || !visibleSignals.size)
      visibleSignals = new Set(
        {
          logic: ['clk_i', 'key_i', 'led_o', 'spare_o'],
          switch: ['clk_i', 'key_i', 'sw_i', 'led_o'],
          counter: ['clk_i', 'key_i', 'stable_o', 'count_o', 'seg_o', 'digit_o'],
        }[design] || Object.keys(next.values),
      );
    boardId = id;
    designId = design;
    pkg = board;
    customRTL = rtl;
    bindings = edited;
    state = next;
    cursor = null;
    lastFrame = null;
    waves.end = null;
    $('#design').value = design;
    renderBoard();
    setSnapshot(next);
    if (old && old.id !== next.id)
      api('/sessions/' + encodeURIComponent(old.id), undefined, { method: 'DELETE' }).catch(() => {});
    selectedBoardBeforeError = false;
    message('');
    setPlaying(auto);
    return next;
  } catch (e) {
    if (next && next.id !== old?.id)
      api('/sessions/' + encodeURIComponent(next.id), undefined, { method: 'DELETE' }).catch(() => {});
    if (old) {
      selectedBoardBeforeError = true;
      message('载入失败。当前仍显示 ' + boardId + ' 版的上一次会话。 ' + errorText(e));
      $('#design').value = designId;
    }
    throw e;
  } finally {
    locked = false;
    renderControls();
  }
}
async function switchBoard(id) {
  if (locked) return;
  setPlaying(false);
  await queue;
  const events = state?.events || [];
  try {
    const next = bindings
      ? await api('/boards/' + encodeURIComponent(id) + '/bindings', { bindings })
      : await api('/boards/' + encodeURIComponent(id));
    const prev = pkg,
      previous = state;
    const diff = next.board.components
      .filter(
        (c) =>
          JSON.stringify(c.signals) !==
          JSON.stringify(prev?.board.components.find((p) => p.ref === c.ref)?.signals),
      )
      .map((c) => c.ref);
    await installSession(
      id,
      designId,
      next,
      customRTL,
      bindings,
      events,
      false,
      previous
        ? (s) => s.rtl_hash === previous.rtl_hash && s.trace_sha256 === previous.trace_sha256
        : null,
    );
    comparison = prev;
    changedRefs = diff;
    lastFrame = null;
    stage.setCompare(diff, prev);
    render();
    if (diff.length)
      message('已用同一组 ' + events.length + ' 条事件重放。连接变化：' + diff.join('、') + '。');
  } catch (e) {
    message((state ? '当前显示 ' + boardId + ' 版。 ' : '') + errorText(e));
  }
}
function showDialog(title) {
  draftToken++;
  $('#modal-title').textContent = title;
  $('#modal-body').replaceChildren();
  if (!$('#modal').open) $('#modal').showModal();
  return draftToken;
}
function previewBoard(board) {
  const canvas = node('canvas', null, 'preview');
  canvas.width = 760;
  canvas.height = 175;
  const ctx = canvas.getContext('2d');
  const scale = Math.min(660 / board.width, 138 / board.height),
    left = (760 - board.width * scale) / 2,
    top = (175 - board.height * scale) / 2;
  ctx.fillStyle = '#25563f';
  ctx.fillRect(left, top, board.width * scale, board.height * scale);
  ctx.font = '13px monospace';
  for (const c of board.components.filter((c) =>
    ['button', 'dip', 'led', 'sevenseg', 'fpga'].includes(c.kind),
  )) {
    const x = left + c.x * scale,
      y = top + (board.height - c.y) * scale;
    ctx.fillStyle = '#c6e9aa';
    ctx.beginPath();
    ctx.arc(x, y, 3, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillText(c.ref, x + 4, y - 4);
  }
  return canvas;
}
async function configure(importing) {
  const token = showDialog(importing ? '导入板卡包' : '板卡与 RTL 配置');
  setPlaying(false);
  let draft = importing ? null : pkg,
    id = importing ? '' : boardId,
    source = '',
    readVersion = 0;
  $('#modal-body').append($('#config-template').content.cloneNode(true));
  const select = $('#config-design'),
    table = $('#binding-table'),
    info = $('#package-info'),
    err = $('#config-error'),
    rtl = $('#rtl'),
    ok = $('#apply');
  for (const item of catalog.designs) {
    const o = node('option', item.label);
    o.value = item.id;
    select.append(o);
  }
  select.value = designId || catalog.defaultDesign;
  const valid = () => token === draftToken && $('#modal').open;
  const loadRTL = async () => {
    const v = ++readVersion;
    ok.disabled = true;
    rtl.readOnly = true;
    try {
      const res = await fetch('/api/designs/' + encodeURIComponent(select.value) + '/rtl');
      if (!res.ok) throw new Error('读取 RTL 失败');
      const raw = await res.text();
      if (!valid() || v !== readVersion) return;
      source = raw;
      rtl.readOnly = false;
      rtl.value = select.value === designId && customRTL != null ? customRTL : raw;
      err.textContent = '';
      ok.disabled = !draft;
    } catch (e) {
      if (valid()) err.textContent = errorText(e);
    }
  };
  function populate() {
    table.replaceChildren();
    info.replaceChildren();
    ok.disabled = !draft || !source;
    if (!draft) return;
    const src = draft.manifest.source;
    info.append(
      node('h3', draft.manifest.boardId + ' · ' + draft.manifest.revision),
      node('p', typeof src === 'string' ? src : src?.description || src?.kind || src?.project || ''),
      previewBoard(draft.board),
    );
    const batch = node('details');
    batch.append(node('summary', '导出批次与资源哈希'));
    batch.append(
      node('p', (draft.manifest.exporterVersion || '') + ' · ' + (draft.manifest.batchId || '')),
    );
    for (const asset of ['board.glb', 'raw/placements.csv', 'raw/netlist.net']) {
      if (draft.manifest.assets?.[asset])
        batch.append(node('p', asset + '　' + draft.manifest.assets[asset], 'hash'));
    }
    info.append(batch);
    const cal = draft.board.calibration;
    if (cal?.errorsMm?.length)
      info.append(
        node(
          'p',
          cal.fiducials.length +
            ' 个基准点 · 最大校准残差 ' +
            Math.max(...cal.errorsMm).toFixed(3) +
            ' mm',
        ),
      );
    for (const d of draft.board.diagnostics || [])
      info.append(node('p', typeof d === 'string' ? d : d.message || JSON.stringify(d), 'model-warn'));
    for (const [port, s] of Object.entries(draft.bindings.ports)) {
      const row = node('label', null, 'binding-row'),
        input = node('input');
      input.value = (s.nets || []).join(', ');
      input.dataset.port = port;
      input.title = '从低位到高位，以逗号分隔网名';
      row.append(
        node('b', port),
        node('small', (s.direction === 'input' ? '入' : '出') + ' · ' + s.width),
        input,
      );
      table.append(row);
    }
  }
  if (importing) {
    const drop = node('label', null, 'drop'),
      file = node('input');
    file.type = 'file';
    file.accept = '.zip,.boardpkg,.pcbpack,.boardpack';
    drop.append(node('b', '选择或拖入板卡包'), file);
    $('#import-stage').append(drop);
    let uploadVersion = 0;
    const load = async (f) => {
      if (!f) return;
      const version = ++uploadVersion;
      draft = null;
      id = '';
      populate();
      err.textContent = '正在校验资源与绑定…';
      try {
        const result = await api('/boards', f);
        if (!valid() || version !== uploadVersion) return;
        draft = result;
        id = result.id;
        populate();
        err.textContent = '';
      } catch (e) {
        if (valid() && version === uploadVersion) err.textContent = errorText(e);
      }
    };
    file.onchange = () => load(file.files[0]);
    drop.ondragover = (e) => e.preventDefault();
    drop.ondrop = (e) => {
      e.preventDefault();
      load(e.dataTransfer.files[0]);
    };
  }
  select.onchange = loadRTL;
  $('#cancel-modal').onclick = () => $('#modal').close();
  populate();
  loadRTL();
  ok.onclick = async () => {
    if (!draft || !source) return;
    ok.disabled = true;
    err.textContent = '正在校验绑定并启动会话…';
    try {
      const edited = structuredClone(draft.bindings);
      for (const input of table.querySelectorAll('input'))
        edited.ports[input.dataset.port].nets = input.value.split(/[,，]/).map((t) => t.trim());
      const validated = await api('/boards/' + encodeURIComponent(id) + '/bindings', {
        bindings: edited,
      });
      if (!valid()) return;
      await installSession(
        id,
        select.value,
        validated,
        rtl.value === source ? null : rtl.value,
        edited,
        null,
        true,
      );
      comparison = null;
      changedRefs = [];
      lastFrame = null;
      stage.setCompare([]);
      render();
      if (valid()) $('#modal').close();
    } catch (e) {
      if (valid()) {
        ok.disabled = false;
        err.textContent = errorText(e);
      }
    }
  };
}
function exportFiles(openOnly = false) {
  setPlaying(false);
  const token = showDialog(openOnly ? '打开联调存档' : '运行记录与存档');
  const host = node('div', null, 'modal-inner');
  const list = node('div', null, 'export-list');
  if (!openOnly) for (const [key, label, file] of [
    ['archive', '保存完整存档 ZIP', state.design + '.fpga-lab.zip'],
    ['record', '运行记录 JSON', 'run.json'],
    ['vcd', '波形 VCD', 'trace.vcd'],
  ]) {
    const a = node('a', label);
    a.href = '/api/sessions/' + encodeURIComponent(state.id) + '/' + key;
    a.download = file;
    list.append(a);
  }
  if (!openOnly) host.append(list);
  const label = node('label', openOnly ? '选择完整存档 ZIP' : '打开存档 ZIP 或当前工程的 run.json', 'field'),
    file = node('input'),
    feedback = node('p');
  file.type = 'file';
  file.accept = openOnly ? '.zip' : '.json,.zip';
  label.append(file);
  host.append(label, feedback);
  $('#modal-body').append(host);
  file.onchange = async () => {
    host.querySelector('.restore-preview')?.remove();
    const chosen = file.files?.[0];
    if (!chosen) return;
    feedback.textContent = '';
    try {
      if (chosen.name.toLowerCase().endsWith('.zip')) {
        feedback.textContent = '正在校验板卡、RTL 和运行记录…';
        const saved = await api('/experiments/preview', chosen);
        if (token !== draftToken || chosen !== file.files[0]) return;
        const {board, record, rtl} = saved;
        const preview = node('section', null, 'restore-preview');
        const details = node('details');
        details.append(node('summary', '查看存档中的 RTL'), node('pre', rtl));
        const restore = node('button', '运行此存档并核对波形', 'primary');
        preview.append(node('p', board.manifest.boardId + ' · ' + board.manifest.revision +
          ' 版 · ' + record.events.length + ' 条输入记录 · ' + record.tick + ' tick'), details, restore);
        host.append(preview);
        feedback.textContent = '文件校验通过。请确认 RTL 来源后运行。';
        restore.onclick = async () => {
          restore.disabled = true;
          try {
            await installSession(board.id, record.design, board, rtl, board.bindings,
              record.events, false, s => ['trace_sha256','board_hash','bindings_hash','rtl_hash']
                .every(k => s[k] === record[k]));
            $('#modal').close();
            message('存档已恢复，重算波形与存档的 SHA-256 一致。');
          } catch (error) {
            feedback.textContent = errorText(error);
            restore.disabled = false;
          }
        };
        return;
      }
      const record = JSON.parse(await chosen.text());
      for (const k of ['board_hash', 'bindings_hash', 'rtl_hash', 'design'])
        if (record[k] !== state[k]) throw new Error('记录与当前工程不匹配：' + k);
      if (!Array.isArray(record.events) || typeof record.trace_sha256 !== 'string')
        throw new Error('记录缺少输入事件或轨迹摘要');
      await installSession(
        boardId,
        designId,
        pkg,
        customRTL,
        bindings,
        record.events,
        false,
        (s) => s.trace_sha256 === record.trace_sha256,
      );
      $('#modal').close();
      message('已载入运行记录，重播轨迹 SHA-256 一致。');
    } catch (e) {
      feedback.textContent = errorText(e);
    }
  };
}
$('#play').onclick = () => {
  cursor = null;
  waves.latest();
  setPlaying(!playing);
  render();
};
$('#step').onclick = () => {
  setPlaying(false);
  step();
};
$('#reset').onclick = () => {
  setPlaying(false);
  const id = state.id;
  enqueue(async () => {
    if (state.id !== id) return;
    setSnapshot(await api('/sessions/' + encodeURIComponent(id) + '/reset', {}));
    waves.latest();
    message('');
  });
};
$('#replay').onclick = () => {
  setPlaying(false);
  const id = state.id;
  enqueue(async () => {
    if (state.id !== id) return;
    const previous = state;
    const result = await api('/sessions/' + encodeURIComponent(id) + '/replay', {
      events: previous.events || [],
    });
    setSnapshot(result);
    waves.latest();
    message('重播完成 · ' + (previous.events?.length || 0) + ' 条输入和时钟事件');
  });
};
$('#branch').onclick = async () => {
  if (cursor === null || !state) return;
  const tick = state.history[cursor].tick,
    forkTick = tick - (tick % 2),
    frame = state.history.find((s) => s.tick === forkTick);
  if (!frame) {
    message('该周期起点已超出历史窗口，请选择后一个采样。');
    return;
  }
  const prefix = state.events
    .filter((e) => e.tick <= forkTick)
    .map((e) => ({ ...e, cycles: Math.min(e.cycles, Math.floor((forkTick - e.tick + 1) / 2)) }))
    .filter((e) => e.cycles > 0);
  try {
    await installSession(
      boardId,
      designId,
      pkg,
      customRTL,
      bindings,
      prefix,
      false,
      (s) => s.tick === forkTick && Object.entries(frame.values).every(([k, v]) => s.values[k] === v),
    );
    message('已从完整时钟周期 t = ' + forkTick + ' 建立新会话。');
  } catch (e) {
    message(errorText(e));
  }
};
$('#signals').onclick = () => {
  showDialog('选择波形信号');
  const grid = node('div', null, 'modal-inner');
  for (const k of Object.keys(state?.values || {})) {
    const label = node('label', null, 'field'),
      check = node('input');
    check.type = 'checkbox';
    check.checked = visibleSignals.has(k);
    check.onchange = () => {
      if (check.checked) visibleSignals.add(k);
      else visibleSignals.delete(k);
      render();
    };
    label.append(check, node('code', k));
    grid.append(label);
  }
  $('#modal-body').append(grid);
};
function compareBoards() {
  const token = showDialog('内置 A/B 板 · 改线对照');
  setPlaying(false);
  const host = node('div', null, 'modal-inner compare-sheet');
  $('#modal-body').append(host);
  const select = node('select');
  for (const item of catalog.designs) {
    const o = node('option', item.label);
    o.value = item.id;
    select.append(o);
  }
  select.value = designId || 'logic';
  const heading = node('label', '示例设计', 'field');
  heading.append(select);
  host.append(heading);
  const result = node('div');
  host.append(result);
  let request = 0;
  async function run() {
    const turn = ++request;
    result.replaceChildren(node('p', '正在编译并重放同一组输入…', 'empty'));
    try {
      const r = await api('/compare', { design: select.value });
      if (turn !== request || token !== draftToken || !$('#modal').open) return;
      result.replaceChildren();
      const rows = r.rows || [];
      if (!rows.length) throw new Error('比较运行未返回采样');
      const selectTick = node('select'),
        label = node('label', '观察采样', 'field');
      label.append(selectTick);
      for (const [i, row] of rows.entries()) {
        const o = node('option', 't = ' + row.tick + ' tick');
        o.value = i;
        selectTick.append(o);
      }
      const first = rows.findIndex((t) => t.boards?.A?.D1 === 1 && t.boards?.B?.D2 === 1);
      selectTick.value = Math.max(0, first);
      const cards = node('div', null, 'compare-cards'),
        table = node('table', null, 'compare-table');
      const keys = ['时刻', '输入 KEY / SW', 'led_o', 'A · D1 / D2', 'B · D1 / D2'];
      const thead = table.createTHead(),
        header = thead.insertRow();
      for (const k of keys) header.append(node('th', k));
      const body = table.createTBody(),
        checks = node('details'),
        summary = node('summary', '连接路径与校验');
      checks.append(summary);
      for (const rev of ['A', 'B'])
        for (const ref of ['D1', 'D2']) {
          const v = r.paths?.[rev]?.[ref];
          if (v) checks.append(node('p', rev + ' / ' + ref + '　' + v, 'cmp-path'));
        }
      const statuses = {
        same_rtl: 'RTL',
        same_bindings: '端口绑定',
        same_inputs: '输入事件',
        same_geometry: '器件坐标',
        same_trace: '输出轨迹',
        swapped_leds: '交换受控 LED',
      };
      for (const [k, text] of Object.entries(statuses)) {
        const ok = r.checks?.[k] === true;
        checks.append(
          node(
            'div',
            (ok ? '✓ ' : '× ') + text + (k === 'swapped_leds' ? '' : '一致'),
            ok ? 'cmp-ok' : 'model-warn',
          ),
        );
      }
      checks.append(
        node('p', 'RTL SHA-256　' + r.rtl_hash, 'hash'),
        node('p', '绑定 SHA-256　' + r.bindings_hash, 'hash'),
      );
      for (const [rev, source] of Object.entries(r.sources || {}))
        checks.append(node('p', rev + ' · ' + source, 'cmp-path'));
      const save = node('button', '下载对照 JSON');
      save.onclick = () => {
        const link = node('a');
        const url = URL.createObjectURL(
          new Blob([JSON.stringify(r, null, 2)], { type: 'application/json' }),
        );
        link.href = url;
        link.download = 'A-B-' + r.design + '.json';
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      };
      checks.append(save);
      function one(v) {
        return v == null ? '—' : v === 1 ? '亮' : '灭';
      }
      function sample(i) {
        const row = rows[i];
        selectTick.value = i;
        cards.replaceChildren();
        for (const rev of ['A', 'B']) {
          const card = node('div', null, 'compare-card');
          card.append(node('strong', rev + ' 版'));
          const leds = node('div', null, 'compare-leds');
          for (const ref of ['D1', 'D2']) {
            const value = row.boards?.[rev]?.[ref];
            const item = node('div');
            item.append(
              node('i', null, 'lamp ' + (value === 1 ? 'lit ' : '') + ref.toLowerCase()),
              node('b', ref),
              node('small', one(value)),
            );
            leds.append(item);
          }
          card.append(leds);
          cards.append(card);
        }
        [...body.rows].forEach((tr, index) => tr.classList.toggle('chosen', index === i));
      }
      for (const [i, row] of rows.entries()) {
        const tr = body.insertRow();
        tr.tabIndex = 0;
        tr.setAttribute('aria-label', '选择 t=' + row.tick);
        const vals = row.values || {},
          input = row.inputs || {};
        const pair = (b) => [one(row.boards?.[b]?.D1), one(row.boards?.[b]?.D2)].join(' / ');
        for (const v of [
          row.tick,
          [input.key_i ?? vals.key_i ?? '—', input.sw_i ?? vals.sw_i ?? '—'].join(' / '),
          fmt(vals.led_o),
          pair('A'),
          pair('B'),
        ])
          tr.append(node('td', v));
        tr.onclick = () => sample(i);
        tr.onkeydown = (e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            sample(i);
          }
        };
      }
      selectTick.onchange = () => sample(Number(selectTick.value));
      const wrap = node('div', null, 'cmp-scroll');
      wrap.append(table);
      result.append(
        label,
        cards,
        node(
          'p',
          (r.checks?.same_rtl && r.checks?.same_bindings
            ? '两版使用同一份 RTL 和端口绑定。'
            : 'RTL 或端口绑定存在差异。') +
            (r.checks?.swapped_leds ? 'LED_OUT 在两版分别驱动 D1 和 D2。' : ''),
          'cmp-note',
        ),
        wrap,
        checks,
      );
      sample(Number(selectTick.value));
    } catch (e) {
      if (turn === request && token === draftToken) {
        result.replaceChildren(node('p', '对照未能完成。 ' + errorText(e), 'model-warn'));
        const retry = node('button', '重试');
        retry.onclick = run;
        result.append(retry);
      }
    }
  }
  select.onchange = run;
  run();
}
$('#compare').onclick = compareBoards;
$('#revision-diff').onclick = () => {
  setPlaying(false);
  showDialog('板卡修订对比');
  revisionDiff($('#modal-body'), pkg, api, node);
};
$('#export').onclick = () => exportFiles();
$('#archive-open').onclick = () => exportFiles(true);
$('#about').onclick = () => {
  showDialog('关于画完就跑');
  const info = node('div', null, 'modal-inner');
  const site = node('a', '地瓜丸 FPGA 教学平台', 'about-link');
  site.href = 'https://dgwfpga.cn/';
  site.target = '_blank';
  site.rel = 'noopener noreferrer';
  info.append(node('h3', '嘉立创 × 地瓜丸'), node('p', '画完就跑是地瓜丸 FPGA 教学平台的衍生工具。导入嘉立创 EDA 板卡包，用本地 RTL 仿真核对引脚、网络和器件响应。'), site);
  $('#modal-body').append(info);
};
$('#settings').onclick = () => configure(false);
$('#import').onclick = () => configure(true);
$('#part-list').onchange = (e) => selectPart(e.target.value, true);
$('#fit').onclick = () => stage.fit();
$('#viewmode').onclick = () => stage.toggle();
$('#tail').onclick = () => {
  cursor = null;
  waves.latest();
  render();
};
$('#zoomin').onclick = () => waves.zoom(1);
$('#zoomout').onclick = () => waves.zoom(-1);
$('.inspector .panel-head').onclick = (e) => {
  if (innerWidth <= 740 && e.target.tagName !== 'SELECT') $('.inspector').classList.toggle('collapsed');
};
if (innerWidth <= 740) $('.inspector').classList.add('collapsed');
$('#design').onchange = async (e) => {
  try {
    comparison = null;
    changedRefs = [];
    await installSession(boardId, e.target.value, pkg, null, bindings);
  } catch (err) {
    message((selectedBoardBeforeError ? '保留上一次会话。 ' : '') + errorText(err));
  }
};
setInterval(async () => {
  if (!playing || locked || clockPending || !state || document.hidden) return;
  clockPending = true;
  try {
    await step({}, 1);
  } finally {
    clockPending = false;
  }
}, 190);
window.addEventListener('pagehide', () => {
  if (state)
    fetch('/api/sessions/' + encodeURIComponent(state.id), { method: 'DELETE', keepalive: true }).catch(
      () => {},
    );
});
async function boot() {
  try {
    catalog = await api('/catalog');
    for (const d of catalog.designs) {
      const o = node('option', d.label);
      o.value = d.id;
      $('#design').append(o);
    }
    const id = catalog.defaultBoard || catalog.boards[0].id,
      design = catalog.defaultDesign || catalog.designs[0].id,
      base = await api('/boards/' + encodeURIComponent(id));
    pkg = base;
    boardId = id;
    designId = design;
    renderBoard();
    render();
    await installSession(id, design, base);
  } catch (e) {
    message('工作台启动遇到问题：' + errorText(e));
    setPlaying(false);
    renderControls();
  }
}
boot();
