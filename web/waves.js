const header = 24,
  row = 25;
const numeric = (v) => v !== null && v !== undefined && /^[0-9]+$/.test(String(v));
export const fmt = (v) =>
  v == null
    ? '—'
    : numeric(v) && Number(v) > 9
      ? '0x' + Number(v).toString(16).toUpperCase()
      : String(v);
export class Waves {
  constructor(select, seek, zoomed) {
    this.select = select;
    this.seek = seek;
    this.zoomed = zoomed;
    this.canvas = document.querySelector('#waves');
    this.plot = document.querySelector('#plot');
    this.labels = document.querySelector('#signal-names');
    this.history = [];
    this.keys = [];
    this.widths = {};
    this.active = '';
    this.index = -1;
    this.span = 64;
    this.end = null;
    this.dragging = false;
    const pointer = (e) => {
      const rect = this.canvas.getBoundingClientRect();
      const tick =
        this.start + ((e.clientX - rect.left) / Math.max(rect.width, 1)) * (this.stop - this.start);
      let idx = 0,
        dist = Infinity;
      for (let i = 0; i < this.history.length; i++) {
        const d = Math.abs(this.history[i].tick - tick);
        if (d <= dist) {
          idx = i;
          dist = d;
        }
      }
      if (e.clientY - rect.top >= header) {
        const k = this.keys[Math.floor((e.clientY - rect.top - header) / row)];
        if (k) this.select(k);
      }
      const key = this.keys[Math.floor((e.clientY - rect.top - header) / row)];
      const threshold = ((this.stop - this.start) * 9) / Math.max(rect.width, 1);
      let nearest = threshold;
      for (let i = 1; key && i < this.history.length; i++) {
        if (this.history[i - 1].values[key] === this.history[i].values[key]) continue;
        const delta = Math.abs(this.history[i].tick - tick);
        if (delta <= nearest) {
          nearest = delta;
          idx = i;
        }
      }
      this.seek(idx);
    };
    this.canvas.onpointerdown = (e) => {
      if (!this.history.length) return;
      this.dragging = true;
      this.canvas.setPointerCapture(e.pointerId);
      pointer(e);
    };
    this.canvas.onpointermove = (e) => {
      if (this.dragging) pointer(e);
    };
    this.canvas.onpointerup = this.canvas.onpointercancel = () => {
      this.dragging = false;
    };
    this.plot.addEventListener(
      'wheel',
      (e) => {
        e.preventDefault();
        this.zoom(e.deltaY < 0 ? 1 : -1);
      },
      { passive: false },
    );
    this.plot.onkeydown = (e) => {
      if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key) && this.history.length) {
        e.preventDefault();
        const n = this.history.length;
        this.seek(
          e.key === 'End'
            ? n - 1
            : e.key === 'Home'
              ? 0
              : Math.max(0, Math.min(n - 1, this.index + (e.key === 'ArrowLeft' ? -1 : 1))),
        );
      }
    };
    this.observer = new ResizeObserver(() => this.draw());
    this.observer.observe(this.plot);
  }
  update(history, keys, widths, active, index) {
    this.history = history;
    this.keys = keys;
    this.widths = widths;
    this.active = active;
    this.index = index;
    const was = this.labels.dataset.signature,
      signature = JSON.stringify(keys);
    if (was !== signature) {
      this.labels.replaceChildren();
      for (const k of keys) {
        const b = document.createElement('button');
        const name = document.createElement('span');
        name.textContent = k;
        b.append(name, document.createElement('b'));
        b.onclick = () => this.select(k);
        this.labels.append(b);
      }
      this.labels.dataset.signature = signature;
    }
    [...this.labels.children].forEach((b, i) => {
      const k = keys[i];
      b.classList.toggle('active', k === active);
      b.lastChild.textContent = fmt(history[index]?.values?.[k]);
    });
    this.plot.setAttribute('aria-valuemax', Math.max(0, history.length - 1));
    this.plot.setAttribute('aria-valuenow', Math.max(0, index));
    document.querySelector('#samples').textContent = history.length + ' 个采样';
    this.draw();
  }
  zoom(direction) {
    this.span = Math.max(4, Math.min(65536, direction > 0 ? Math.round(this.span / 2) : this.span * 2));
    this.end =
      this.index >= 0 && this.index < this.history.length - 1
        ? Math.max(this.span * 0.5 + (this.history[this.index]?.tick || 0), this.span)
        : null;
    this.draw();
  }
  latest() {
    this.end = null;
    this.draw();
  }
  draw() {
    const w = this.plot.clientWidth,
      h = header + row * Math.max(1, this.keys.length);
    if (!w) return;
    const p = Math.min(window.devicePixelRatio || 1, 2);
    this.canvas.width = Math.round(w * p);
    this.canvas.height = Math.round(h * p);
    this.canvas.style.height = h + 'px';
    const ctx = this.canvas.getContext('2d');
    ctx.setTransform(p, 0, 0, p, 0, 0);
    const earliest = this.history[0]?.tick || 0,
      latest = this.history.at(-1)?.tick ?? 0;
    const end = this.end ?? Math.max(earliest + this.span, latest);
    this.start = Math.max(earliest, end - this.span);
    this.stop = Math.max(end, this.start + 1);
    const toX = (t) => ((t - this.start) / (this.stop - this.start)) * w;
    ctx.font = '10px Consolas, monospace';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    const wanted = (this.stop - this.start) / Math.max(2, w / 90),
      magnitude = 10 ** Math.floor(Math.log10(Math.max(1, wanted))),
      stride = ([1, 2, 5, 10].find((n) => n * magnitude >= wanted) || 10) * magnitude;
    for (let t = Math.ceil(this.start / stride) * stride; t < this.stop; t += stride) {
      const x = Math.round(toX(t)) + 0.5;
      ctx.fillStyle = '#acb6c9';
      ctx.fillText(t + '', x + 4, 11);
      ctx.strokeStyle = '#343746';
      ctx.beginPath();
      ctx.moveTo(x, header - 4);
      ctx.lineTo(x, h);
      ctx.stroke();
    }
    const first = Math.max(0, this.history.findIndex((s) => s.tick >= this.start) - 1);
    this.keys.forEach((k, r) => {
      const y = header + r * row,
        active = k === this.active;
      ctx.strokeStyle = '#2d3140';
      ctx.beginPath();
      ctx.moveTo(0, y + 0.5);
      ctx.lineTo(w, y + 0.5);
      ctx.stroke();
      if (active) {
        ctx.fillStyle = '#4da6ff1b';
        ctx.fillRect(0, y, w, row);
      }
      const isBus = this.widths[k] > 1;
      let stroke = '#b1bfea';
      if (k === 'clk_i') stroke = '#66ccff';
      else if (k === 'led_o' || k === 'spare_o') stroke = '#ffcc44';
      else if (isBus) stroke = '#88ff88';
      let prev = null,
        prevY = null;
      for (let i = first; i < this.history.length; i++) {
        const sample = this.history[i],
          v = sample.values?.[k];
        let x0 = toX(sample.tick);
        if (x0 > w) break;
        const x1 = toX(this.history[i + 1]?.tick ?? sample.tick),
          ys = y + (Number(v) ? 6 : 19);
        ctx.strokeStyle = numeric(v) ? stroke : '#a2a4af';
        ctx.lineWidth = active ? 1.8 : 1.3;
        ctx.beginPath();
        if (isBus || !numeric(v)) {
          const changed = i > first && prev !== v,
            edge = changed ? Math.min(3, Math.max(0, (x1 - x0) / 2)) : 0;
          ctx.moveTo(x0, changed ? y + row / 2 : y + 7);
          ctx.lineTo(x0 + edge, y + 7);
          ctx.lineTo(x1, y + 7);
          ctx.moveTo(x0, changed ? y + row / 2 : y + 18);
          ctx.lineTo(x0 + edge, y + 18);
          ctx.lineTo(x1, y + 18);
          if (x1 - x0 > 30 && (prev !== v || i === first)) {
            ctx.fillStyle = stroke;
            ctx.fillText(fmt(v), Math.max(0, x0) + 5, y + 12.5);
          }
        } else {
          if (prevY != null) {
            ctx.moveTo(x0, prevY);
            ctx.lineTo(x0, ys);
          } else ctx.moveTo(x0, ys);
          ctx.lineTo(x1, ys);
        }
        ctx.stroke();
        if (i === this.history.length - 1) {
          ctx.fillStyle = stroke;
          ctx.fillRect(x0 - 1.5, (isBus ? y + 12 : ys) - 1.5, 3, 3);
        }
        prev = v;
        prevY = ys;
      }
    });
    const point = this.history[this.index];
    if (point) {
      const x = Math.max(1, Math.min(w - 1, toX(point.tick)));
      ctx.strokeStyle = '#f0af5c';
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(x, header - 3);
      ctx.lineTo(x, h);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = '#ffcc81';
      ctx.beginPath();
      ctx.moveTo(x - 4, header - 7);
      ctx.lineTo(x + 4, header - 7);
      ctx.lineTo(x, header - 1);
      ctx.fill();
    }
  }
}
