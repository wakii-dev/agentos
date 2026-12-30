export type FocusSoundId = "off" | "rain" | "brown" | "breeze";

class FocusAudioEngine {
  private ctx: AudioContext | null = null;
  private masterGain: GainNode | null = null;
  private sourceNode: AudioBufferSourceNode | null = null;
  private lfoNode: OscillatorNode | null = null;
  private currentSound: FocusSoundId = "off";
  private currentVolume = 0.28;

  private ensureContext(): AudioContext | null {
    if (typeof window === "undefined") return null;
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return null;
    if (!this.ctx) {
      this.ctx = new AudioCtx();
    }
    if (this.ctx.state === "suspended") {
      void this.ctx.resume().catch(() => {
        /* ignore autoplay restriction */
      });
    }
    return this.ctx;
  }

  private createNoiseBuffer(ctx: AudioContext, type: Exclude<FocusSoundId, "off">): AudioBuffer {
    const sampleRate = ctx.sampleRate;
    const length = sampleRate * 4;
    const buffer = ctx.createBuffer(1, length, sampleRate);
    const data = buffer.getChannelData(0);

    if (type === "brown") {
      let lastOut = 0;
      for (let i = 0; i < length; i++) {
        const white = Math.random() * 2 - 1;
        data[i] = (lastOut + 0.02 * white) / 1.02;
        lastOut = data[i];
        data[i] *= 3.1;
      }
    } else if (type === "rain") {
      // Pink-ish soft rain texture
      let b0 = 0;
      let b1 = 0;
      let b2 = 0;
      for (let i = 0; i < length; i++) {
        const white = Math.random() * 2 - 1;
        b0 = 0.997 * b0 + white * 0.029;
        b1 = 0.985 * b1 + white * 0.032;
        b2 = 0.95 * b2 + white * 0.048;
        data[i] = (b0 + b1 + b2 + white * 0.06) * 0.52;
      }
    } else {
      // Airy breeze noise
      let last = 0;
      for (let i = 0; i < length; i++) {
        const white = Math.random() * 2 - 1;
        last = last * 0.94 + white * 0.06;
        data[i] = last * 1.4;
      }
    }
    return buffer;
  }

  start(sound: FocusSoundId, volume: number) {
    this.currentVolume = Math.max(0, Math.min(1, volume));
    if (sound === "off") {
      this.stop();
      return;
    }
    if (this.currentSound === sound && this.masterGain && this.ctx) {
      const now = this.ctx.currentTime;
      this.masterGain.gain.cancelScheduledValues(now);
      this.masterGain.gain.setTargetAtTime(this.currentVolume * 0.35, now, 0.08);
      return;
    }
    this.stopImmediate();
    const ctx = this.ensureContext();
    if (!ctx) return;

    try {
      const source = ctx.createBufferSource();
      source.buffer = this.createNoiseBuffer(ctx, sound);
      source.loop = true;

      const filter = ctx.createBiquadFilter();
      if (sound === "brown") {
        filter.type = "lowpass";
        filter.frequency.value = 380;
        filter.Q.value = 0.6;
      } else if (sound === "rain") {
        filter.type = "bandpass";
        filter.frequency.value = 1150;
        filter.Q.value = 0.45;
      } else {
        filter.type = "bandpass";
        filter.frequency.value = 520;
        filter.Q.value = 1.1;

        const lfo = ctx.createOscillator();
        const lfoGain = ctx.createGain();
        lfo.frequency.value = 0.12;
        lfoGain.gain.value = 210;
        lfo.connect(lfoGain);
        lfoGain.connect(filter.frequency);
        lfo.start();
        this.lfoNode = lfo;
      }

      const gain = ctx.createGain();
      const now = ctx.currentTime;
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.exponentialRampToValueAtTime(Math.max(0.0002, this.currentVolume * 0.35), now + 0.45);

      source.connect(filter);
      filter.connect(gain);
      gain.connect(ctx.destination);
      source.start();

      this.sourceNode = source;
      this.masterGain = gain;
      this.currentSound = sound;
    } catch {
      /* ignore Web Audio failures */
    }
  }

  setVolume(volume: number) {
    this.currentVolume = Math.max(0, Math.min(1, volume));
    if (this.masterGain && this.ctx && this.currentSound !== "off") {
      this.masterGain.gain.setTargetAtTime(this.currentVolume * 0.35, this.ctx.currentTime, 0.08);
    }
  }

  stop() {
    if (!this.ctx || !this.masterGain) {
      this.stopImmediate();
      return;
    }
    try {
      const now = this.ctx.currentTime;
      const g = this.masterGain;
      const src = this.sourceNode;
      const lfo = this.lfoNode;
      g.gain.cancelScheduledValues(now);
      g.gain.setTargetAtTime(0.0001, now, 0.06);
      window.setTimeout(() => {
        try {
          src?.stop();
          lfo?.stop();
        } catch {
          /* already stopped */
        }
      }, 280);
    } catch {
      this.stopImmediate();
    } finally {
      this.sourceNode = null;
      this.lfoNode = null;
      this.masterGain = null;
      this.currentSound = "off";
    }
  }

  private stopImmediate() {
    try {
      this.sourceNode?.stop();
      this.lfoNode?.stop();
    } catch {
      /* ignore */
    }
    this.sourceNode = null;
    this.lfoNode = null;
    this.masterGain = null;
    this.currentSound = "off";
  }

  playChime(volume = 0.25) {
    const ctx = this.ensureContext();
    if (!ctx) return;
    try {
      const now = ctx.currentTime;
      const freqs = [523.25, 659.25]; // gentle C5 -> E5 interval
      const amp = Math.max(0.02, Math.min(0.28, volume * 0.28));
      freqs.forEach((freq, idx) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(freq, now + idx * 0.14);
        gain.gain.setValueAtTime(0.0001, now + idx * 0.14);
        gain.gain.linearRampToValueAtTime(amp, now + idx * 0.14 + 0.04);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.14 + 0.9);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now + idx * 0.14);
        osc.stop(now + idx * 0.14 + 0.95);
      });
    } catch {
      /* ignore */
    }
  }
}

export const focusAudio = new FocusAudioEngine();
