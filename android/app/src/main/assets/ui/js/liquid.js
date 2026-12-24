// The living eye. The still image is the only texture: a shader keeps the iris
// steady while the liquid metal around it splashes, retracts and forms eyelids.

const CENTRE = [176, 322.5];   // Iris centre, in units of the original small image
const HALF = 330 / 1.62;       // Half the canvas width, in the same units
const DETAIL = 4;               // Image pixels for each unit used here
const MAX_PIXELS = 1600;       // About the resolution of the image
const LAYERS = 3;

// splash: resting reach of the metal, react: how far loudness throws it,
// pace: speed of the flow, pupil: above 1 dilates.
const MOODS = {
  idle:      { splash: 0.72, react: 0,    pace: 0.8, pupil: 1 },
  listening: { splash: 0.55, react: 0.55,  pace: 1,   pupil: 1.22 },
  thinking:  { splash: 0.85, react: 0,    pace: 2.2, pupil: 0.82 },
  speaking:  { splash: 0.6,  react: 0.8,  pace: 1.3, pupil: 1.05 },
  alert:     { splash: 1.1,  react: 0,    pace: 2.6, pupil: 0.7 },
};

const VERTEX = `
attribute vec2 at;
varying vec2 p;
void main() { p = vec2(at.x, -at.y) * ${HALF.toFixed(3)}; gl_Position = vec4(at, 0.0, 1.0); }`;

const FRAGMENT = `
precision highp float;
varying vec2 p;
uniform sampler2D image;
uniform vec2 size, gaze;
uniform float time, pupil, lids;
uniform vec3 layers[${LAYERS}];   // reach, angle, mirror

const float SOCKET = 53.0, RIM = 79.0;

float hash(vec2 v) { return fract(sin(dot(v, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 v) {
  vec2 i = floor(v), f = fract(v);
  f = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x),
             mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y) * 2.0 - 1.0;
}
vec3 photo(vec2 v) {
  vec2 uv = (v + vec2(${CENTRE.map((n) => n.toFixed(1)).join(", ")})) / size;
  vec2 edge = smoothstep(vec2(0), vec2(0.06), uv) * smoothstep(vec2(0), vec2(0.06), 1.0 - uv);
  return texture2D(image, clamp(uv, 0.0, 1.0)).rgb * edge.x * edge.y;
}
vec2 polar(float r, float a) { return r * vec2(cos(a), sin(a)); }

void main() {
  float r = length(p), a = atan(p.y, p.x);
  vec2 way = p / max(r, 0.001);
  vec3 color = vec3(0);

  // Liquid metal: the splash of the photo, stretched along each ray from the
  // rim. Extra copies at other angles keep the outline changing.
  float outside = smoothstep(RIM - 9.0, RIM + 7.0, r);
  if (outside > 0.0) {
    for (int i = 0; i < ${LAYERS}; i++) {
      vec3 layer = layers[i];
      float seed = float(i) * 17.0;
      float reach = max(0.03, layer.x * (1.0 + 0.42 * noise(way * 1.7 + vec2(seed, time * 0.55))));
      float from = RIM + (r - RIM) / reach;
      float flow = 0.10 * noise(vec2(r * 0.035 - time * 0.7, seed) + way * 1.3);
      vec3 metal = photo(polar(from, (a + flow) * layer.z + layer.y));
      color = max(color, metal * smoothstep(0.03, 0.22, layer.x) * outside);
    }
  }

  // Chrome ring: fixed in place, with its reflections drifting.
  if (r < RIM + 7.0) {
    float ring = smoothstep(SOCKET, SOCKET + 8.0, r);
    float drift = 0.10 * ring * noise(vec2(r * 0.06, time * 0.45) + way);
    vec3 chrome = photo(polar(r, a + drift));

    // Iris: looks around a little, and the pupil opens and closes.
    float inside = 1.0 - smoothstep(SOCKET - 9.0, SOCKET - 1.0, r);
    vec2 look = p - gaze * inside;
    float reachIn = min(length(look) / 48.0, 1.0);
    vec2 eye = look * mix(1.0, pow(max(reachIn, 0.02), pupil - 1.0), inside);
    chrome = mix(chrome, photo(eye), 1.0 - ring);

    // Glass over the iris: reflections that stay put while the eye moves.
    vec2 spot = (p - vec2(-15.0, -19.0)) * mat2(0.78, 0.62, -0.62, 0.78);
    float bend = spot.x + spot.y * spot.y * 0.018;
    float window = (1.0 - smoothstep(3.0, 4.6, abs(bend))) * (1.0 - smoothstep(7.0, 9.0, abs(spot.y)))
                 * smoothstep(0.35, 0.9, abs(spot.y - 0.6));
    float dot2 = 1.0 - smoothstep(1.4, 2.6, length(p - vec2(16.0, 20.0)));
    float rim = smoothstep(36.0, 47.0, r) * (1.0 - smoothstep(47.0, 51.0, r)) * smoothstep(0.35, 1.0, dot(way, vec2(0.45, 0.89)));
    chrome += (vec3(0.80, 0.93, 1.0) * (window * 0.62 + dot2 * 0.42) + vec3(0.25, 0.45, 0.55) * rim * 0.45) * (1.0 - ring);

    // Eyelids: the same chrome, closing from above and below.
    float gap = (1.0 - lids) * sqrt(max(0.0, 1.0 - pow(p.x / 58.0, 2.0))) * 54.0;
    float lid = smoothstep(gap - 1.2, gap + 1.2, abs(p.y)) * (1.0 - smoothstep(SOCKET - 2.0, SOCKET + 5.0, r));
    if (lids > 0.01 && lid > 0.0) {
      float up = p.y < 0.0 ? -1.0 : 1.0;
      float depth = clamp((abs(p.y) - gap) / 54.0, 0.0, 1.0);
      vec3 skin = photo(polar(57.0 + 20.0 * depth, up * 1.5708 - up * p.x / 60.0));
      skin = mix(skin, vec3(dot(skin, vec3(0.333))), 0.6) * (0.55 + 0.6 * depth);
      float seam = abs(p.y) - gap;
      skin += 0.55 * exp(-pow((seam - 3.5) / 1.8, 2.0));
      skin *= smoothstep(0.0, 2.0, seam);
      chrome = mix(chrome, skin, lid);
    }
    color = max(color, chrome * (1.0 - outside));
  }
  // Fade out before the edge of the canvas, so its square never shows.
  gl_FragColor = vec4(color * (1.0 - smoothstep(165.0, 200.0, r)), 1.0);
}`;

