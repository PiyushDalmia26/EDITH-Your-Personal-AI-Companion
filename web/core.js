/* EDITH's animated AI core: a rotating point-sphere with orbit rings, drawn on a canvas.
   States: idle, busy (thinking), cloud (a cloud brain is answering), offline. */
'use strict';

window.EdithCore = (function () {
  const TAU = Math.PI * 2;
  const COLORS = {
    idle: [44, 213, 255],
    busy: [120, 230, 255],
    cloud: [169, 139, 255],
    offline: [255, 92, 112],
  };
  const SPEED = { idle: 0.16, busy: 0.85, cloud: 0.6, offline: 0.04 };

  function fibonacciSphere(n) {
    const pts = [];
    const golden = Math.PI * (3 - Math.sqrt(5));
    for (let i = 0; i < n; i++) {
      const y = 1 - (i / (n - 1)) * 2;
      const r = Math.sqrt(1 - y * y);
      const th = golden * i;
      pts.push([Math.cos(th) * r, y, Math.sin(th) * r]);
    }
    return pts;
  }

  function circlePath(kind, k, steps) {
    const out = [];
    for (let i = 0; i <= steps; i++) {
      const a = (i / steps) * TAU;
      if (kind === 'lat') {
        const y = k, r = Math.sqrt(1 - y * y);
        out.push([Math.cos(a) * r, y, Math.sin(a) * r]);
      } else {
        out.push([Math.cos(k) * Math.cos(a), Math.sin(a), Math.sin(k) * Math.cos(a)]);
      }
    }
    return out;
  }

  function glowSprite(rgb) {
    const s = document.createElement('canvas');
    s.width = s.height = 64;
    const g = s.getContext('2d');
    const grad = g.createRadialGradient(32, 32, 0, 32, 32, 32);
    grad.addColorStop(0, 'rgba(255,255,255,1)');
    grad.addColorStop(0.18, `rgba(${rgb},0.95)`);
    grad.addColorStop(0.5, `rgba(${rgb},0.25)`);
    grad.addColorStop(1, `rgba(${rgb},0)`);
    g.fillStyle = grad;
    g.fillRect(0, 0, 64, 64);
    return s;
  }

  class Core {
    constructor(canvas) {
      this.canvas = canvas;
      this.ctx = canvas.getContext('2d');
      this.state = 'idle';
      this.color = COLORS.idle.slice();
      this.rot = 0;
      this.t = 0;
      this.running = false;
      this.reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      this.points = fibonacciSphere(320);
      this.lines = [];
      [-0.66, -0.33, 0, 0.33, 0.66].forEach((y) => this.lines.push(circlePath('lat', y, 64)));
      for (let m = 0; m < 6; m++) this.lines.push(circlePath('lon', (m / 6) * Math.PI, 64));
      this.orbits = [
        { rx: 1.55, ry: 0.36, tilt: -0.32, speed: 0.55, phase: 0.4, size: 1.0 },
        { rx: 1.35, ry: 0.52, tilt: 0.42, speed: -0.38, phase: 2.3, size: 0.8 },
        { rx: 1.8, ry: 0.22, tilt: 0.08, speed: 0.25, phase: 4.1, size: 0.9 },
      ];
      this.stars = Array.from({ length: 70 }, () => ({ x: Math.random(), y: Math.random(), r: Math.random() * 1.2 + 0.3, p: Math.random() * TAU }));
      this.sprites = {};
      this.resize = this.resize.bind(this);
      this.loop = this.loop.bind(this);
      new ResizeObserver(this.resize).observe(canvas);
      document.addEventListener('visibilitychange', () => { if (!document.hidden) this.start(); });
      this.resize();
    }

    sprite() {
      const key = this.color.map((v) => Math.round(v / 8)).join(',');
      if (!this.sprites[key]) this.sprites[key] = glowSprite(this.color.map(Math.round).join(','));
      return this.sprites[key];
    }

    resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const { width, height } = this.canvas.getBoundingClientRect();
      if (!width || !height) return;
      this.w = width; this.h = height;
      this.canvas.width = Math.round(width * dpr);
      this.canvas.height = Math.round(height * dpr);
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      this.draw();
    }

    setState(state) {
      if (!COLORS[state]) state = 'idle';
      this.state = state;
      if (this.reduced) { this.color = COLORS[state].slice(); this.draw(); }
    }

    start() {
      if (this.running || this.reduced) { this.draw(); return; }
      this.running = true;
      this.last = performance.now();
      requestAnimationFrame(this.loop);
    }

    stop() { this.running = false; }

    loop(now) {
      if (!this.running) return;
      if (document.hidden || !this.canvas.offsetParent) { this.running = false; return; }
      const dt = Math.min(0.05, (now - this.last) / 1000);
      if (dt < 1 / 45) { requestAnimationFrame(this.loop); return; }
      this.last = now;
      this.t += dt;
      this.rot += dt * SPEED[this.state];
      const target = COLORS[this.state];
      for (let i = 0; i < 3; i++) this.color[i] += (target[i] - this.color[i]) * Math.min(1, dt * 3);
      this.draw();
      requestAnimationFrame(this.loop);
    }

    project(p, cosY, sinY, cosX, sinX) {
      const x1 = p[0] * cosY + p[2] * sinY;
      const z1 = -p[0] * sinY + p[2] * cosY;
      const y2 = p[1] * cosX - z1 * sinX;
      const z2 = p[1] * sinX + z1 * cosX;
      return [x1, y2, z2];
    }

    draw() {
      const { ctx, w, h } = this;
      if (!w) return;
      const rgb = this.color.map(Math.round).join(',');
      const busy = this.state === 'busy' || this.state === 'cloud';
      const pulse = 0.5 + 0.5 * Math.sin(this.t * (busy ? 5 : 1.6));
      const cx = w / 2, cy = h * 0.46;
      const R = Math.min(w * 0.25, h * 0.31);
      ctx.clearRect(0, 0, w, h);

      // background stars
      for (const s of this.stars) {
        const a = 0.15 + 0.35 * (0.5 + 0.5 * Math.sin(this.t * 1.3 + s.p));
        ctx.fillStyle = `rgba(${rgb},${a})`;
        ctx.beginPath(); ctx.arc(s.x * w, s.y * h, s.r, 0, TAU); ctx.fill();
      }

      // halo
      let g = ctx.createRadialGradient(cx, cy, R * 0.2, cx, cy, R * 2.3);
      g.addColorStop(0, `rgba(${rgb},${0.22 + 0.1 * pulse})`);
      g.addColorStop(0.45, `rgba(${rgb},0.07)`);
      g.addColorStop(1, `rgba(${rgb},0)`);
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, w, h);

      // floor rings
      const fy = cy + R * 1.22;
      for (let i = 0; i < 6; i++) {
        const rx = R * (0.55 + i * 0.28);
        ctx.strokeStyle = `rgba(${rgb},${0.32 - i * 0.045})`;
        ctx.lineWidth = 1;
        ctx.setLineDash(i % 2 ? [3, 6] : []);
        ctx.lineDashOffset = -this.t * 12 * (i % 2 ? 1 : -1);
        ctx.beginPath(); ctx.ellipse(cx, fy, rx, rx * 0.17, 0, 0, TAU); ctx.stroke();
      }
      ctx.setLineDash([]);

      const ay = this.rot, ax = 0.38;
      const cosY = Math.cos(ay), sinY = Math.sin(ay), cosX = Math.cos(ax), sinX = Math.sin(ax);

      // back halves of orbits
      this.drawOrbits(cx, cy, R, rgb, true);

      // sphere grid lines
      ctx.lineWidth = 0.9;
      for (const line of this.lines) {
        let prev = null;
        for (const p of line) {
          const q = this.project(p, cosY, sinY, cosX, sinX);
          if (prev) {
            const z = (q[2] + prev[2]) / 2;
            ctx.strokeStyle = `rgba(${rgb},${0.05 + 0.3 * ((z + 1) / 2)})`;
            ctx.beginPath(); ctx.moveTo(cx + prev[0] * R, cy + prev[1] * R); ctx.lineTo(cx + q[0] * R, cy + q[1] * R); ctx.stroke();
          }
          prev = q;
        }
      }

      // points
      for (const p of this.points) {
        const q = this.project(p, cosY, sinY, cosX, sinX);
        const depth = (q[2] + 1) / 2;
        ctx.fillStyle = `rgba(${rgb},${0.12 + 0.8 * depth})`;
        ctx.beginPath(); ctx.arc(cx + q[0] * R, cy + q[1] * R, 0.6 + 1.3 * depth, 0, TAU); ctx.fill();
      }

      // inner glow and rim
      g = ctx.createRadialGradient(cx, cy, 0, cx, cy, R);
      g.addColorStop(0, `rgba(${rgb},${0.18 + 0.12 * pulse})`);
      g.addColorStop(0.7, `rgba(${rgb},0.05)`);
      g.addColorStop(1, `rgba(${rgb},0.0)`);
      ctx.fillStyle = g;
      ctx.beginPath(); ctx.arc(cx, cy, R, 0, TAU); ctx.fill();
      ctx.strokeStyle = `rgba(${rgb},${0.55 + 0.25 * pulse})`;
      ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.arc(cx, cy, R, 0, TAU); ctx.stroke();
      ctx.strokeStyle = `rgba(${rgb},0.18)`;
      ctx.lineWidth = 6;
      ctx.beginPath(); ctx.arc(cx, cy, R + 5, 0, TAU); ctx.stroke();

      // rotating tick ring
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(this.t * 0.15);
      ctx.strokeStyle = `rgba(${rgb},0.45)`;
      ctx.lineWidth = 1;
      for (let i = 0; i < 72; i++) {
        const a = (i / 72) * TAU, r1 = R * 1.12, r2 = R * (i % 6 ? 1.15 : 1.2);
        ctx.beginPath(); ctx.moveTo(Math.cos(a) * r1, Math.sin(a) * r1); ctx.lineTo(Math.cos(a) * r2, Math.sin(a) * r2); ctx.stroke();
      }
      ctx.restore();

      // front halves of orbits
      this.drawOrbits(cx, cy, R, rgb, false);
    }

    drawOrbits(cx, cy, R, rgb, back) {
      const { ctx } = this;
      const spr = this.sprite();
      for (const o of this.orbits) {
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(o.tilt);
        ctx.strokeStyle = `rgba(${rgb},${back ? 0.12 : 0.35})`;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.ellipse(0, 0, R * o.rx, R * o.ry, 0, back ? Math.PI : 0, back ? TAU : Math.PI);
        ctx.stroke();
        const a = o.phase + this.t * o.speed;
        const sinA = Math.sin(a);
        if ((sinA < 0) === back) {
          const x = Math.cos(a) * R * o.rx, y = sinA * R * o.ry;
          const s = 26 * o.size * (back ? 0.6 : 1);
          ctx.globalAlpha = back ? 0.5 : 1;
          ctx.drawImage(spr, x - s / 2, y - s / 2, s, s);
          ctx.globalAlpha = 1;
        }
        ctx.restore();
      }
    }
  }

  let instance = null;
  return {
    mount(canvas) { instance = new Core(canvas); instance.start(); return instance; },
    setState(s) { if (instance) instance.setState(s); },
    start() { if (instance) instance.start(); },
  };
})();
