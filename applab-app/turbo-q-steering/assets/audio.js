// Zero-dependency Web Audio API retro arcade synthesizer for TURBO Q
// Mirrors the sound cues that will also trigger on the Modulino Buzzer.

export class ArcadeAudio {
  constructor() {
    this.ctx = null;
    this.muted = false;
    this.engineOsc = null;
    this.engineGain = null;
    this.engineRunning = false;
  }

  init() {
    if (this.ctx) {
      if (this.ctx.state === "suspended") this.ctx.resume();
      return;
    }
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    this.ctx = new AudioCtx();
  }

  toggleMute() {
    this.muted = !this.muted;
    if (this.engineGain && this.ctx) {
      this.engineGain.gain.setTargetAtTime(this.muted ? 0 : 0.045, this.ctx.currentTime, 0.05);
    }
    return this.muted;
  }

  startEngine() {
    this.init();
    if (!this.ctx || this.engineRunning) return;
    this.engineOsc = this.ctx.createOscillator();
    this.engineGain = this.ctx.createGain();
    const filter = this.ctx.createBiquadFilter();

    this.engineOsc.type = "sawtooth";
    this.engineOsc.frequency.value = 65;
    filter.type = "lowpass";
    filter.frequency.value = 320;
    this.engineGain.gain.value = this.muted ? 0 : 0.04;

    this.engineOsc.connect(filter);
    filter.connect(this.engineGain);
    this.engineGain.connect(this.ctx.destination);
    this.engineOsc.start();
    this.engineRunning = true;
  }

  updateEngine(rpmPct, nosActive) {
    if (!this.ctx || !this.engineRunning || !this.engineOsc) return;
    const targetFreq = 58 + rpmPct * 165 + (nosActive ? 55 : 0);
    this.engineOsc.frequency.setTargetAtTime(targetFreq, this.ctx.currentTime, 0.04);
    const vol = this.muted ? 0 : (nosActive ? 0.065 : 0.04);
    this.engineGain.gain.setTargetAtTime(vol, this.ctx.currentTime, 0.05);
  }

  stopEngine() {
    if (this.engineOsc) {
      try { this.engineOsc.stop(); } catch (_) {}
      this.engineOsc.disconnect();
      this.engineOsc = null;
    }
    this.engineRunning = false;
  }

  _tone(freq, duration, type = "square", volume = 0.12, slideTo = null) {
    if (this.muted) return;
    this.init();
    if (!this.ctx) return;

    const now = this.ctx.currentTime;
    const osc = this.ctx.createOscillator();
    const gain = this.ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, now);
    if (slideTo !== null) {
      osc.frequency.exponentialRampToValueAtTime(Math.max(20, slideTo), now + duration);
    }
    gain.gain.setValueAtTime(volume, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + duration);

    osc.connect(gain);
    gain.connect(this.ctx.destination);
    osc.start(now);
    osc.stop(now + duration);
  }

  playCountdown(isGo) {
    if (isGo) {
      this._tone(880, 0.35, "square", 0.16, 1320);
    } else {
      this._tone(440, 0.16, "square", 0.13);
    }
  }

  playNos() {
    this._tone(240, 0.28, "sawtooth", 0.14, 920);
  }

  playHorn() {
    // Iconic meme MLG stutter AIRHORN: "BAP-BAP-BAP-BAAAAAAAA!"
    const blast = (delayMs, dur) => {
      setTimeout(() => {
        if (this.muted) return;
        this.init();
        if (!this.ctx) return;
        const now = this.ctx.currentTime;
        const freqs = [466.16, 470.5, 587.33]; // Slightly detuned brassy airhorn chord!
        freqs.forEach((f) => {
          const osc = this.ctx.createOscillator();
          const gain = this.ctx.createGain();
          osc.type = "sawtooth";
          osc.frequency.setValueAtTime(f, now);
          osc.frequency.exponentialRampToValueAtTime(f * 0.96, now + dur);
          gain.gain.setValueAtTime(0.065, now);
          gain.gain.exponentialRampToValueAtTime(0.001, now + dur);
          osc.connect(gain);
          gain.connect(this.ctx.destination);
          osc.start(now);
          osc.stop(now + dur);
        });
      }, delayMs);
    };
    blast(0, 0.085);
    blast(95, 0.085);
    blast(190, 0.085);
    blast(290, 0.44);
  }

  playShieldOn() {
    this._tone(360, 0.24, "sine", 0.15, 1120);
    setTimeout(() => this._tone(720, 0.18, "triangle", 0.11, 1440), 90);
  }

  playShieldSmash() {
    this._tone(320, 0.12, "square", 0.15, 980);
    setTimeout(() => this._tone(980, 0.16, "triangle", 0.14, 1480), 80);
  }

  playNearMiss() {
    this._tone(660, 0.08, "triangle", 0.12, 1180);
  }

  playBoostPad() {
    this._tone(523, 0.14, "sine", 0.13, 1046);
  }

  playCrash() {
    this._tone(140, 0.28, "sawtooth", 0.18, 38);
  }

  playKnobTick(up = true) {
    this._tone(up ? 720 : 540, 0.035, "triangle", 0.06);
  }

  playFinish() {
    const notes = [523, 659, 784, 1046];
    notes.forEach((n, idx) => {
      setTimeout(() => this._tone(n, 0.18, "square", 0.12), idx * 110);
    });
  }
}
