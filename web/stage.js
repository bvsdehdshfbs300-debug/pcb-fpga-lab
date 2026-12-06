import * as T from './vendor/three.js';

const sizes = {
  fpga: [14, 14],
  button: [6, 6],
  dip: [8, 6],
  led: [4, 3],
  sevenseg: [10, 14],
  resistor: [3, 1.5],
  fiducial: [2, 2],
};
const trace = (c, v) =>
  c.signals?.map((s) => {
    const raw = v[s.port];
    return raw == null || !Number.isFinite(Number(raw))
      ? null
      : ((Number(raw) >>> (s.bit ?? 0)) & 1) ^ Number(Boolean(s.activeLow));
  }) ?? [];
export function level(c, v) {
  if (!c) return null;
  const a = trace(c, v);
  if (c.kind === 'sevenseg') {
    const bits = Array(7).fill(null);
    let enable = null;
    c.signals?.forEach((s, i) => {
      if (/^[a-g]$/.test(s.role)) bits['abcdefg'.indexOf(s.role)] = a[i];
      if (s.role === 'digit') enable = a[i];
    });
    if (enable == null || bits.includes(null)) return null;
    return enable ? bits.reduce((n, b, i) => n | (b << i), 0) : 0;
  }
  return a.length ? a[0] : null;
}
const segments = [
  [0.24, 0.14, 0.76, 0.14],
  [0.82, 0.2, 0.82, 0.44],
  [0.82, 0.56, 0.82, 0.8],
  [0.24, 0.86, 0.76, 0.86],
  [0.18, 0.56, 0.18, 0.8],
  [0.18, 0.2, 0.18, 0.44],
  [0.24, 0.5, 0.76, 0.5],
];
function display(ctx, x, y, w, h, value) {
  ctx.fillStyle = '#1e2524';
  ctx.fillRect(x, y, w, h);
  ctx.lineWidth = Math.max(1.2, Math.min(w, h) * 0.09);
  ctx.lineCap = 'round';
  segments.forEach(([x1, y1, x2, y2], i) => {
    ctx.beginPath();
    ctx.moveTo(x + w * x1, y + h * y1);
    ctx.lineTo(x + w * x2, y + h * y2);
    ctx.strokeStyle = value == null ? '#63706b' : value & (1 << i) ? '#ff7957' : '#53332e';
    ctx.stroke();
  });
}
function clearGroup(group) {
  group.traverse((o) => {
    o.geometry?.dispose();
    const m = o.material;
    if (m)
      for (const mat of Array.isArray(m) ? m : [m]) {
        for (const v of Object.values(mat)) if (v?.isTexture) v.dispose();
        mat.dispose();
      }
  });
  group.clear();
}
export class Stage {
  constructor(actions) {
    this.actions = actions;
    this.host = document.querySelector('#board-host');
    this.layer = document.querySelector('#hotspots');
    this.board = null;
    this.values = {};
    this.selected = '';
    this.mode = '3d';
    this.plan = document.createElement('canvas');
    this.host.append(this.plan);
    this.assetSizes = new Map();
    this.hot = new Map();
    this.parts = new Map();
    this.ghosts = new Map();
    this.decor = new Map();
    this.position = new T.Vector3();
    this.first = true;
    try {
      this.renderer = new T.WebGLRenderer({
        alpha: true,
        antialias: true,
        powerPreference: 'low-power',
      });
      this.renderer.setClearColor(0, 0);
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.7));
      this.host.prepend(this.renderer.domElement);
      this.world = new T.Scene();
      this.camera = new T.PerspectiveCamera(36, 1, 0.1, 6000);
      this.controls = new T.OrbitControls(this.camera, this.renderer.domElement);
      this.controls.enablePan = false;
      this.controls.maxPolarAngle = Math.PI * 0.49;
      this.controls.minPolarAngle = 0.035;
      this.controls.addEventListener('change', () => this.paint());
      this.world.add(new T.HemisphereLight(0xfff6d7, 0x98aa9d, 2.25));
      const key = new T.DirectionalLight(0xfff4d7, 2.1);
      key.position.set(-60, 130, 50);
      this.world.add(key);
      const rim = new T.DirectionalLight(0xc5edff, 1.2);
      rim.position.set(70, 45, -50);
      this.world.add(rim);
      this.model = new T.Group();
      this.decorations = new T.Group();
      this.world.add(this.model, this.decorations);
      this.renderer.domElement.addEventListener('webglcontextlost', (e) => {
        e.preventDefault();
        this.mode = 'plan';
        this.unavailable = 'WebGL 已断开';
        this.paint();
      });
    } catch {
      this.unavailable = '浏览器未提供 WebGL';
      this.mode = 'plan';
    }
    this.ro = new ResizeObserver(() => {
      this.resize();
    });
    this.ro.observe(this.host);
  }
  bindBoard(pkg) {
    const keep =
      this.board && this.board.width === pkg.board.width && this.board.height === pkg.board.height;
    this.pkg = pkg;
    this.board = pkg.board;
    this.token = (this.token || 0) + 1;
    const token = this.token;
    this.layer.replaceChildren();
    this.assetSizes.clear();
    this.hot.clear();
    this.ghosts.clear();
    this.parts.clear();
    this.decor.clear();
    if (this.model) {
      clearGroup(this.model);
      clearGroup(this.decorations);
    }
    this.modelReady = false;
    this.modelError = '';
    this.selected = '';
    this.values = {};
    for (const c of this.board.components) {
      this.parts.set(c.ref, c);
      if (!['button', 'dip', 'led', 'sevenseg', 'fpga'].includes(c.kind)) continue;
      const b = document.createElement('button');
      b.className = 'hotspot';
      b.title = c.ref;
      b.setAttribute('aria-label', '板上 ' + c.ref);
      const label = document.createElement('span');
      label.textContent = c.ref;
      b.append(label);
      this.actions.bind(b, c, true);
      this.hot.set(c.ref, b);
      this.layer.append(b);
    }
    document.querySelector('#model-rev').textContent = 'REV ' + pkg.manifest.revision;
    document.querySelector('#dimension').textContent =
      this.board.width + ' × ' + this.board.height + ' mm';
    this.resize();
    if (!keep) this.fit();
    if (this.renderer && pkg.modelUrl) {
      const loader = new T.GLTFLoader();
      loader.load(
        pkg.modelUrl,
        (asset) => {
          if (this.token !== token) {
            clearGroup(asset.scene);
            return;
          }
          this.model.add(asset.scene);
          this.modelReady = true;
          this.buildDecor();
          this.paint();
          performance.mark('pcb-model-ready');
        },
        undefined,
        () => {
          if (this.token === token) {
            this.modelError = '外观模型加载失败';
            this.paint();
          }
        },
      );
    } else if (!pkg.modelUrl) this.modelError = '缺少外观模型';
    this.paint();
  }
  pos(c) {
    return [c.x - this.board.width / 2, this.board.height / 2 - c.y];
  }
  size(c) {
    return this.assetSizes.get(c.ref) || sizes[c.kind] || [3, 3];
  }
  buildDecor() {
    this.model.updateMatrixWorld(true);
    for (const c of this.parts.values()) {
      const mesh = this.model.getObjectByName(c.ref);
      if (mesh) {
        const size = new T.Box3().setFromObject(mesh).getSize(new T.Vector3());
        if (size.x > 0 && size.z > 0) this.assetSizes.set(c.ref, [size.x, size.z]);
      }
    }

    for (const c of this.parts.values()) {
      if (!['led', 'sevenseg', 'button', 'dip'].includes(c.kind)) continue;
      const [x, z] = this.pos(c);
      let top = null,
        glowHue = 45;
      this.model.traverse((o) => {
        if (!(o.name === c.ref || o.name.startsWith(c.ref + '_') || o.name.startsWith(c.ref + '.')))
          return;
        const b = new T.Box3().setFromObject(o);
        if (!b.isEmpty()) top = Math.max(top ?? -Infinity, b.max.y);
        if (c.kind === 'led')
          o.traverse((child) => {
            for (const m of Array.isArray(child.material) ? child.material : [child.material]) {
              if (!m?.color) continue;
              const hsl = {};
              m.color.getHSL(hsl);
              if (hsl.s > 0.35) glowHue = Math.round(360 * hsl.h);
            }
          });
      });
      const [w, h] = this.size(c);
      const texCanvas = document.createElement('canvas');
      texCanvas.width = 96;
      texCanvas.height = 96;
      const texture = new T.CanvasTexture(texCanvas);
      texture.colorSpace = T.SRGBColorSpace;
      const material = new T.MeshBasicMaterial({
        map: texture,
        transparent: true,
        depthWrite: false,
        side: T.DoubleSide,
      });
      const mesh = new T.Mesh(
        new T.PlaneGeometry(
          c.kind === 'sevenseg' ? w * 0.8 : w * 0.78,
          c.kind === 'sevenseg' ? h * 0.8 : h * 0.78,
        ),
        material,
      );
      mesh.rotation.x = -Math.PI / 2;
      mesh.rotation.z = ((c.rotation || 0) * Math.PI) / 180;
      mesh.position.set(x, (top ?? (c.kind === 'sevenseg' ? 5 : 3.5)) + 0.07, z);
      this.decorations.add(mesh);
      this.decor.set(c.ref, { mesh, texture, canvas: texCanvas, last: undefined, glowHue });
    }
  }
  update(values, selected) {
    this.values = values || {};
    this.selected = selected;
    this.paint();
  }
  setCompare(refs, previous = null) {
    for (const ghost of this.ghosts.values()) ghost.el.remove();
    this.ghosts.clear();
    this.compare = new Set(refs);
    for (const ref of refs) {
      const old = previous?.board.components.find((c) => c.ref === ref);
      if (!old || !this.hot.has(ref)) continue;
      const el = document.createElement('span');
      el.className = 'prior-hotspot';
      el.title = '上版 ' + ref;
      this.layer.prepend(el);
      this.ghosts.set(ref, { el, part: old });
    }
    this.paint();
  }
  toggle() {
    if (!this.renderer || !this.modelReady) return;
    this.mode = this.mode === '3d' ? 'plan' : '3d';
    this.paint();
  }
  fit() {
    if (this.camera && this.board) {
      const { width: w, height: h } = this.board,
        ratio = this.host.clientWidth / Math.max(this.host.clientHeight, 1);
      let d = Math.max(w / Math.max(ratio, 0.4), h * 0.9, w * 0.38);
      for (let n = 0; n < 4; n++) {
        this.camera.position.set(0.16 * d, 0.62 * d, 0.8 * d);
        this.camera.lookAt(0, 0, 0);
        this.camera.updateMatrixWorld();
        let extent = 0;
        for (const x of [-w / 2, w / 2])
          for (const z of [-h / 2, h / 2])
            for (const y of [-2, 4]) {
              const point = new T.Vector3(x, y, z).project(this.camera);
              extent = Math.max(extent, Math.abs(point.x) / 0.9, Math.abs(point.y) / 0.83);
            }
        d *= Math.max(0.8, extent);
      }
      this.controls.minDistance = d * 0.44;
      this.controls.maxDistance = d * 3;
      this.camera.position.set(0.16 * d, 0.62 * d, 0.8 * d);
      this.controls.target.set(0, 0, 0);
      this.controls.update();
    }
    this.paint();
  }
  resize() {
    const w = this.host.clientWidth,
      h = this.host.clientHeight;
    if (!w || !h) return;
    if (this.camera) {
      this.camera.aspect = w / h;
      this.camera.updateProjectionMatrix();
      this.renderer.setSize(w, h, false);
    }
    const p = Math.min(window.devicePixelRatio || 1, 2);
    this.plan.width = w * p;
    this.plan.height = h * p;
    this.plan.getContext('2d').setTransform(p, 0, 0, p, 0, 0);
    this.paint();
  }
  paintDecor() {
    for (const [ref, d] of this.decor) {
      const c = this.parts.get(ref),
        value = level(c, this.values);
      if (d.last === value) continue;
      d.last = value;
      const ctx = d.canvas.getContext('2d');
      ctx.clearRect(0, 0, 96, 96);
      if (c.kind === 'sevenseg') {
        display(ctx, 0, 0, 96, 96, value);
      } else if (c.kind === 'led' && value === 1) {
        const g = ctx.createRadialGradient(48, 48, 3, 48, 48, 44);
        g.addColorStop(0, '#fffce4');
        g.addColorStop(0.48, 'hsl(' + d.glowHue + ' 98% 71%)');
        g.addColorStop(1, 'hsl(' + d.glowHue + ' 95% 52% / .1)');
        ctx.fillStyle = g;
        ctx.fillRect(0, 0, 96, 96);
      } else if ((c.kind === 'button' || c.kind === 'dip') && value === 1) {
        ctx.fillStyle = '#d8efb4';
        ctx.fillRect(24, 42, 48, 12);
      }
      d.texture.needsUpdate = true;
    }
  }
  paint() {
    if (!this.board) return;
    const is3d = this.mode === '3d' && this.renderer && this.modelReady;
    if (this.renderer) this.renderer.domElement.style.display = is3d ? 'block' : 'none';
    this.plan.style.display = is3d ? 'none' : 'block';
    document.querySelector('#viewmode').textContent = is3d ? '俯视' : '三维';
    document.querySelector('#viewmode').disabled = !this.renderer || !this.modelReady;
    document.querySelector('#stage-hint').textContent = is3d
      ? '拖动旋转 · 滚轮缩放'
      : this.unavailable || this.modelError
        ? '俯视图 · ' + (this.unavailable || this.modelError)
        : '俯视图 · 位号坐标';
    const w = this.host.clientWidth,
      h = this.host.clientHeight;
    if (!w || !h) return;
    let scale = Math.min((w - 42) / this.board.width, (h - 50) / this.board.height);
    if (is3d) {
      this.paintDecor();
      this.renderer.render(this.world, this.camera);
    } else this.drawPlan(w, h, scale);
    for (const [ref, b] of this.hot) {
      const c = this.parts.get(ref),
        [x, z] = this.pos(c),
        [cw, ch] = this.size(c);
      let sx = w / 2 + x * scale,
        sy = h / 2 + z * scale,
        sz = scale;
      if (is3d) {
        const top = this.decor.get(ref)?.mesh.position.y ?? 2;
        this.position.set(x, top, z).project(this.camera);
        sx = ((1 + this.position.x) * w) / 2;
        sy = ((1 - this.position.y) * h) / 2;
        sz =
          h /
          (2 *
            Math.tan((this.camera.fov * Math.PI) / 360) *
            this.camera.position.distanceTo(new T.Vector3(x, top, z)));
      }
      const live = level(c, this.values);
      b.dataset.level = live == null ? 'unbound' : String(live);
      b.setAttribute('aria-label', '板上 ' + c.ref + ' · ' + (live == null ? '未绑定' : live));
      b.style.left = sx + 'px';
      b.style.top = sy + 'px';
      b.style.width = Math.max(15, cw * sz) + 'px';
      b.style.height = Math.max(13, ch * sz * 0.84) + 'px';
      const ghost = this.ghosts.get(ref);
      if (ghost) {
        const [gx, gz] = this.pos(ghost.part);
        let px = w / 2 + gx * scale,
          py = h / 2 + gz * scale;
        if (is3d) {
          this.position.set(gx, this.decor.get(ref)?.mesh.position.y ?? 2, gz).project(this.camera);
          px = ((1 + this.position.x) * w) / 2;
          py = ((1 - this.position.y) * h) / 2;
        }
        Object.assign(ghost.el.style, {
          left: px + 'px',
          top: py + 'px',
          width: Math.max(15, cw * sz) + 6 + 'px',
          height: Math.max(13, ch * sz * 0.84) + 6 + 'px',
        });
      }
      b.classList.toggle('selected', ref === this.selected);
      b.classList.toggle('compare', !!this.compare?.has(ref));
    }
  }
  drawPlan(w, h, s) {
    const ctx = this.plan.getContext('2d');
    ctx.clearRect(0, 0, w, h);
    ctx.save();
    ctx.translate((w - this.board.width * s) / 2, (h - this.board.height * s) / 2);
    ctx.scale(s, s);
    const bw = this.board.width,
      bh = this.board.height;
    ctx.fillStyle = '#245e49';
    ctx.strokeStyle = '#9dba80';
    ctx.lineWidth = 0.35;
    ctx.beginPath();
    ctx.roundRect(0, 0, bw, bh, 1.4);
    ctx.fill();
    ctx.stroke();
    for (const c of this.parts.values()) {
      const x = c.x,
        y = bh - c.y,
        [cw, ch] = this.size(c);
      ctx.save();
      ctx.translate(x, y);
      ctx.rotate((-(c.rotation || 0) * Math.PI) / 180);
      ctx.strokeStyle = c.modelPresent === false ? '#d89d60' : '#c2c9a0';
      ctx.lineWidth = 0.22;
      ctx.strokeRect(-cw / 2 - 0.3, -ch / 2 - 0.3, cw + 0.6, ch + 0.6);
      const val = level(c, this.values);
      ctx.fillStyle =
        {
          led: val === 1 ? '#ffdd72' : '#843c33',
          sevenseg: '#272c28',
          fpga: '#2a302f',
          button: '#b5b7a4',
          dip: '#a7503b',
          resistor: '#353634',
          fiducial: '#bfa870',
        }[c.kind] || '#657265';
      ctx.fillRect(-cw / 2, -ch / 2, cw, ch);
      if (c.kind === 'fpga') {
        ctx.fillStyle = '#b2b8a6';
        for (let q = 0; q < 16; q++) {
          const t = -cw * 0.44 + q * cw * 0.058;
          ctx.fillRect(t, -ch / 2 - 1.15, 0.38, 0.95);
          ctx.fillRect(t, ch / 2 + 0.2, 0.38, 0.95);
          ctx.fillRect(-cw / 2 - 1.15, t, 0.95, 0.38);
          ctx.fillRect(cw / 2 + 0.2, t, 0.95, 0.38);
        }
        ctx.fillStyle = '#cbd1ba';
        ctx.font = 'bold 2.6px monospace';
        ctx.textAlign = 'center';
        ctx.fillText('FPGA', 0, 0.85);
      } else if (c.kind === 'sevenseg') {
        display(ctx, -cw * 0.43, -ch * 0.45, cw * 0.86, ch * 0.9, val);
      } else if (c.kind === 'button') {
        ctx.fillStyle = val === 1 ? '#495246' : '#73796c';
        ctx.beginPath();
        ctx.arc(0, 0, cw * 0.32, 0, Math.PI * 2);
        ctx.fill();
      } else if (c.kind === 'dip') {
        ctx.fillStyle = '#e6deb4';
        ctx.fillRect(-cw * 0.2, val === 1 ? -ch * 0.37 : -ch * 0.05, cw * 0.4, ch * 0.4);
      }
      ctx.restore();
      if (!['resistor', 'fiducial'].includes(c.kind)) {
        ctx.fillStyle = '#e0e7d1';
        ctx.font = 'bold 1.75px monospace';
        ctx.textAlign = 'center';
        ctx.fillText(c.ref, x, y + ch / 2 + 2.8);
      }
    }
    ctx.restore();
  }
}
