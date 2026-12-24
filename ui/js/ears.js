// The microphone while DEUS speaks, sent together with the sound he makes.
// Python removes his voice and decides whether the user meant to stop him
// (src/audio/echo.py and interrupt.py). The browser's own echo removal is off,
// because it also removes the user when both talk.

const RAW = { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1 };

export class Ears {
  constructor(send) {
    this.send = send;
    this.wanted = null;
  }

  // Finds the page's identifier for a microphone that Windows named. Long names arrive cut.
  async find(name) {
    const devices = await navigator.mediaDevices.enumerateDevices();
    return devices.find((d) => d.kind === "audioinput" && d.deviceId !== "communications" && d.label.startsWith(name))?.deviceId;
  }

  async capture(name) {
    const open = (deviceId) => navigator.mediaDevices.getUserMedia({ audio: deviceId ? { ...RAW, deviceId: { exact: deviceId } } : RAW });
    let deviceId = name && await this.find(name);
    const stream = await open(deviceId);
    if (!name || deviceId) return stream;
    // Names are visible only after the first permission.
    deviceId = await this.find(name);
    if (!deviceId) return stream;
    stream.getTracks().forEach((track) => track.stop());
    return open(deviceId);
  }

  // speaker is the last node before the loudspeakers.
  async open(turn, name, speaker) {
    this.close();
    const id = this.wanted = Symbol("open");
    this.blocks = [];
    this.turn = turn;
    let stream;
    try {
      const context = speaker.context;
      this.loaded ??= context.audioWorklet.addModule("js/ears-worklet.js");
      await this.loaded;
      stream = await this.capture(name);
      if (this.wanted !== id) return stream.getTracks().forEach((track) => track.stop());
      const node = new AudioWorkletNode(context, "ears", { numberOfInputs: 2, numberOfOutputs: 0 });
      const microphone = context.createMediaStreamSource(stream);
      // Both sounds pass the same filters, so only the room differs between them.
      const filters = [microphone, speaker].map((source, input) => {
        const filter = new BiquadFilterNode(context, { type: "lowpass", frequency: 6500 });
        source.connect(filter).connect(node, 0, input);
        return filter;
      });
      node.port.onmessage = ({ data }) => {
        if (this.wanted !== id) return;
        this.blocks.push(btoa(String.fromCharCode(...new Uint8Array(data))));
        this.deliver(turn, id);
      };
      this.release = () => {
        stream.getTracks().forEach((track) => track.stop());
        microphone.disconnect();
        speaker.disconnect(filters[1]);
        filters.forEach((filter) => filter.disconnect());
        node.port.postMessage("stop");
      };
    } catch (error) {
      stream?.getTracks().forEach((track) => track.stop());
      console.warn("Cannot listen while speaking", error.name);
    }
  }

  // One call at a time keeps the order. Whatever arrives meanwhile goes together in the next one.
  async deliver(turn, id) {
    if (this.sending) return;
    this.sending = true;
    while (this.wanted === id && this.blocks.length) await this.send(turn, this.blocks.splice(0));
    this.sending = false;
    if (this.wanted && this.wanted !== id && this.blocks.length) this.deliver(this.turn, this.wanted);
  }

  close() {
    this.wanted = null;
    this.release?.();
    this.release = null;
  }
}