const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
const smooth = (value) => value * value * (3 - 2 * value);

export class LiquidEye {
  /** Replace the image with a live canvas, or return null and keep the image. */
  static async create(image) {
    try {
      await image.decode();
      return new LiquidEye(image);
    } catch (error) {
      console.info("Showing the still eye:", error.message);
      return null;
    }
  }

  constructor(image) {
    this.canvas = document.createElement("canvas");
    this.canvas.className = "liquid";
    this.canvas.setAttribute("aria-hidden", "true");
    const gl = this.gl = ["webgl2", "webgl"].reduce(
      (found, kind) => found ?? this.canvas.getContext(kind, { alpha: false, antialias: false, depth: false }), null);
    if (!gl) throw new Error("no WebGL");
    const program = this.build();
    this.at = (name) => gl.getUniformLocation(program, name);
    this.places = Object.fromEntries(["gaze", "time", "pupil", "lids", "layers"].map((n) => [n, this.at(n)]));
    gl.uniform2f(this.at("size"), image.naturalWidth / DETAIL, image.naturalHeight / DETAIL);
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, image);
    // Smaller copies keep the metal clean on small windows. Only WebGL 2 makes them for any size.
    const copies = "drawBuffers" in gl;
    if (copies) gl.generateMipmap(gl.TEXTURE_2D);
    for (const [key, value] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE],
      [gl.TEXTURE_MIN_FILTER, copies ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, key, value);

    this.time = 0;
    this.mood = { ...MOODS.idle };
    this.open = 0;            // 0 is a smooth closed eye, 1 is fully awake
    this.awake = true;
    this.burst = 0;
    this.power = 0;
    this.gaze = [0, 0];
    this.look = [0, 0];
    this.nextLook = 2;
    this.blink = 1;           // Progress of the current blink; 1 means none
    this.nextBlink = 3.5;
    this.drops = [1, 2].map((i) => ({ age: i * 0.4, life: 3, angle: i * 2.1, mirror: i % 2 ? -1 : 1 }));
    this.calm = matchMedia("(prefers-reduced-motion: reduce)");

