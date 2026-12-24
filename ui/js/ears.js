// The microphone while DEUS speaks. The browser removes his own voice from it,
// and Python decides whether the user meant to stop him (src/audio/interrupt.py).

const BATCH = 512;

export class Ears {
  constructor(send) {
    this.send = send;
    this.wanted = false;
    this.device = null;
  }

  // Finds the page's identifier for a microphone that Windows named. Long names arrive cut.
  async find(name) {
    if (!name) return undefined;
    const devices = await navigator.mediaDevices.enumerateDevices();
    return devices.find((d) => d.kind === "audioinput" && d.deviceId !== "communications" && d.label.startsWith(name))?.deviceId;
  }

  async capture(name) {
    const audio = { echoCancellation: true, noiseSuppression: true, autoGainControl: false, channelCount: 1 };
    const deviceId = this.device ?? await this.find(name);
    const stream = await navigator.mediaDevices.getUserMedia({ audio: deviceId ? { ...audio, deviceId: { exact: deviceId } } : audio });
    if (!name || deviceId) return stream;
    // Names are visible only after the first permission.
    this.device = await this.find(name);
    if (!this.device) return stream;
    stream.getTracks().forEach((track) => track.stop());
    return navigator.mediaDevices.getUserMedia({ audio: { ...audio, deviceId: { exact: this.device } } });
  }

  async open(turn, name) {
    this.close();
    const id = this.wanted = Symbol("open");
    try {
      const stream = await this.capture(name);
      const context = new AudioContext({ sampleRate: 16000 });
      await context.audioWorklet.addModule("js/ears-worklet.js");
      const release = () => { stream.getTracks().forEach((track) => track.stop()); context.close(); };
      if (this.wanted !== id) return release();
      this.release = release;
      const node = new AudioWorkletNode(context, "ears", { numberOfOutputs: 0, processorOptions: { size: BATCH } });
      node.port.onmessage = ({ data }) => {
        if (this.wanted === id) this.send(turn, btoa(String.fromCharCode(...new Uint8Array(data))));
      };
      context.createMediaStreamSource(stream).connect(node);
    } catch (error) {
      console.warn("Cannot listen while speaking", error.name);
      this.device = null;
    }
  }

  close() {
    this.wanted = null;
    this.release?.();
    this.release = null;
  }
}
