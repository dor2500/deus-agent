// Collects the microphone and the played sound into blocks of 16-bit audio at 16 kHz,
// the microphone first. The page's audio runs at 48 kHz.

const SIZE = 512;
const STEP = sampleRate / 16000;

registerProcessor("ears", class extends AudioWorkletProcessor {
  constructor() {
    super();
    this.block = new Int16Array(2 * SIZE);
    this.filled = 0;
    this.skip = 0;
    this.port.onmessage = () => { this.stopped = true; };
  }

  process(inputs) {
    const length = inputs[0][0]?.length ?? inputs[1][0]?.length ?? 128;
    for (; this.skip < length; this.skip += STEP) {
      inputs.forEach(([samples], input) => {
        const sample = samples?.[this.skip] ?? 0;
        this.block[input * SIZE + this.filled] = Math.max(-1, Math.min(1, sample)) * 32767;
      });
      if (++this.filled === SIZE) {
        this.port.postMessage(this.block.slice().buffer);
        this.filled = 0;
      }
    }
    this.skip -= length;
    return !this.stopped;
  }
});