    image.after(this.canvas);
    image.hidden = true;
    this.canvas.addEventListener("webglcontextlost", () => {
      this.lost = true;
      this.canvas.remove();
      image.hidden = false;
    });
    const resize = () => {
      const pixels = Math.min(MAX_PIXELS, Math.round(this.canvas.clientWidth * (devicePixelRatio || 1)));
      this.canvas.width = this.canvas.height = pixels;
      gl.viewport(0, 0, pixels, pixels);
    };
    new ResizeObserver(resize).observe(this.canvas);
    resize();
  }

  build() {
    const { gl } = this;
    const program = gl.createProgram();
    for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const at = gl.getAttribLocation(program, "at");
    gl.enableVertexAttribArray(at);
    gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 0, 0);
    return program;
  }

  /** Throw the metal outwards once, when DEUS wakes up. */
  splash() { this.burst = 1; }

  /** Draw the metal in and close the lids. */
  sleep() { this.awake = false; }

  frame(dt, state, loudness) {
    if (this.lost) return;
    const calm = this.calm.matches;
    const mood = MOODS[state];
    const ease = 1 - Math.exp(-dt * 5);
    for (const key in mood) this.mood[key] += (mood[key] - this.mood[key]) * ease;
    this.power += (loudness - this.power) * (1 - Math.exp(-dt * (loudness > this.power ? 18 : 7)));
    this.open = clamp(this.open + (this.awake ? dt / 1.1 : -dt / 0.5), 0, 1);
    this.burst *= Math.exp(-dt * 2.2);
    this.time += dt * this.mood.pace * (calm ? 0 : 1);

    // Metal follows the lids: it leaves last when waking and first when closing.
    const metal = smooth(clamp(this.open * 1.7 - 0.7, 0, 1));
    const reach = Math.min(1.25, this.mood.splash + this.mood.react * this.power + this.burst * 0.6) * metal;
    const layers = [reach, 0, 1];
    for (const drop of this.drops) {
      drop.age += (dt * this.mood.pace) / drop.life;
      if (drop.age >= 1) Object.assign(drop, {
        age: 0, life: 2.4 + Math.random() * 2, angle: Math.random() * Math.PI * 2, mirror: Math.random() < 0.5 ? -1 : 1,
      });
      layers.push(calm ? 0 : reach * 1.05 * Math.sin(drop.age * Math.PI) ** 1.4, drop.angle, drop.mirror);
    }

    this.nextBlink -= dt;
    if (this.nextBlink < 0 && !calm) {
      this.blink = 0;
      // Now and then a quick double blink.
      this.nextBlink = Math.random() < 0.15 ? 0.45 : 4 + Math.random() * 6;
    }
    this.blink = Math.min(1, this.blink + dt / 0.36);
    const shut = Math.max(1 - smooth(clamp(this.open * 1.7, 0, 1)), smooth(clamp(Math.sin(this.blink * Math.PI) * 1.35, 0, 1)));

    this.nextLook -= dt;
    if (this.nextLook < 0) {
      // Looks straight at the user while talking, wanders a little otherwise.
      const range = calm || state === "listening" || state === "speaking" ? 0 : state === "thinking" ? 4 : 2.2;
      const angle = Math.random() * Math.PI * 2;
      this.look = [Math.cos(angle) * range, Math.sin(angle) * range * 0.6];
      this.nextLook = state === "thinking" ? 0.5 + Math.random() * 0.7 : 1.5 + Math.random() * 3;
    }
    const dart = 1 - Math.exp(-dt * 22);
    this.gaze = this.gaze.map((value, i) => value + (this.look[i] - value) * dart);

    const { gl, places } = this;
    gl.uniform1f(places.time, this.time);
    gl.uniform1f(places.pupil, this.mood.pupil + this.power * 0.12);
    gl.uniform1f(places.lids, shut);
    gl.uniform2f(places.gaze, ...this.gaze);
    gl.uniform3fv(places.layers, layers);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }
}
