// Circular HUD drawn around the iris. Each state is a set of target values and
// every frame eases toward them, so states blend instead of cutting.

import { LiquidEye } from "./liquid.js";

const TAU = Math.PI * 2;
const SIZE = 660;      // Drawing units; matches #rings in eye.css
const BEZEL = 128;     // Outer edge of the chrome ring around the iris
const IRIS = 78;
const BARS = 96;

const TARGETS = {
  idle:      { spin: 0.05, outer: 0.34, arcs: 0,    waves: 0, bars: 0, core: 0 },
  listening: { spin: 0.12, outer: 0.5,  arcs: 0,    waves: 1, bars: 0, core: 0.15 },
  thinking:  { spin: 0.9,  outer: 0.6,  arcs: 1,    waves: 0, bars: 0, core: 1 },
  speaking:  { spin: 0.16, outer: 0.5,  arcs: 0,    waves: 0, bars: 1, core: 0.3 },
  alert:     { spin: 0.03, outer: 0.7,  arcs: 0.25, waves: 0, bars: 0, core: 0.5 },
};
const CYAN = [134, 220, 234];
const CRIMSON = [255, 42, 75];

export class EyeHud {
  constructor(canvas, getBands, image) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.getBands = getBands;
    this.state = "idle";
    this.now = { ...TARGETS.idle };
    this.color = [...CYAN];
    this.levels = new Float32Array(BARS / 2);
    this.angle = 0;
    this.scan = 0;
    this.level = 0;        // Smoothed microphone level
    this.levelTarget = 0;
    this.loudness = 0;     // Loudness of his own voice
    this.waves = [];
    this.waveClock = 0;
    this.calm = matchMedia("(prefers-reduced-motion: reduce)");
    LiquidEye.create(image).then((eye) => { this.eye = eye; });
    const resize = () => {
      const ratio = devicePixelRatio || 1;
      this.canvas.width = Math.round(this.canvas.clientWidth * ratio);
      this.canvas.height = this.canvas.width;
    };
    new ResizeObserver(resize).observe(canvas);
    resize();
    this.last = performance.now();
    this.loop = (time) => {
      this.frame(Math.min(0.1, (time - this.last) / 1000));
      this.last = time;
      this.next = requestAnimationFrame(this.loop);
    };
    this.setVisible(true);
  }

  /** Drawing stops in the tray, where nobody sees it. */
  setVisible(visible) {
    cancelAnimationFrame(this.next);
    if (visible) this.next = requestAnimationFrame(this.loop);
  }

  setState(state) {
    this.state = state;
    if (state !== "listening") this.levelTarget = 0;
  }

  setLevel(level) { this.levelTarget = level; }

  frame(dt) {
    const ease = 1 - Math.exp(-dt * 5);
    const target = TARGETS[this.state];
    for (const key in target) this.now[key] += (target[key] - this.now[key]) * ease;
    const tint = this.state === "alert" ? CRIMSON : CYAN;
    this.color = this.color.map((c, i) => c + (tint[i] - c) * ease);
    this.level += (this.levelTarget - this.level) * (1 - Math.exp(-dt * 16));
    const motion = this.calm.matches ? 0.25 : 1;
    this.angle += dt * this.now.spin * motion;
    this.scan += dt * 2.4 * motion;

    const { ctx } = this;
    const scale = this.canvas.width / SIZE;
    ctx.setTransform(scale, 0, 0, scale, this.canvas.width / 2, this.canvas.height / 2);
    ctx.clearRect(-SIZE / 2, -SIZE / 2, SIZE, SIZE);
    this.drawOuter();
    if (this.now.core > 0.01) this.drawCore();
    if (this.now.arcs > 0.01) this.drawArcs();
    this.drawWaves(dt);
    if (this.now.bars > 0.01) this.drawBars();
    this.eye?.frame(dt, this.state, this.state === "listening" ? this.level : this.loudness);
  }

  ink(alpha) {
    const [r, g, b] = this.color;
    return `rgb(${r | 0} ${g | 0} ${b | 0} / ${Math.max(0, Math.min(1, alpha))})`;
  }

  arc(radius, from, to, width, alpha) {
    const { ctx } = this;
    ctx.beginPath();
    ctx.arc(0, 0, radius, from, to);
    ctx.lineWidth = width;
    ctx.strokeStyle = this.ink(alpha);
    ctx.stroke();
  }

  drawOuter() {
    const { ctx, angle } = this;
    const alpha = this.now.outer;
    this.arc(288, 0, TAU, 1, alpha * 0.45);
    // Tick ring, with a longer mark every 15 degrees.
    for (const [step, length, strength] of [[TAU / 120, 5, 0.5], [TAU / 24, 11, 0.95]]) {
      ctx.beginPath();
      for (let a = 0; a < TAU - 1e-6; a += step) {
        const c = Math.cos(a + angle), s = Math.sin(a + angle);
        ctx.moveTo(c * 281, s * 281);
        ctx.lineTo(c * (281 - length), s * (281 - length));
      }
      ctx.lineWidth = 1;
      ctx.strokeStyle = this.ink(alpha * strength);
      ctx.stroke();
    }
    // Three long segments turning the other way.
    for (let i = 0; i < 3; i++) {
      const start = -angle * 1.6 + (i * TAU) / 3;
      this.arc(298, start, start + 0.85, 2, alpha);
    }
  }

  drawCore() {
    const { ctx } = this;
    const pulse = 0.75 + 0.25 * Math.sin(this.scan * 2.2);
    const glow = ctx.createRadialGradient(0, 0, 4, 0, 0, BEZEL);
    glow.addColorStop(0, this.ink(0.55 * this.now.core * pulse));
    glow.addColorStop(0.55, this.ink(0.16 * this.now.core * pulse));
    glow.addColorStop(1, this.ink(0));
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(0, 0, BEZEL, 0, TAU);
    ctx.fill();
  }

  drawArcs() {
    const { ctx, scan } = this;
    const alpha = this.now.arcs;
    // [radius, speed, segments, sweep, width]
    for (const [radius, speed, count, sweep, width] of [
      [146, 1.5, 3, 1.1, 3], [162, -2.1, 5, 0.5, 1.5], [184, 1.05, 2, 1.7, 5],
      [206, -1.3, 8, 0.24, 7], [232, 0.8, 4, 0.7, 1.5],
    ]) {
      for (let i = 0; i < count; i++) {
        const start = scan * speed + (i * TAU) / count;
        this.arc(radius, start, start + sweep, width, alpha * 0.72);
      }
    }
    // Scanner: a bright line trailing a soft wedge.
    const sweep = ctx.createConicGradient(scan * 1.3, 0, 0);
    sweep.addColorStop(0, this.ink(0));
    sweep.addColorStop(0.8, this.ink(0));
    sweep.addColorStop(1, this.ink(0.34 * alpha));
    ctx.fillStyle = sweep;
    ctx.beginPath();
    ctx.arc(0, 0, 270, 0, TAU);
    ctx.arc(0, 0, IRIS, 0, TAU, true);
    ctx.fill();
  }

  drawWaves(dt) {
    // A new ring leaves the bezel at a steady pace; loudness sets its strength.
    if (this.state === "listening") {
      this.waveClock += dt * (1.6 + this.level * 5);
      if (this.waveClock >= 1) {
        this.waveClock = 0;
        this.waves.push({ age: 0, power: 0.22 + this.level * 0.78 });
      }
    }
    this.waves = this.waves.filter((wave) => (wave.age += dt / 1.5) < 1);
    for (const wave of this.waves) {
      const reach = 1 - (1 - wave.age) ** 2;
      this.arc(BEZEL + reach * 150, 0, TAU, 1 + wave.power * 4, (1 - wave.age) * wave.power);
    }
    if (this.now.waves > 0.01) {
      this.arc(BEZEL + 4 + this.level * 16, 0, TAU, 2 + this.level * 5, this.now.waves * (0.5 + this.level * 0.5));
    }
  }

  drawBars() {
    const { ctx } = this;
    const bands = this.getBands(BARS / 2);
    ctx.lineWidth = 3.2;
    ctx.lineCap = "round";
    let total = 0;
    for (let i = 0; i < BARS / 2; i++) {
      this.levels[i] += (bands[i] - this.levels[i]) * 0.45;
      const value = this.levels[i];
      total += value;
      // Starts outside the splash, where the bars stay visible.
      const inner = 204;
      const outer = inner + 3 + value ** 1.5 * 84;
      ctx.strokeStyle = this.ink(this.now.bars * (0.3 + value * 0.7));
      ctx.beginPath();
      // Mirrored left and right, with low frequencies at the bottom.
      for (const side of [1, -1]) {
        const a = Math.PI / 2 + side * ((i + 0.5) / (BARS / 2)) * Math.PI;
        ctx.moveTo(Math.cos(a) * inner, Math.sin(a) * inner);
        ctx.lineTo(Math.cos(a) * outer, Math.sin(a) * outer);
      }
      ctx.stroke();
    }
    ctx.lineCap = "butt";
    const loudness = total / (BARS / 2);
    this.loudness = this.state === "speaking" ? Math.min(1, loudness * 1.8) : 0;
    this.arc(IRIS + 6 + loudness * 10, 0, TAU, 1.5 + loudness * 5, this.now.bars * (0.25 + loudness * 0.7));
    this.arc(BEZEL + 6 + loudness * 24, 0, TAU, 2, this.now.bars * loudness);
  }
}
