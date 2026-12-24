// Plays speech chunks back to back and exposes the live spectrum.

export class Speech {
  constructor(onChunk, onFinished) {
    this.onChunk = onChunk;
    this.onFinished = onFinished;
    this.volume = 0.85;
    this.level = 1;
    this.paused = false;
    this.metallic = false;
    this.epoch = 0;
    this.queue = [];
    this.source = null;
    this.playing = false;
  }

  open() {
    if (!this.context) {
      const ctx = (this.context = new AudioContext({ sampleRate: 48000 }));
      this.input = ctx.createGain();
      const warmth = new BiquadFilterNode(ctx, { type: "lowshelf", frequency: 190, gain: 4 });
      // A very short feedback delay adds a faint metallic resonance.
      const delay = new DelayNode(ctx, { delayTime: 0.011 });
      const feedback = new GainNode(ctx, { gain: 0.32 });
      this.wet = new GainNode(ctx, { gain: 0 });
      this.analyser = new AnalyserNode(ctx, { fftSize: 512, smoothingTimeConstant: 0.72 });
      this.output = new GainNode(ctx, { gain: this.volume });
      this.input.connect(warmth).connect(this.analyser);
      warmth.connect(delay).connect(feedback).connect(delay);
      delay.connect(this.wet).connect(this.analyser);
      // Volume comes after the analyser, so a quiet setting still animates.
      this.analyser.connect(this.output).connect(ctx.destination);
      this.spectrum = new Uint8Array(this.analyser.frequencyBinCount);
      this.setMetallic(this.metallic);
    }
    if (this.context.state === "suspended" && !this.paused) this.context.resume();
  }

  setVolume(value) {
    this.volume = value;
    this.output?.gain.setTargetAtTime(value * this.level, this.context.currentTime, 0.02);
  }

  // Quieter while somebody may be talking to him, and 0 pauses in the middle of the word.
  duck(level) {
    if (!this.context) return;
    if (level) this.level = level;
    this.paused = !level;
    if (this.paused) this.context.suspend();
    else this.context.resume();
    this.setVolume(this.volume);
  }

  setMetallic(on) {
    this.metallic = on;
    if (this.wet) this.wet.gain.value = on ? 0.38 : 0;
  }

  // A short, quiet tone that says "listening" without having to look.
  chime() {
    this.open();
    const now = this.context.currentTime;
    const tone = new OscillatorNode(this.context, { type: "sine", frequency: 660 });
    const level = new GainNode(this.context, { gain: 0 });
    level.gain.setValueAtTime(0.0001, now);
    level.gain.linearRampToValueAtTime(0.12, now + 0.01);
    level.gain.exponentialRampToValueAtTime(0.001, now + 0.13);
    tone.connect(level).connect(this.output);
    tone.start(now);
    tone.stop(now + 0.14);
  }

  async enqueue(chunk) {
    this.open();
    const epoch = this.epoch;
    const entry = { ...chunk, buffer: null, settled: false };
    this.queue.push(entry);
    try {
      const bytes = Uint8Array.from(atob(chunk.audio), (c) => c.charCodeAt(0));
      entry.buffer = await this.context.decodeAudioData(bytes.buffer);
    } catch (error) {
      console.error("Could not decode speech", error);
    }
    entry.settled = true;
    entry.audio = null;
    if (epoch === this.epoch) this.advance();
  }

  advance() {
    if (this.playing || !this.queue[0]?.settled) return;
    const entry = this.queue.shift();
    const epoch = this.epoch;
    const done = () => {
      if (epoch !== this.epoch) return;
      this.playing = false;
      if (entry.last) this.onFinished(entry.turn);
      else this.advance();
    };
    this.playing = true;
    this.onChunk(entry.text);
    if (!entry.buffer) return done();
    this.source = new AudioBufferSourceNode(this.context, { buffer: entry.buffer });
    this.source.connect(this.input);
    this.source.onended = done;
    this.source.start();
  }

  stop() {
    this.epoch += 1;
    if (this.paused || this.level < 1) this.duck(1);
    this.queue = [];
    this.playing = false;
    try { this.source?.stop(); } catch { /* never started */ }
    this.source = null;
  }

  // Voice-range bands as 0..1 values.
  bands(count) {
    const out = new Float32Array(count);
    if (!this.analyser || !this.playing) return out;
    this.analyser.getByteFrequencyData(this.spectrum);
    for (let i = 0; i < count; i++) {
      // Speech energy sits below about 6 kHz; spread it logarithmically.
      const bin = Math.round(1 + 62 * (i / count) ** 1.6);
      out[i] = this.spectrum[bin] / 255;
    }
    return out;
  }
}
