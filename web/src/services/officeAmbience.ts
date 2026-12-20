/**
 * Web Audio API Acoustic Desk Micro-Foley & Subtle Room Presence Engine.
 *
 * Complements ElevenLabs' continuous server-side `background_sound` ("office1"/"office2")
 * with ultra-subtle, headset-bandpass-filtered (320–3400 Hz) contextual desk sounds:
 * - Soft damped keystrokes when the buyer jots down an offer (`upsert_offer_item` / `send_followup_message`)
 * - Faint mouse click + key tap when checking quotations or KB (`search_knowledge_base` / `check_market_quotations`)
 * - Occasional barely-perceptible desk/paper micro-texture so the line feels 100% physically alive.
 */

export class OfficeFoleyEngine {
  private ctx: AudioContext | null = null;
  private masterGain: GainNode | null = null;
  private headsetHighpass: BiquadFilterNode | null = null;
  private airSource: AudioBufferSourceNode | null = null;
  private ambientTimer: number | null = null;
  private enabled = true;
  private volume = 0.28; // Master scale on already -36 dB micro-events

  start(options?: { enabled?: boolean; volume?: number }): void {
    if (options?.enabled !== undefined) this.enabled = options.enabled;
    if (options?.volume !== undefined) this.volume = options.volume;
    if (!this.enabled) return;

    this.stop();

    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext })
        .webkitAudioContext;
    if (!AudioCtx) return;

    const ctx = new AudioCtx();
    this.ctx = ctx;

    // Bandpass chain matching `bright_phone` headset pickup (300 Hz – 3500 Hz)
    const hp = ctx.createBiquadFilter();
    hp.type = "highpass";
    hp.frequency.value = 300;
    hp.Q.value = 0.7;

    const lp = ctx.createBiquadFilter();
    lp.type = "lowpass";
    lp.frequency.value = 3500;
    lp.Q.value = 0.8;

    const master = ctx.createGain();
    master.gain.value = this.enabled ? this.volume : 0;

    hp.connect(lp);
    lp.connect(master);
    master.connect(ctx.destination);

    this.headsetHighpass = hp;
    this.masterGain = master;

    // Ultra-low comfort room air (-46 dB) to smooth browser audio output transitions
    this.startSubtleRoomAir(ctx, hp);
    this.scheduleNextMicroTexture();
  }

  setEnabled(enabled: boolean): void {
    this.enabled = enabled;
    if (this.masterGain && this.ctx) {
      this.masterGain.gain.setTargetAtTime(
        enabled ? this.volume : 0,
        this.ctx.currentTime,
        0.06,
      );
    }
  }

  setVolume(vol: number): void {
    this.volume = Math.max(0, Math.min(1, vol));
    if (this.masterGain && this.ctx && this.enabled) {
      this.masterGain.gain.setTargetAtTime(
        this.volume,
        this.ctx.currentTime,
        0.06,
      );
    }
  }

  /** Soft damped mechanical/membrane keystrokes when the agent records numbers or contacts */
  playTypingBurst(keysCount = 4): void {
    if (!this.enabled || !this.ctx || !this.headsetHighpass) return;
    const ctx = this.ctx;
    if (ctx.state === "suspended") {
      void ctx.resume();
    }

    let offset = 0.04;
    for (let i = 0; i < keysCount; i++) {
      this.triggerSingleKeyTap(ctx.currentTime + offset, 0.022 + Math.random() * 0.014);
      offset += 0.075 + Math.random() * 0.095;
    }
  }

  /** Faint mouse click when the agent opens KB / quotations / slot table */
  playMouseLookup(): void {
    if (!this.enabled || !this.ctx || !this.headsetHighpass) return;
    const ctx = this.ctx;
    if (ctx.state === "suspended") {
      void ctx.resume();
    }
    const t = ctx.currentTime + 0.03;
    this.triggerSoftClick(t, 2300, 0.018);
    this.triggerSoftClick(t + 0.13, 2150, 0.013);
    this.triggerSingleKeyTap(t + 0.34, 0.016);
  }

  stop(): void {
    if (this.ambientTimer !== null) {
      window.clearTimeout(this.ambientTimer);
      this.ambientTimer = null;
    }
    try {
      this.airSource?.stop();
    } catch {
      // ignore already stopped source
    }
    this.airSource = null;
    if (this.ctx) {
      void this.ctx.close().catch(() => {});
      this.ctx = null;
    }
    this.masterGain = null;
    this.headsetHighpass = null;
  }

  private startSubtleRoomAir(ctx: AudioContext, dest: AudioNode): void {
    const durationSec = 4;
    const length = ctx.sampleRate * durationSec;
    const buffer = ctx.createBuffer(1, length, ctx.sampleRate);
    const data = buffer.getChannelData(0);

    // Warm Voss-McCartney / brown-pink room HVAC air
    let b0 = 0;
    let b1 = 0;
    let b2 = 0;
    for (let i = 0; i < length; i++) {
      const white = Math.random() * 2 - 1;
      b0 = 0.997 * b0 + white * 0.029;
      b1 = 0.985 * b1 + white * 0.032;
      b2 = 0.95 * b2 + white * 0.048;
      data[i] = (b0 + b1 + b2) * 0.012;
    }

    // Crossfade loop edges smoothly
    const fadeSamples = Math.floor(ctx.sampleRate * 0.15);
    for (let i = 0; i < fadeSamples; i++) {
      const alpha = i / fadeSamples;
      data[i] = data[i] * alpha + data[length - fadeSamples + i] * (1 - alpha);
    }

    const src = ctx.createBufferSource();
    src.buffer = buffer;
    src.loop = true;

    const airLp = ctx.createBiquadFilter();
    airLp.type = "lowpass";
    airLp.frequency.value = 950;

    const airGain = ctx.createGain();
    airGain.gain.value = 0.22;

    src.connect(airLp);
    airLp.connect(airGain);
    airGain.connect(dest);
    src.start();
    this.airSource = src;
  }

  private scheduleNextMicroTexture(): void {
    if (!this.ctx) return;
    const delayMs = 8500 + Math.random() * 8500;
    this.ambientTimer = window.setTimeout(() => {
      if (!this.ctx || !this.enabled || !this.headsetHighpass) return;
      const roll = Math.random();
      const now = this.ctx.currentTime;
      if (roll < 0.45) {
        // Distant colleague single/double key tap
        this.triggerSingleKeyTap(now + 0.05, 0.011);
        if (Math.random() < 0.5) {
          this.triggerSingleKeyTap(now + 0.19, 0.009);
        }
      } else if (roll < 0.78) {
        // Soft paper / notebook rustle
        this.triggerPaperRustle(now + 0.05, 0.012);
      } else {
        // Distant soft desk thud
        this.triggerSoftClick(now + 0.05, 420, 0.014);
      }
      this.scheduleNextMicroTexture();
    }, delayMs);
  }

  private triggerSingleKeyTap(when: number, peakGain: number): void {
    if (!this.ctx || !this.headsetHighpass) return;
    const ctx = this.ctx;
    const dur = 0.028;
    const buf = ctx.createBuffer(1, Math.floor(ctx.sampleRate * dur), ctx.sampleRate);
    const ch = buf.getChannelData(0);
    for (let i = 0; i < ch.length; i++) {
      const env = Math.exp(-i / (ctx.sampleRate * 0.0055));
      ch[i] = (Math.random() * 2 - 1) * env;
    }

    const src = ctx.createBufferSource();
    src.buffer = buf;

    const bp = ctx.createBiquadFilter();
    bp.type = "bandpass";
    bp.frequency.value = 950 + Math.random() * 550;
    bp.Q.value = 1.8;

    const g = ctx.createGain();
    g.gain.setValueAtTime(peakGain, when);
    g.gain.exponentialRampToValueAtTime(0.0001, when + dur);

    src.connect(bp);
    bp.connect(g);
    g.connect(this.headsetHighpass);
    src.start(when);
  }

  private triggerSoftClick(when: number, freq: number, peakGain: number): void {
    if (!this.ctx || !this.headsetHighpass) return;
    const ctx = this.ctx;
    const osc = ctx.createOscillator();
    osc.type = "triangle";
    osc.frequency.setValueAtTime(freq, when);
    osc.frequency.exponentialRampToValueAtTime(Math.max(180, freq * 0.45), when + 0.018);

    const g = ctx.createGain();
    g.gain.setValueAtTime(peakGain, when);
    g.gain.exponentialRampToValueAtTime(0.0001, when + 0.022);

    osc.connect(g);
    g.connect(this.headsetHighpass);
    osc.start(when);
    osc.stop(when + 0.024);
  }

  private triggerPaperRustle(when: number, peakGain: number): void {
    if (!this.ctx || !this.headsetHighpass) return;
    const ctx = this.ctx;
    const dur = 0.14;
    const buf = ctx.createBuffer(1, Math.floor(ctx.sampleRate * dur), ctx.sampleRate);
    const ch = buf.getChannelData(0);
    for (let i = 0; i < ch.length; i++) {
      const tNorm = i / ch.length;
      const env = Math.sin(Math.PI * tNorm) * Math.exp(-tNorm * 2.1);
      ch[i] = (Math.random() * 2 - 1) * env;
    }

    const src = ctx.createBufferSource();
    src.buffer = buf;

    const bp = ctx.createBiquadFilter();
    bp.type = "bandpass";
    bp.frequency.value = 1850;
    bp.Q.value = 1.1;

    const g = ctx.createGain();
    g.gain.setValueAtTime(peakGain, when);

    src.connect(bp);
    bp.connect(g);
    g.connect(this.headsetHighpass);
    src.start(when);
  }
}
