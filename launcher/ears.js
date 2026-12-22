// Runs beside the page: makes 16 kHz mono 16-bit samples from the microphone, with how loud each piece is.
registerProcessor('ears', class extends AudioWorkletProcessor {
  constructor() { super(); this.step = sampleRate / 16000; this.at = 0; this.sum = 0; this.n = 0; this.out = new Int16Array(1600); this.i = 0; this.power = 0; }
  process(inputs) {
    const sound = inputs[0][0]; if (!sound) return true;
    for (const v of sound) {
      this.sum += v; this.n++; this.at++;
      if (this.at < this.step) continue;
      this.at -= this.step; const s = Math.max(-1, Math.min(1, this.sum / this.n)); this.sum = this.n = 0;
      this.out[this.i++] = s * 32767; this.power += s * s;
      if (this.i === 1600) { this.port.postMessage({ sound: this.out.buffer, level: Math.sqrt(this.power / 1600) }, [this.out.buffer]); this.out = new Int16Array(1600); this.i = 0; this.power = 0; }
    }
    return true;
  }
});
