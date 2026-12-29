import { ArcadeAudio } from "./audio.js?v=7";

// ============================================================================
// TURBO Q — OutRun-Style Neon Arcade Racer (Dual UNO Q + Modulino Ready)
// ============================================================================

const DEFAULT_CONFIG = {
  gameTitle: "TURBO Q",
  subtitle: "DUAL ARDUINO UNO Q • MODULINO ARCADE",
  defaultDurationSec: 30,
  durationOptions: [30],
  websocketUrl: "ws://localhost:8765",
  ctaHeadline: "BUILD WITH ARDUINO UNO Q + EDGE IMPULSE",
  ctaUrl: "arduino.cc/uno-q",
  billboards: [
    { text: "ARDUINO UNO Q", sub: "DUAL-BRAIN POWER", color: "#00f0ff" },
    { text: "EDGE IMPULSE", sub: "VISION ON THE EDGE", color: "#ff2a85" },
    { text: "MODULINO", sub: "PLUG & RACE QWIIC", color: "#ffe600" },
    { text: "BEAT THE BOOTH", sub: "TOP SCORE WINS SWAG", color: "#39ff14" },
    { text: "DUAL UNO Q", sub: "AI CO-PILOT VISION", color: "#b84dff" }
  ]
};

// Track & projection constants (tuned for readable, enjoyable arcade turning!)
const SEGMENT_LENGTH = 200;
const RUMBLE_LENGTH = 4;
const ROAD_WIDTH = 2150;
const CAMERA_HEIGHT = 1020;
const DRAW_DISTANCE = 175;
const LANES = 3;
const BASE_MAX_SPEED = 6600; // Smooth, readable OutRun stripe & cornering pace

// Turbo Power Mode & Neon Shield timings
const TURBO_DURATION_S = 3.0;
const TURBO_COOLDOWN_S = 5.0;
const SHIELD_DURATION_S = 2.5;
const SHIELD_COOLDOWN_S = 6.0;

// Hardware Buzzer SFX IDs (mirrored on QRB2210 python/main.py)
const SFX = {
  COUNT_TICK: 1,
  COUNT_GO: 2,
  TURBO_ON: 3,
  TURBO_READY: 4,
  TURBO_WAIT: 5,
  SIREN: 6,
  NEAR_MISS: 7,
  BOOST_PAD: 8,
  SHARP_TURN: 9,
  CRASH: 10,
  KNOB_TICK: 11,
  FINAL_SEC: 12,
  FINISH: 13,
  SHIELD_ON: 14,
  SHIELD_SMASH: 15
};

const LB_KEY = "turbo_q_leaderboard_v1";
const ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";

class TurboQGame {
  constructor() {
    this.config = { ...DEFAULT_CONFIG };
    this.audio = new ArcadeAudio();

    this.canvas = document.getElementById("gameCanvas");
    this.ctx = this.canvas.getContext("2d");
    this.minimapCanvas = document.getElementById("minimapCanvas");
    this.mmCtx = this.minimapCanvas.getContext("2d");

    this.el = {
      app: document.getElementById("app"),
      hud: document.getElementById("hud"),
      titleScreen: document.getElementById("titleScreen"),
      finishScreen: document.getElementById("finishScreen"),
      countdownOverlay: document.getElementById("countdownOverlay"),
      countdownText: document.getElementById("countdownText"),
      titleText: document.getElementById("titleText"),
      subtitleText: document.getElementById("subtitleText"),
      timerValue: document.getElementById("timerValue"),
      scoreValue: document.getElementById("scoreValue"),
      multValue: document.getElementById("multValue"),
      eventCallout: document.getElementById("eventCallout"),
      turnBadge: document.getElementById("turnBadge"),
      powerModeBadge: document.getElementById("powerModeBadge"),
      rpmPixels: Array.from(document.querySelectorAll("#rpmPixels .pixel-led")),
      speedValue: document.getElementById("speedValue"),
      powerBarFill: document.getElementById("powerBarFill"),
      turboBarLabel: document.getElementById("turboBarLabel"),
      nosBarFill: document.getElementById("nosBarFill"),
      shieldBarLabel: document.getElementById("shieldBarLabel"),
      shieldBarFill: document.getElementById("shieldBarFill"),
      steerDot: document.getElementById("steerDot"),
      mirrorKnob: document.getElementById("mirrorKnob"),
      btnA: document.getElementById("btnIndicatorA"),
      btnB: document.getElementById("btnIndicatorB"),
      btnC: document.getElementById("btnIndicatorC"),
      wsStatus: document.getElementById("wsStatus"),
      startBtn: document.getElementById("startBtn"),
      restartBtn: document.getElementById("restartBtn"),
      saveScoreBtn: document.getElementById("saveScoreBtn"),
      lastRunBanner: document.getElementById("lastRunBanner"),
      lastRunText: document.getElementById("lastRunText"),
      durBtns: Array.from(document.querySelectorAll(".dur-btn")),
      titleLeaderboard: document.getElementById("titleLeaderboard"),
      finishLeaderboard: document.getElementById("finishLeaderboard"),
      finalScore: document.getElementById("finalScore"),
      finalDistance: document.getElementById("finalDistance"),
      finalTopSpeed: document.getElementById("finalTopSpeed"),
      finalNearMiss: document.getElementById("finalNearMiss"),
      initialsBox: document.getElementById("initialsBox"),
      slots: [
        document.getElementById("slot0"),
        document.getElementById("slot1"),
        document.getElementById("slot2")
      ],
      ctaHeadline: document.getElementById("ctaHeadline"),
      ctaUrl: document.getElementById("ctaUrl")
    };

    // Game state: 'TITLE' | 'COUNTDOWN' | 'RACING' | 'FINISH'
    this.state = "TITLE";
    this.raceDuration = 30;
    this.timeLeft = 30;
    this.lastFinalSecBeep = 6;
    this.countdownTimer = 0;
    this.lastCountdownNum = 4;

    // Track & Entities
    this.segments = [];
    this.trackLength = 0;
    this.cars = [];
    this.skyOffset = 0; // OutRun horizon parallax offset when turning!
    this.stars = Array.from({ length: 70 }, () => ({
      x: Math.random(),
      y: Math.random() * 0.45,
      r: 0.8 + Math.random() * 1.6
    }));

    // Player physics
    this.position = 0;
    this.playerX = 0;
    this.speed = 0;
    this.powerDial = 100; // 50%..120%

    // 3s Purple Turbo Power Mode + 5s Cooldown
    this.turboMode = "READY"; // 'READY' | 'ACTIVE' | 'COOLDOWN'
    this.turboTimer = 0;
    this.nosActive = false;

    // 2.5s Neon Shield Mode + 6s Cooldown (Button A — replaces Drift!)
    this.shieldMode = "READY"; // 'READY' | 'ACTIVE' | 'COOLDOWN'
    this.shieldTimer = 0;
    this.shieldActive = false;

    this.curveCarveAccum = 0;
    this.hornTimer = 0;
    this.crashTimer = 0;
    this.shake = 0;
    this.score = 0;
    this.distanceMeters = 0;
    this.topSpeedKmh = 0;
    this.nearMissCount = 0;
    this.rpmPct = 0;
    this.currentTurn = "STRAIGHT";
    this.prevSharpAlert = false;
    this.calloutTimer = 0;

    // Input state (Keyboard + UNO Q WebSocket)
    this.keys = new Set();
    this.hwInput = {
      connected: false,
      steer: 0,
      btnA: false,
      btnB: false,
      btnC: false
    };
    this.steerVisual = 0;

    this.initials = [0, 0, 0];
    this.activeSlot = 0;
    this.scoreSaved = false;

    this.ws = null;
    this.sio = null;
    this.lastTelemetrySent = 0;

    this.lastTime = performance.now();
    this.init();
  }

  async init() {
    await this.loadConfig();
    this.applyBranding();
    this.buildTrack();
    this.spawnTraffic();
    this.bindEvents();
    this.resize();
    this.renderLeaderboards();
    this.connectWebSocket();
    requestAnimationFrame((t) => this.loop(t));
  }

  async loadConfig() {
    try {
      const res = await fetch("config.json", { cache: "no-store" });
      if (res.ok) {
        const data = await res.json();
        this.config = { ...DEFAULT_CONFIG, ...data };
      }
    } catch (_) {}
    this.raceDuration = 30; // Fixed 30s arcade race
  }

  applyBranding() {
    this.el.titleText.textContent = this.config.gameTitle;
    this.el.subtitleText.textContent = this.config.subtitle;
    this.el.ctaHeadline.textContent = this.config.ctaHeadline;
    this.el.ctaUrl.textContent = this.config.ctaUrl;
    this.el.durBtns.forEach((btn) => {
      const sec = Number(btn.dataset.sec);
      btn.classList.toggle("active", sec === this.raceDuration);
    });
  }

  // ==================== TRACK GENERATION (LONGER, FUN SWEEPING TURNS) ====================
  buildTrack() {
    this.segments = [];
    const addSegment = (curve, y) => {
      const n = this.segments.length;
      const prevY = n > 0 ? this.segments[n - 1].p2.world.y : 0;
      const dark = Math.floor(n / RUMBLE_LENGTH) % 2 === 1;
      this.segments.push({
        index: n,
        p1: { world: { y: prevY, z: n * SEGMENT_LENGTH }, camera: {}, screen: {} },
        p2: { world: { y, z: (n + 1) * SEGMENT_LENGTH }, camera: {}, screen: {} },
        curve,
        dark,
        billboard: null,
        chevron: 0, // -1 = left curve sign (>>> on right), +1 = right curve sign (<<< on left)
        boostPad: null,
        gantry: false,
        cars: []
      });
    };

    const easeIn = (a, b, p) => a + (b - a) * Math.pow(p, 2);
    const easeInOut = (a, b, p) => a + (b - a) * (-Math.cos(p * Math.PI) / 2 + 0.5);

    const addRoad = (enter, hold, leave, curve, hillHeight = 0) => {
      const startY = this.segments.length > 0 ? this.segments[this.segments.length - 1].p2.world.y : 0;
      const endY = startY + hillHeight * SEGMENT_LENGTH;
      const total = enter + hold + leave;
      for (let n = 0; n < enter; n++) {
        addSegment(easeIn(0, curve, n / enter), easeInOut(startY, endY, n / total));
      }
      for (let n = 0; n < hold; n++) {
        addSegment(curve, easeInOut(startY, endY, (enter + n) / total));
      }
      for (let n = 0; n < leave; n++) {
        addSegment(easeInOut(curve, 0, n / leave), easeInOut(startY, endY, (enter + hold + n) / total));
      }
    };

    // Flowing, rhythmic arcade circuit: long readable straights + satisfying sweeping bends!
    addRoad(20, 55, 20, 0, 0);          // Launch straight
    addRoad(28, 70, 28, 2.4, 14);       // Flowing right sweeper uphill
    addRoad(18, 35, 18, 0, 0);          // Breather straight
    addRoad(28, 75, 28, -3.1, -12);     // Sweeping left bend downhill
    addRoad(20, 45, 20, 0, 8);          // Turbo straight
    addRoad(25, 65, 25, 3.6, -6);       // Big right apex corner
    addRoad(24, 55, 24, -2.5, 16);      // Smooth S-curve left
    addRoad(24, 55, 24, 2.6, -16);      // Smooth S-curve right
    addRoad(20, 50, 20, 0, 0);          // Fast straight
    addRoad(28, 70, 28, -3.7, 10);      // Big left apex corner
    addRoad(22, 45, 22, 1.9, -10);      // Gentle right back to start

    const lastY = this.segments[this.segments.length - 1].p2.world.y;
    if (Math.abs(lastY) > 1) {
      addRoad(15, 20, 15, 0, -lastY / SEGMENT_LENGTH);
    }

    this.trackLength = this.segments.length * SEGMENT_LENGTH;

    // Place glowing turn chevron signs along the outer edge of curves!
    for (let i = 6; i < this.segments.length; i += 9) {
      const c = this.segments[i].curve;
      if (Math.abs(c) >= 1.35) {
        this.segments[i].chevron = c > 0 ? 1 : -1;
      }
    }

    // Place marketing billboards on straightaways / light curves
    const bbs = this.config.billboards || DEFAULT_CONFIG.billboards;
    let bbIdx = 0;
    for (let i = 20; i < this.segments.length; i += 34) {
      if (this.segments[i].chevron !== 0) continue;
      const bb = bbs[bbIdx % bbs.length];
      const side = (bbIdx % 2 === 0) ? -1 : 1;
      this.segments[i].billboard = { ...bb, side };
      bbIdx++;
    }

    for (let i = 0; i < this.segments.length; i += 170) {
      this.segments[i].gantry = true;
    }

    for (let i = 60; i < this.segments.length; i += 110) {
      const lanes = [-0.58, 0, 0.58];
      this.segments[i].boostPad = {
        x: lanes[Math.floor(i / 110) % lanes.length]
      };
    }
  }

  spawnTraffic() {
    this.cars = [];
    const palette = ["#ff2a85", "#ffe600", "#00f0ff", "#ff6b00", "#39ff14"];
    const lanes = [-0.62, 0, 0.62];
    const totalCars = 16; // Balanced spacing so corners stay fun to carve!
    for (let i = 0; i < totalCars; i++) {
      const z = ((i + 1) * (this.trackLength / totalCars) + 2800) % this.trackLength;
      const laneIdx = i % lanes.length;
      this.cars.push({
        z,
        x: lanes[laneIdx],
        targetX: lanes[laneIdx],
        speed: 2300 + Math.random() * 1400,
        color: palette[i % palette.length],
        nearMissed: false,
        honkedTimer: 0,
        smashedTimer: 0
      });
    }
  }

  // ==================== EVENTS & CONTROLS ====================
  bindEvents() {
    window.addEventListener("resize", () => this.resize());

    window.addEventListener("keydown", (e) => {
      const code = e.code;
      if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Space"].includes(code)) {
        e.preventDefault();
      }
      if (!e.repeat) {
        this.handleKeyPress(code);
      }
      this.keys.add(code);
    });

    window.addEventListener("keyup", (e) => {
      this.keys.delete(e.code);
    });

    window.addEventListener("wheel", (e) => {
      if (this.state === "RACING") {
        this.adjustPowerDial(e.deltaY < 0 ? 5 : -5);
      } else if (this.state === "FINISH" && !this.scoreSaved) {
        this.cycleInitialChar(e.deltaY < 0 ? 1 : -1);
      }
    }, { passive: true });

    this.el.startBtn.addEventListener("click", () => this.startCountdown());
    this.el.restartBtn.addEventListener("click", () => this.startCountdown());
    this.el.saveScoreBtn.addEventListener("click", () => this.confirmInitialSlot(true));

    this.el.durBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        this.raceDuration = Number(btn.dataset.sec);
        this.el.durBtns.forEach((b) => b.classList.toggle("active", b === btn));
        this.audio.playKnobTick(true);
        this.emitSfx(SFX.KNOB_TICK);
      });
    });
  }

  handleKeyPress(code) {
    if (code === "KeyV") {
      this.el.app.classList.toggle("cv-mode");
      this.showCallout(this.el.app.classList.contains("cv-mode") ? "CV CAMERA MODE ON" : "CV CAMERA MODE OFF");
      return;
    }
    if (code === "KeyM") {
      const muted = this.audio.toggleMute();
      this.showCallout(muted ? "LAPTOP AUDIO MUTED" : "LAPTOP AUDIO ON");
      return;
    }

    if (this.state === "TITLE") {
      if (code === "Enter" || code === "Space") {
        this.startCountdown();
      }
      return;
    }

    if (this.state === "RACING") {
      if (code === "KeyE" || code === "ArrowUp") this.adjustPowerDial(10);
      if (code === "KeyQ" || code === "ArrowDown") this.adjustPowerDial(-10);
      if (code === "KeyS" || code === "ShiftLeft" || code === "ShiftRight") this.tryActivateShield();
      if (code === "Space" || code === "KeyN") this.tryActivateTurbo();
      if (code === "KeyH") this.triggerSiren();
      if (code === "KeyR") this.startCountdown();
      return;
    }

    if (this.state === "FINISH") {
      if (!this.scoreSaved) {
        if (code === "ArrowRight" || code === "KeyE" || code === "ArrowUp") {
          this.cycleInitialChar(1);
        } else if (code === "ArrowLeft" || code === "KeyQ" || code === "ArrowDown") {
          this.cycleInitialChar(-1);
        } else if (code === "Enter" || code === "Space") {
          this.confirmInitialSlot(false);
        }
      } else if (code === "Enter" || code === "Space") {
        this.startCountdown();
      }
    }
  }

  tryActivateShield() {
    if (this.state !== "RACING") return;
    if (this.shieldMode === "READY") {
      this.shieldMode = "ACTIVE";
      this.shieldTimer = SHIELD_DURATION_S;
      this.shieldActive = true;
      this.audio.playShieldOn?.();
      this.emitSfx(SFX.SHIELD_ON);
      this.showCallout("NEON SHIELD ON • SMASH TRAFFIC!");
    } else if (this.shieldMode === "COOLDOWN") {
      this.emitSfx(SFX.TURBO_WAIT);
      this.showCallout(`SHIELD COOLDOWN ${this.shieldTimer.toFixed(1)}s`);
    }
  }

  tryActivateTurbo() {
    if (this.state !== "RACING") return;
    if (this.turboMode === "READY") {
      this.turboMode = "ACTIVE";
      this.turboTimer = TURBO_DURATION_S;
      this.nosActive = true;
      this.audio.playNos();
      this.emitSfx(SFX.TURBO_ON);
      this.showCallout("PURPLE TURBO POWER • 3s!");
    } else if (this.turboMode === "COOLDOWN") {
      this.emitSfx(SFX.TURBO_WAIT);
      this.showCallout(`TURBO COOLDOWN ${this.turboTimer.toFixed(1)}s`);
    }
  }

  cycleDuration(dir) {
    const opts = this.config.durationOptions || [30, 45, 60];
    const idx = Math.max(0, opts.indexOf(this.raceDuration));
    const next = opts[(idx + dir + opts.length) % opts.length];
    this.raceDuration = next;
    this.el.durBtns.forEach((b) => b.classList.toggle("active", Number(b.dataset.sec) === next));
    this.audio.playKnobTick(dir > 0);
    this.emitSfx(SFX.KNOB_TICK);
  }

  adjustPowerDial(delta) {
    const prev = this.powerDial;
    this.powerDial = Math.max(50, Math.min(120, this.powerDial + delta));
    if (this.powerDial !== prev) {
      this.audio.playKnobTick(delta > 0);
      this.emitSfx(SFX.KNOB_TICK);
      if (this.powerDial === 120 && prev < 120) {
        this.showCallout("OVERDRIVE 120% • 2.0x SCORE!");
      }
    }
  }

  triggerSiren() {
    if (this.hornTimer > 0) return;
    this.hornTimer = 0.45;
    this.audio.playHorn();
    this.emitSfx(SFX.SIREN);

    let cleared = false;
    for (const car of this.cars) {
      let dz = car.z - this.position;
      if (dz < -this.trackLength / 2) dz += this.trackLength;
      if (dz > 180 && dz < 5800 && Math.abs(car.x - this.playerX) < 0.65) {
        car.honkedTimer = 1.6;
        if (car.x <= -0.2) car.targetX = 0.62;
        else if (car.x >= 0.2) car.targetX = -0.62;
        else car.targetX = this.playerX > 0 ? -0.62 : 0.62;
        cleared = true;
      }
    }
    if (cleared) {
      this.score += 120;
      this.showCallout("MLG AIRHORN! +120");
    } else {
      this.showCallout("BAP-BAP-BAP-BAAAA!");
    }
  }

  // ==================== SOCKET.IO (UNO Q WebUI :7000) + WS FALLBACK ====================
  connectWebSocket() {
    // 1. Standalone Arduino WebUI Brick (Socket.IO on same origin, e.g. http://192.168.1.19:7000)
    if (typeof window.io === "function" && window.location.port !== "8000") {
      const socket = window.io({ transports: ["websocket", "polling"] });
      this.sio = socket;
      socket.on("connect", () => {
        socket.emit("cmd", { cmd: "mode", mode: "game" });
      });
      socket.on("state", (msg) => {
        this.handleHardwareMessage(msg);
      });
      socket.on("disconnect", () => {
        this.hwInput.connected = false;
        this.el.wsStatus.textContent = "RECONNECTING";
        this.el.wsStatus.className = "ws-pill offline";
      });
      return;
    }

    // 2. Fallback: local laptop_bridge.py WebSocket on ws://localhost:8765
    const params = new URLSearchParams(window.location.search);
    const url = params.get("ws") || this.config.websocketUrl;
    if (!url) return;

    const tryConnect = () => {
      try {
        const ws = new WebSocket(url);
        ws.onopen = () => {
          this.ws = ws;
        };
        ws.onmessage = (ev) => {
          try {
            this.handleHardwareMessage(JSON.parse(ev.data));
          } catch (_) {}
        };
        ws.onclose = () => {
          this.ws = null;
          this.hwInput.connected = false;
          this.el.wsStatus.textContent = "KB MODE";
          this.el.wsStatus.className = "ws-pill offline";
          setTimeout(tryConnect, 3000);
        };
        ws.onerror = () => ws.close();
      } catch (_) {}
    };
    tryConnect();
  }

  handleHardwareMessage(msg) {
    if (!msg || typeof msg !== "object") return;
    const isUnoLive = msg.unoConnected !== undefined ? Boolean(msg.unoConnected) : true;
    if (isUnoLive !== this.hwInput.connected) {
      this.hwInput.connected = isUnoLive;
      this.el.wsStatus.textContent = isUnoLive ? "UNO Q LIVE" : "KB MODE";
      this.el.wsStatus.className = isUnoLive ? "ws-pill online" : "ws-pill offline";
    }
    if (!isUnoLive) return;

    if (typeof msg.steer === "number") {
      this.hwInput.steer = Math.max(-1, Math.min(1, msg.steer));
    }
    if (typeof msg.knobDelta === "number" && msg.knobDelta !== 0) {
      if (this.state === "RACING") this.adjustPowerDial(msg.knobDelta * 5);
    }
    if (msg.knobClick) {
      if (this.state === "TITLE") this.startCountdown();
    }

    const nextA = Boolean(msg.btnA);
    const nextB = Boolean(msg.btnB);
    const nextC = Boolean(msg.btnC);
    const pressA = nextA && !this.hwInput.btnA;
    const pressB = nextB && !this.hwInput.btnB;
    const pressC = nextC && !this.hwInput.btnC;

    if (this.state === "TITLE") {
      if (pressB) this.startCountdown();
    } else if (this.state === "RACING") {
      if (pressA) this.tryActivateShield();
      if (pressB) this.tryActivateTurbo();
      if (pressC) this.triggerSiren();
    }

    this.hwInput.btnA = nextA;
    this.hwInput.btnB = nextB;
    this.hwInput.btnC = nextC;
  }

  emitSfx(sfxId) {
    const payload = { cmd: "sfx", id: sfxId };
    if (this.sio && this.sio.connected) {
      this.sio.emit("cmd", payload);
      return;
    }
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(payload));
    }
  }

  sendTelemetry(now) {
    if (now - this.lastTelemetrySent < 50) return; // 20 Hz
    this.lastTelemetrySent = now;
    const countdownStep = this.state === "COUNTDOWN" ? Math.max(0, Math.ceil(this.countdownTimer)) : -1;
    const finalSec = (this.state === "RACING" && this.timeLeft <= 5.0 && this.timeLeft > 0)
      ? Math.ceil(this.timeLeft)
      : -1;
    const payload = {
      state: this.state,
      countdown: countdownStep,
      finalSec,
      rpmPct: Number(this.rpmPct.toFixed(2)),
      redline: this.rpmPct >= 0.92 && !this.nosActive,
      nosActive: this.nosActive,
      shieldActive: this.shieldActive,
      turn: this.currentTurn,
      powerDial: this.powerDial
    };
    if (this.sio && this.sio.connected) {
      this.sio.emit("telemetry", payload);
      return;
    }
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(payload));
    }
  }

  // ==================== GAME FLOW ====================
  startCountdown() {
    this.audio.init();
    this.state = "COUNTDOWN";
    this.countdownTimer = 3.05;
    this.lastCountdownNum = 4;

    this.position = 0;
    this.playerX = 0;
    this.speed = 0;
    this.skyOffset = 0;
    this.powerDial = 100;
    this.turboMode = "READY";
    this.turboTimer = 0;
    this.nosActive = false;
    this.shieldMode = "READY";
    this.shieldTimer = 0;
    this.shieldActive = false;
    this.curveCarveAccum = 0;
    this.hornTimer = 0;
    this.crashTimer = 0;
    this.shake = 0;
    this.score = 0;
    this.distanceMeters = 0;
    this.topSpeedKmh = 0;
    this.nearMissCount = 0;
    this.timeLeft = this.raceDuration;
    this.lastFinalSecBeep = 6;
    this.prevSharpAlert = false;
    this.spawnTraffic();

    this.el.titleScreen.classList.add("hidden");
    this.el.finishScreen.classList.add("hidden");
    this.el.hud.classList.remove("hidden");
    this.el.countdownOverlay.classList.remove("hidden");
    this.el.eventCallout.textContent = "";
    this.updateTurboBarUI();
    this.updateShieldBarUI();
  }

  finishRace() {
    this.state = "TITLE";
    this.nosActive = false;
    this.shieldActive = false;
    this.audio.stopEngine();
    this.audio.playFinish();
    this.emitSfx(SFX.FINISH);

    // Save run to booth leaderboard and show Last Run summary right on the Start Menu!
    const finalPts = Math.floor(this.score);
    const distKm = (this.distanceMeters / 1000).toFixed(2);
    const topKmh = Math.round(this.topSpeedKmh);
    this.saveLeaderboardScore("UNO", finalPts, this.raceDuration);

    if (this.el.lastRunBanner && this.el.lastRunText) {
      this.el.lastRunText.textContent = `LAST RUN: ${finalPts.toLocaleString()} PTS • ${distKm} km • ${topKmh} km/h`;
      this.el.lastRunBanner.classList.remove("hidden");
    }

    // Go directly back to the Start Menu so the next player can press Btn B immediately!
    this.el.hud.classList.add("hidden");
    this.el.finishScreen.classList.add("hidden");
    this.el.titleScreen.classList.remove("hidden");
    this.renderLeaderboards();
  }

  // ==================== LEADERBOARD ====================
  getLeaderboard() {
    try {
      const raw = localStorage.getItem(LB_KEY);
      if (raw) return JSON.parse(raw);
    } catch (_) {}
    return [
      { name: "UNQ", score: 18500, sec: 45 },
      { name: "EDG", score: 14200, sec: 45 },
      { name: "MOD", score: 10800, sec: 45 }
    ];
  }

  saveLeaderboardScore(name, score, sec) {
    const list = this.getLeaderboard();
    list.push({ name, score: Math.floor(score), sec });
    list.sort((a, b) => b.score - a.score);
    const top5 = list.slice(0, 5);
    try { localStorage.setItem(LB_KEY, JSON.stringify(top5)); } catch (_) {}
    this.renderLeaderboards();
  }

  renderLeaderboards() {
    const list = this.getLeaderboard();
    const html = list
      .map((row, idx) => `<li><span>#${idx + 1} ${row.name} <small>(${row.sec}s)</small></span><span>${row.score.toLocaleString()}</span></li>`)
      .join("");
    this.el.titleLeaderboard.innerHTML = html;
    this.el.finishLeaderboard.innerHTML = html;
  }

  cycleInitialChar(dir) {
    this.initials[this.activeSlot] = (this.initials[this.activeSlot] + dir + ALPHABET.length) % ALPHABET.length;
    this.audio.playKnobTick(dir > 0);
    this.emitSfx(SFX.KNOB_TICK);
    this.updateInitialSlotsUI();
  }

  confirmInitialSlot(saveNow) {
    if (saveNow || this.activeSlot >= 2) {
      const name = this.initials.map((i) => ALPHABET[i]).join("");
      this.saveLeaderboardScore(name, this.score, this.raceDuration);
      this.scoreSaved = true;
      this.el.initialsBox.classList.add("hidden");
      this.audio.playBoostPad();
      this.emitSfx(SFX.TURBO_READY);
    } else {
      this.activeSlot++;
      this.audio.playKnobTick(true);
      this.emitSfx(SFX.KNOB_TICK);
      this.updateInitialSlotsUI();
    }
  }

  updateInitialSlotsUI() {
    this.el.slots.forEach((slot, i) => {
      slot.textContent = ALPHABET[this.initials[i]];
      slot.classList.toggle("active", i === this.activeSlot);
    });
  }

  showCallout(text) {
    this.el.eventCallout.textContent = text;
    this.calloutTimer = 1.25;
  }

  // ==================== MAIN UPDATE LOOP ====================
  resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.canvas.width = Math.floor(window.innerWidth * dpr);
    this.canvas.height = Math.floor(window.innerHeight * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.width = window.innerWidth;
    this.height = window.innerHeight;
  }

  loop(now) {
    requestAnimationFrame((t) => this.loop(t));
    const dt = Math.min(0.05, (now - this.lastTime) / 1000);
    this.lastTime = now;

    try {
      this.update(dt, now);
      this.render();
      this.sendTelemetry(now);
    } catch (err) {
      console.error("TURBO Q frame error:", err);
    }
  }

  update(dt) {
    if (this.calloutTimer > 0) {
      this.calloutTimer -= dt;
      if (this.calloutTimer <= 0) this.el.eventCallout.textContent = "";
    }
    if (this.hornTimer > 0) this.hornTimer -= dt;
    if (this.crashTimer > 0) this.crashTimer -= dt;
    if (this.shake > 0) this.shake = Math.max(0, this.shake - dt * 28);

    if (this.state === "TITLE") {
      this.position = (this.position + 2600 * dt) % this.trackLength;
      return;
    }

    if (this.state === "COUNTDOWN") {
      this.countdownTimer -= dt;
      const num = Math.max(0, Math.ceil(this.countdownTimer));
      if (num !== this.lastCountdownNum) {
        this.lastCountdownNum = num;
        if (num > 0) {
          this.el.countdownText.textContent = String(num);
          this.audio.playCountdown(false);
          this.emitSfx(SFX.COUNT_TICK);
        } else {
          this.el.countdownText.textContent = "GO!";
          this.audio.playCountdown(true);
          this.emitSfx(SFX.COUNT_GO);
        }
      }
      this.renderCountdownPixels(num);
      if (this.countdownTimer <= -0.45) {
        this.state = "RACING";
        this.el.countdownOverlay.classList.add("hidden");
        this.audio.startEngine();
      }
      return;
    }

    if (this.state !== "RACING") return;

    // Timer + Final 5-second buzzer & 8x13 matrix hype countdown!
    this.timeLeft = Math.max(0, this.timeLeft - dt);
    const wholeSec = Math.ceil(this.timeLeft);
    if (wholeSec <= 5 && wholeSec >= 1 && wholeSec < this.lastFinalSecBeep) {
      this.lastFinalSecBeep = wholeSec;
      this.audio.playCountdown(false);
      this.emitSfx(SFX.FINAL_SEC);
      this.showCallout(`${wholeSec}...`);
    }
    if (this.timeLeft <= 0) {
      this.finishRace();
      return;
    }

    // 1. Update 3s Purple Turbo Power Mode & 5s Cooldown
    if (this.turboMode === "ACTIVE") {
      this.turboTimer -= dt;
      this.nosActive = true;
      if (this.turboTimer <= 0) {
        this.turboMode = "COOLDOWN";
        this.turboTimer = TURBO_COOLDOWN_S;
        this.nosActive = false;
      }
    } else if (this.turboMode === "COOLDOWN") {
      this.turboTimer -= dt;
      this.nosActive = false;
      if (this.turboTimer <= 0) {
        this.turboMode = "READY";
        this.turboTimer = 0;
        this.emitSfx(SFX.TURBO_READY);
        this.showCallout("PURPLE TURBO READY!");
      }
    }

    // 1b. Update 2.5s Neon Shield & 6s Cooldown
    if (this.shieldMode === "ACTIVE") {
      this.shieldTimer -= dt;
      this.shieldActive = true;
      if (this.shieldTimer <= 0) {
        this.shieldMode = "COOLDOWN";
        this.shieldTimer = SHIELD_COOLDOWN_S;
        this.shieldActive = false;
      }
    } else if (this.shieldMode === "COOLDOWN") {
      this.shieldTimer -= dt;
      this.shieldActive = false;
      if (this.shieldTimer <= 0) {
        this.shieldMode = "READY";
        this.shieldTimer = 0;
        this.emitSfx(SFX.TURBO_READY);
        this.showCallout("NEON SHIELD READY!");
      }
    }

    // 2. Unified Steering Input (boosted 1.45x gain so a natural 35° wrist tilt hits full turn!)
    let steerInput = 0;
    if (this.keys.has("ArrowLeft") || this.keys.has("KeyA")) steerInput -= 1;
    if (this.keys.has("ArrowRight") || this.keys.has("KeyD")) steerInput += 1;
    if (this.hwInput.connected) {
      const boosted = Math.max(-1, Math.min(1, this.hwInput.steer * 1.48));
      if (Math.abs(boosted) > 0.02 || steerInput === 0) {
        steerInput = boosted;
      }
    }
    this.steerVisual += (steerInput - this.steerVisual) * Math.min(1, dt * 12);

    const hornActive = this.hornTimer > 0 || this.keys.has("KeyH") || this.hwInput.btnC;

    // 3. Constant Auto-Throttle scaled by F1 Engine Power Dial + 3s Purple Turbo
    const dialFactor = this.powerDial / 100;
    const targetMax = BASE_MAX_SPEED * dialFactor * (this.nosActive ? 1.32 : 1.0);
    const accel = (this.nosActive ? 6800 : 3600) * dialFactor;

    if (this.speed < targetMax) {
      this.speed = Math.min(targetMax, this.speed + accel * dt);
    } else {
      this.speed = Math.max(targetMax, this.speed - 3400 * dt);
    }

    const offRoad = Math.abs(this.playerX) > 1.04;
    if (offRoad) {
      this.speed = Math.max(2000, this.speed - 4600 * dt);
      this.shake = Math.max(this.shake, 2.5);
    }

    // 4. Advance along track & enjoy smooth, responsive corner carving!
    const prevPos = this.position;
    this.position = (this.position + this.speed * dt) % this.trackLength;
    const playerSeg = this.findSegment(this.position);

    const speedRatio = this.speed / BASE_MAX_SPEED;
    const gripBonus = this.nosActive ? 1.2 : (this.shieldActive ? 1.15 : 1.1);
    this.playerX += steerInput * dt * 1.95 * Math.max(0.45, Math.min(1.15, speedRatio)) * gripBonus;
    // Gentle centrifugal pull so turns feel engaging & carvable, never punishing
    this.playerX -= playerSeg.curve * speedRatio * dt * 0.165;
    this.playerX = Math.max(-1.75, Math.min(1.75, this.playerX));

    // Parallax sky shift as you carve around curves
    this.skyOffset = (this.skyOffset + playerSeg.curve * speedRatio * dt * 26) % 2000;

    // Reward smooth on-road corner carving!
    if (!offRoad && Math.abs(playerSeg.curve) >= 1.8 && Math.sign(steerInput) === Math.sign(playerSeg.curve)) {
      this.curveCarveAccum += dt;
      if (this.curveCarveAccum >= 1.35) {
        this.curveCarveAccum = 0;
        const bonus = Math.round(180 * this.getScoreMultiplier());
        this.score += bonus;
        this.showCallout(`APEX CARVE! +${bonus}`);
      }
    } else {
      this.curveCarveAccum = Math.max(0, this.curveCarveAccum - dt * 0.5);
    }

    // Boost pad collision
    if (playerSeg.boostPad && Math.abs(this.playerX - playerSeg.boostPad.x) < 0.34) {
      const prevSeg = this.findSegment(prevPos);
      if (prevSeg !== playerSeg) {
        this.speed = Math.min(BASE_MAX_SPEED * 1.5, this.speed + 1800);
        if (this.turboMode === "COOLDOWN") {
          this.turboTimer = Math.max(0.05, this.turboTimer - 1.5);
        }
        this.score += 300;
        this.audio.playBoostPad();
        this.emitSfx(SFX.BOOST_PAD);
        this.showCallout("BOOST PAD! +300");
      }
    }

    // 5. Traffic cars & collisions / near misses
    for (const seg of this.segments) seg.cars.length = 0;

    for (const car of this.cars) {
      car.z = (car.z + car.speed * dt) % this.trackLength;
      if (car.honkedTimer > 0) car.honkedTimer -= dt;
      if (car.smashedTimer > 0) {
        car.smashedTimer -= dt;
        if (car.smashedTimer <= 0) {
          const lanes = [-0.62, 0, 0.62];
          car.targetX = lanes[Math.floor(Math.random() * lanes.length)];
        }
      }
      car.x += (car.targetX - car.x) * Math.min(1, dt * (car.smashedTimer > 0 ? 10.0 : 4.5));

      const seg = this.findSegment(car.z);
      seg.cars.push(car);

      let dz = car.z - this.position;
      if (dz < -this.trackLength / 2) dz += this.trackLength;
      if (dz > this.trackLength / 2) dz -= this.trackLength;

      if (car.smashedTimer <= 0 && dz > 0 && dz < 300 && Math.abs(car.x - this.playerX) < 0.35 && this.crashTimer <= 0) {
        if (this.shieldActive) {
          // NEON SHIELD SMASH! Blast traffic car flying off the road & score +400!
          car.targetX = car.x >= this.playerX ? 2.2 : -2.2;
          car.smashedTimer = 1.6;
          car.honkedTimer = 1.6;
          this.crashTimer = 0.2;
          this.shake = 6;
          const bonus = Math.round(400 * this.getScoreMultiplier());
          this.score += bonus;
          this.audio.playShieldSmash?.();
          this.emitSfx(SFX.SHIELD_SMASH);
          this.showCallout(`SHIELD SMASH! +${bonus}`);
        } else {
          this.speed = Math.max(1800, this.speed * 0.48);
          this.crashTimer = 0.7;
          this.shake = 12;
          this.audio.playCrash?.();
          this.emitSfx(SFX.CRASH);
          this.showCallout("BUMP! WATCH TRAFFIC!");
        }
      }

      if (dz < -60 && dz > -420 && !car.nearMissed && this.speed > 3600) {
        if (Math.abs(car.x - this.playerX) < 0.72) {
          car.nearMissed = true;
          this.nearMissCount++;
          const bonus = Math.round(250 * this.getScoreMultiplier());
          this.score += bonus;
          this.audio.playNearMiss();
          this.emitSfx(SFX.NEAR_MISS);
          this.showCallout(`NEAR MISS! +${bonus}`);
        }
      } else if (dz > 1000) {
        car.nearMissed = false;
      }
    }

    // 6. Speedometer & Scoring (displays thrilling arcade KM/H while road pace stays smooth)
    const speedKmh = (this.speed / BASE_MAX_SPEED) * 245;
    if (speedKmh > this.topSpeedKmh) this.topSpeedKmh = speedKmh;
    this.distanceMeters += (speedKmh / 3.6) * dt;

    const mult = this.getScoreMultiplier();
    if (!offRoad) {
      this.score += (speedKmh * 1.55) * mult * dt;
    }

    const normalizedSpd = Math.min(1.35, this.speed / (BASE_MAX_SPEED * 1.2));
    this.rpmPct = Math.min(1, Math.max(0.14, normalizedSpd * 0.88 + (this.nosActive ? 0.18 : 0)));
    this.audio.updateEngine(this.rpmPct, this.nosActive);

    this.updateCoPilotMinimap();
    this.updateHUD(speedKmh, mult, hornActive);
  }

  getScoreMultiplier() {
    let m = 0.7 + ((this.powerDial - 50) / 70) * 1.3;
    if (this.nosActive) m += 1.0; // Big reward during 3s Purple Turbo!
    if (this.shieldActive) m += 0.3;
    return Number(m.toFixed(1));
  }

  findSegment(z) {
    const idx = Math.floor(((z % this.trackLength) + this.trackLength) % this.trackLength / SEGMENT_LENGTH);
    return this.segments[idx % this.segments.length];
  }

  // ==================== HUD & CO-PILOT MINIMAP ====================
  updateCoPilotMinimap() {
    const ctx = this.mmCtx;
    const w = this.minimapCanvas.width;
    const h = this.minimapCanvas.height;

    ctx.fillStyle = "#04030b";
    ctx.fillRect(0, 0, w, h);

    const startIdx = this.findSegment(this.position).index;
    const lookahead = 65;
    let x = w / 2;
    let y = h - 18;
    let heading = 0;
    let curveSum = 0;

    const pts = [{ x, y }];
    for (let i = 1; i <= lookahead; i++) {
      const seg = this.segments[(startIdx + i) % this.segments.length];
      heading += seg.curve * 0.013;
      if (i >= 8 && i <= 42) curveSum += seg.curve;
      x += Math.sin(heading) * 2.15;
      y -= Math.cos(heading) * 1.95;
      pts.push({ x, y });
    }

    ctx.lineCap = "round";
    ctx.lineJoin = "round";

    ctx.strokeStyle = this.nosActive ? "rgba(184, 41, 255, 0.38)" : "rgba(0, 240, 255, 0.32)";
    ctx.lineWidth = 14;
    ctx.beginPath();
    pts.forEach((p, i) => (i === 0 ? ctx.moveTo(p.x, p.y) : ctx.lineTo(p.x, p.y)));
    ctx.stroke();

    ctx.strokeStyle = this.nosActive ? "#d45bff" : "#00f0ff";
    ctx.lineWidth = 7;
    ctx.beginPath();
    pts.forEach((p, i) => (i === 0 ? ctx.moveTo(p.x, p.y) : ctx.lineTo(p.x, p.y)));
    ctx.stroke();

    ctx.fillStyle = "#ffe600";
    ctx.beginPath();
    ctx.moveTo(w / 2, h - 25);
    ctx.lineTo(w / 2 - 7, h - 10);
    ctx.lineTo(w / 2 + 7, h - 10);
    ctx.closePath();
    ctx.fill();

    const avgCurve = curveSum / 35;
    let label = "↑ STRAIGHT";
    let cls = "turn-badge straight";
    this.currentTurn = "STRAIGHT";

    if (avgCurve > 2.6) {
      label = "↱ SHARP R";
      cls = "turn-badge turn-sharp";
      this.currentTurn = "SHARP_RIGHT";
    } else if (avgCurve > 0.95) {
      label = "→ RIGHT";
      cls = "turn-badge turn-right";
      this.currentTurn = "RIGHT";
    } else if (avgCurve < -2.6) {
      label = "↰ SHARP L";
      cls = "turn-badge turn-sharp";
      this.currentTurn = "SHARP_LEFT";
    } else if (avgCurve < -0.95) {
      label = "← LEFT";
      cls = "turn-badge turn-left";
      this.currentTurn = "LEFT";
    }

    // Trigger sharp-turn co-pilot double chirp on wheel buzzer upon entering sharp turn zone!
    const isSharp = this.currentTurn === "SHARP_LEFT" || this.currentTurn === "SHARP_RIGHT";
    if (isSharp && !this.prevSharpAlert) {
      this.emitSfx(SFX.SHARP_TURN);
    }
    this.prevSharpAlert = isSharp;

    this.el.turnBadge.textContent = label;
    this.el.turnBadge.className = cls;
  }

  renderCountdownPixels(num) {
    // Matches exact F1 starting sequence on physical Modulino Pixels:
    // 3 -> 2 Red | 2 -> 4 Red | 1 -> 6 Yellow | 0 (GO!) -> All 8 Green!
    this.el.rpmPixels.forEach((led, idx) => {
      led.className = "pixel-led";
      if (num === 3 && idx < 2) led.classList.add("on-red");
      else if (num === 2 && idx < 4) led.classList.add("on-red");
      else if (num === 1 && idx < 6) led.classList.add("on-yellow");
      else if (num <= 0) led.classList.add("on-green");
    });
  }

  updateTurboBarUI() {
    if (this.turboMode === "READY") {
      this.el.turboBarLabel.textContent = "TURBO READY";
      this.el.turboBarLabel.style.color = "#d45bff";
      this.el.nosBarFill.style.width = "100%";
      this.el.nosBarFill.classList.remove("cooldown");
    } else if (this.turboMode === "ACTIVE") {
      this.el.turboBarLabel.textContent = `TURBO ${this.turboTimer.toFixed(1)}s`;
      this.el.turboBarLabel.style.color = "#f582ff";
      this.el.nosBarFill.style.width = `${(this.turboTimer / TURBO_DURATION_S) * 100}%`;
      this.el.nosBarFill.classList.remove("cooldown");
    } else {
      this.el.turboBarLabel.textContent = `COOL ${this.turboTimer.toFixed(1)}s`;
      this.el.turboBarLabel.style.color = "#98a2c7";
      const pct = ((TURBO_COOLDOWN_S - this.turboTimer) / TURBO_COOLDOWN_S) * 100;
      this.el.nosBarFill.style.width = `${Math.max(0, Math.min(100, pct))}%`;
      this.el.nosBarFill.classList.add("cooldown");
    }
  }

  updateShieldBarUI() {
    if (this.shieldMode === "READY") {
      this.el.shieldBarLabel.textContent = "SHIELD READY";
      this.el.shieldBarLabel.style.color = "#00f0ff";
      this.el.shieldBarFill.style.width = "100%";
      this.el.shieldBarFill.classList.remove("cooldown");
    } else if (this.shieldMode === "ACTIVE") {
      this.el.shieldBarLabel.textContent = `SHIELD ${this.shieldTimer.toFixed(1)}s`;
      this.el.shieldBarLabel.style.color = "#b8ffff";
      this.el.shieldBarFill.style.width = `${(this.shieldTimer / SHIELD_DURATION_S) * 100}%`;
      this.el.shieldBarFill.classList.remove("cooldown");
    } else {
      this.el.shieldBarLabel.textContent = `COOL ${this.shieldTimer.toFixed(1)}s`;
      this.el.shieldBarLabel.style.color = "#98a2c7";
      const pct = ((SHIELD_COOLDOWN_S - this.shieldTimer) / SHIELD_COOLDOWN_S) * 100;
      this.el.shieldBarFill.style.width = `${Math.max(0, Math.min(100, pct))}%`;
      this.el.shieldBarFill.classList.add("cooldown");
    }
  }

  updateHUD(speedKmh, mult, hornActive) {
    this.el.timerValue.textContent = this.timeLeft.toFixed(1);
    this.el.timerValue.classList.toggle("urgent", this.timeLeft <= 10);
    this.el.scoreValue.textContent = String(Math.floor(this.score)).padStart(6, "0");
    this.el.multValue.textContent = `${mult.toFixed(1)}x`;
    this.el.speedValue.textContent = String(Math.round(speedKmh));

    let modeLabel = `SPORT ${this.powerDial}%`;
    if (this.nosActive) modeLabel = `PURPLE TURBO!`;
    else if (this.shieldActive) modeLabel = `NEON SHIELD!`;
    else if (this.powerDial <= 75) modeLabel = `ECO ${this.powerDial}%`;
    else if (this.powerDial >= 115) modeLabel = `OVERDRIVE ${this.powerDial}%`;
    this.el.powerModeBadge.textContent = modeLabel;
    this.el.powerModeBadge.classList.toggle("overdrive", this.powerDial >= 115 || this.nosActive);

    this.el.powerBarFill.style.width = `${((this.powerDial - 50) / 70) * 100}%`;
    this.updateTurboBarUI();
    this.updateShieldBarUI();

    const litCount = Math.round(this.rpmPct * 8);
    const flash = Math.floor(performance.now() / 85) % 2 === 0;
    const wave = Math.floor(performance.now() / 65) % 8;
    this.el.rpmPixels.forEach((led, idx) => {
      led.className = "pixel-led";
      if (this.nosActive) {
        if (idx === wave || idx === (wave + 4) % 8 || flash) led.classList.add("on-turbo");
        else led.classList.add("on-turbo");
      } else if (this.shieldActive) {
        led.style.background = (idx % 2 === (flash ? 0 : 1)) ? "#b8ffff" : "#00f0ff";
        led.style.boxShadow = "0 0 12px #00f0ff";
        return;
      } else if (this.rpmPct >= 0.93 && flash) {
        led.classList.add("on-red");
      } else if (idx < litCount) {
        if (idx < 4) led.classList.add("on-green");
        else if (idx < 6) led.classList.add("on-yellow");
        else led.classList.add("on-red");
      }
      led.style.background = "";
      led.style.boxShadow = "";
    });

    this.el.steerDot.style.left = `${50 + this.steerVisual * 44}%`;
    this.el.mirrorKnob.textContent = `${this.powerDial}%`;
    this.el.btnA.className = this.shieldActive ? "m-btn active shield" : "m-btn";
    this.el.btnB.className = this.nosActive ? "m-btn active turbo" : "m-btn";
    this.el.btnC.className = hornActive ? "m-btn active horn" : "m-btn";
  }

  // ==================== PSEUDO-3D OUTRUN RENDERER ====================
  render() {
    const ctx = this.ctx;
    const W = this.width;
    const H = this.height;
    if (!W || !H) return;

    ctx.save();
    if (this.shake > 0.2) {
      ctx.translate((Math.random() - 0.5) * this.shake, (Math.random() - 0.5) * this.shake);
    }

    this.drawBackdrop(ctx, W, H);

    const fov = this.nosActive ? 110 : 100;
    const cameraDepth = 1 / Math.tan(((fov / 2) * Math.PI) / 180);
    const baseSeg = this.findSegment(this.position);
    const basePercent = (this.position % SEGMENT_LENGTH) / SEGMENT_LENGTH;
    const playerY = baseSeg.p1.world.y + (baseSeg.p2.world.y - baseSeg.p1.world.y) * basePercent;

    let maxY = H;
    let x = 0;
    let dx = -(baseSeg.curve * basePercent);

    const project = (p, camX, camY, camZ) => {
      p.camera.x = (p.world.x || 0) - camX;
      p.camera.y = (p.world.y || 0) - camY;
      p.camera.z = (p.world.z || 0) - camZ;
      const scale = cameraDepth / Math.max(1, p.camera.z);
      p.screen.scale = scale;
      p.screen.x = Math.round(W / 2 + (scale * p.camera.x * W) / 2);
      p.screen.y = Math.round(H / 2 - (scale * p.camera.y * H) / 2);
      p.screen.w = Math.round((scale * ROAD_WIDTH * W) / 2);
    };

    const visibleSegs = [];

    for (let n = 0; n < DRAW_DISTANCE; n++) {
      const seg = this.segments[(baseSeg.index + n) % this.segments.length];
      const looped = seg.index < baseSeg.index;
      const camZ = this.position - (looped ? this.trackLength : 0);

      project(seg.p1, this.playerX * ROAD_WIDTH - x, playerY + CAMERA_HEIGHT, camZ);
      project(seg.p2, this.playerX * ROAD_WIDTH - x - dx, playerY + CAMERA_HEIGHT, camZ);

      x += dx;
      dx += seg.curve;

      seg.clip = maxY;
      if (seg.p1.camera.z <= cameraDepth || seg.p2.screen.y >= seg.p1.screen.y || seg.p2.screen.y >= maxY) {
        continue;
      }

      this.drawRoadSegment(ctx, W, seg);
      visibleSegs.push(seg);
      maxY = seg.p2.screen.y;
    }

    for (let i = visibleSegs.length - 1; i >= 0; i--) {
      const seg = visibleSegs[i];
      if (seg.gantry) this.drawGantry(ctx, seg);
      if (seg.chevron !== 0) this.drawTurnChevron(ctx, seg);
      if (seg.billboard) this.drawBillboard(ctx, seg);
      for (const car of seg.cars) {
        this.drawTrafficCar(ctx, seg, car);
      }
    }

    this.drawPlayerCar(ctx, W, H);

    if (this.nosActive) {
      this.drawSpeedLines(ctx, W, H);
    }

    ctx.restore();
  }

  drawBackdrop(ctx, W, H) {
    const horizon = H * 0.52;
    const sky = ctx.createLinearGradient(0, 0, 0, horizon);
    if (this.nosActive) {
      sky.addColorStop(0, "#14032b");
      sky.addColorStop(0.55, "#3a0b6e");
      sky.addColorStop(1, "#9a189e");
    } else {
      sky.addColorStop(0, "#070316");
      sky.addColorStop(0.55, "#1c0b3b");
      sky.addColorStop(1, "#63135d");
    }
    ctx.fillStyle = sky;
    ctx.fillRect(0, 0, W, horizon + 2);

    const parallaxPx = (this.skyOffset / 2000) * W;

    ctx.fillStyle = "rgba(255, 255, 255, 0.75)";
    for (const s of this.stars) {
      const sx = (((s.x * W - parallaxPx * 0.35) % W) + W) % W;
      ctx.beginPath();
      ctx.arc(sx, s.y * H, s.r, 0, Math.PI * 2);
      ctx.fill();
    }

    // OutRun Retro Striped Sun (shifts gently with steering parallax!)
    const sunR = Math.min(W, H) * 0.14;
    const sunX = W * 0.5 - Math.sin((this.skyOffset / 2000) * Math.PI * 2) * (W * 0.08);
    const sunY = horizon - sunR * 0.35;
    const sunGrad = ctx.createLinearGradient(sunX, sunY - sunR, sunX, sunY + sunR);
    sunGrad.addColorStop(0, this.nosActive ? "#f582ff" : "#ffe600");
    sunGrad.addColorStop(0.55, this.nosActive ? "#b829ff" : "#ff6b00");
    sunGrad.addColorStop(1, "#ff2a85");
    ctx.fillStyle = sunGrad;
    ctx.beginPath();
    ctx.arc(sunX, sunY, sunR, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = this.nosActive ? "#380b63" : "#3a0e4b";
    for (let i = 0; i < 5; i++) {
      const sy = sunY + sunR * (0.1 + i * 0.17);
      ctx.fillRect(sunX - sunR, sy, sunR * 2, 2 + i * 1.4);
    }

    // Parallax Mountains (tile seamlessly left/right as you turn!)
    ctx.fillStyle = "#120726";
    const peaks = [0.0, 0.12, 0.24, 0.37, 0.50, 0.63, 0.76, 0.89, 1.0];
    const heights = [0.03, 0.11, 0.05, 0.14, 0.06, 0.13, 0.05, 0.10, 0.03];
    const shift = ((parallaxPx % W) + W) % W;
    for (const tile of [-W, 0, W]) {
      ctx.beginPath();
      ctx.moveTo(tile - shift, horizon);
      peaks.forEach((px, idx) => {
        ctx.lineTo(tile - shift + px * W, horizon - heights[idx] * H);
      });
      ctx.lineTo(tile - shift + W, horizon);
      ctx.closePath();
      ctx.fill();
    }

    ctx.fillStyle = "#100824";
    ctx.fillRect(0, horizon, W, H - horizon);
  }

  drawRoadSegment(ctx, W, seg) {
    const x1 = seg.p1.screen.x, y1 = seg.p1.screen.y, w1 = seg.p1.screen.w;
    const x2 = seg.p2.screen.x, y2 = seg.p2.screen.y, w2 = seg.p2.screen.w;

    const r1 = w1 / 7, r2 = w2 / 7;
    const l1 = w1 / 34, l2 = w2 / 34;

    ctx.fillStyle = seg.dark ? "#110929" : "#180d38";
    ctx.fillRect(0, y2, W, y1 - y2 + 1);

    const rumbleColor = this.nosActive
      ? (seg.dark ? "#b829ff" : "#f582ff")
      : (seg.dark ? "#ff2a85" : "#00f0ff");
    this.drawPoly(ctx, x1 - w1 - r1, y1, x1 - w1, y1, x2 - w2, y2, x2 - w2 - r2, y2, rumbleColor);
    this.drawPoly(ctx, x1 + w1 + r1, y1, x1 + w1, y1, x2 + w2, y2, x2 + w2 + r2, y2, rumbleColor);

    this.drawPoly(ctx, x1 - w1, y1, x1 + w1, y1, x2 + w2, y2, x2 - w2, y2, seg.dark ? "#1b1d30" : "#23263f");

    if (!seg.dark) {
      const lw1 = (w1 * 2) / LANES;
      const lw2 = (w2 * 2) / LANES;
      let lanex1 = x1 - w1 + lw1;
      let lanex2 = x2 - w2 + lw2;
      for (let lane = 1; lane < LANES; lane++) {
        this.drawPoly(ctx, lanex1 - l1 / 2, y1, lanex1 + l1 / 2, y1, lanex2 + l2 / 2, y2, lanex2 - l2 / 2, y2, "rgba(255,255,255,0.55)");
        lanex1 += lw1;
        lanex2 += lw2;
      }
    }

    if (seg.boostPad) {
      const px1 = x1 + seg.boostPad.x * w1;
      const px2 = x2 + seg.boostPad.x * w2;
      const bw1 = w1 * 0.22;
      const bw2 = w2 * 0.22;
      this.drawPoly(ctx, px1 - bw1, y1, px1 + bw1, y1, px2 + bw2, y2, px2 - bw2, y2, "#b829ff");
    }
  }

  drawTurnChevron(ctx, seg) {
    // Glowing roadside chevron signs on the OUTSIDE of curves so players see turns coming early!
    const s = seg.p1.screen;
    if (s.w < 16) return;
    const isRightTurn = seg.chevron > 0;
    const outerSide = isRightTurn ? -1 : 1; // Right turn -> sign on left outer barrier pointing '>>>'
    const signW = s.w * 0.30;
    const signH = signW * 0.62;
    const poleH = signH * 0.45;
    const sx = s.x + outerSide * (s.w * 1.24) - signW / 2;
    const sy = s.y - signH - poleH;
    if (sy > seg.clip) return;

    ctx.save();
    ctx.beginPath();
    ctx.rect(0, 0, this.width, seg.clip);
    ctx.clip();

    ctx.fillStyle = "#2d3254";
    ctx.fillRect(sx + signW * 0.44, sy + signH, signW * 0.12, poleH);

    ctx.fillStyle = "#0b081c";
    ctx.strokeStyle = "#ffe600";
    ctx.lineWidth = Math.max(1.5, s.w * 0.012);
    ctx.fillRect(sx, sy, signW, signH);
    ctx.strokeRect(sx, sy, signW, signH);

    if (signW > 20) {
      ctx.fillStyle = "#ffe600";
      ctx.font = `900 ${Math.max(9, Math.floor(signH * 0.65))}px monospace`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(isRightTurn ? ">>" : "<<", sx + signW / 2, sy + signH * 0.53);
    }
    ctx.restore();
  }

  drawPoly(ctx, x1, y1, x2, y2, x3, y3, x4, y4, color) {
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.lineTo(x3, y3);
    ctx.lineTo(x4, y4);
    ctx.closePath();
    ctx.fill();
  }

  drawBillboard(ctx, seg) {
    const s = seg.p1.screen;
    if (s.w < 14) return;
    const bb = seg.billboard;
    const boardW = s.w * 0.85;
    const boardH = boardW * 0.42;
    const poleH = boardH * 0.55;
    const bx = s.x + bb.side * (s.w * 1.48) - boardW / 2;
    const by = s.y - boardH - poleH;

    if (by > seg.clip) return;

    ctx.save();
    ctx.beginPath();
    ctx.rect(0, 0, this.width, seg.clip);
    ctx.clip();

    ctx.fillStyle = "#3b4166";
    ctx.fillRect(bx + boardW * 0.46, by + boardH, boardW * 0.08, poleH);

    ctx.fillStyle = "#09081b";
    ctx.strokeStyle = bb.color;
    ctx.lineWidth = Math.max(2, s.w * 0.015);
    ctx.fillRect(bx, by, boardW, boardH);
    ctx.strokeRect(bx, by, boardW, boardH);

    if (boardW > 46) {
      ctx.fillStyle = "#ffffff";
      ctx.font = `900 ${Math.max(10, Math.floor(boardH * 0.34))}px monospace`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(bb.text, bx + boardW / 2, by + boardH * 0.42, boardW * 0.9);

      ctx.fillStyle = bb.color;
      ctx.font = `700 ${Math.max(8, Math.floor(boardH * 0.2))}px monospace`;
      ctx.fillText(bb.sub, bx + boardW / 2, by + boardH * 0.75, boardW * 0.9);
    }
    ctx.restore();
  }

  drawGantry(ctx, seg) {
    const s = seg.p1.screen;
    if (s.w < 22) return;
    const leftX = s.x - s.w * 1.15;
    const rightX = s.x + s.w * 1.15;
    const pillarW = Math.max(4, s.w * 0.08);
    const archH = s.w * 0.85;
    const bannerH = s.w * 0.22;
    const topY = s.y - archH;

    ctx.save();
    ctx.beginPath();
    ctx.rect(0, 0, this.width, seg.clip);
    ctx.clip();

    ctx.fillStyle = "#262a47";
    ctx.fillRect(leftX, topY, pillarW, archH);
    ctx.fillRect(rightX - pillarW, topY, pillarW, archH);

    ctx.fillStyle = "#0b0920";
    ctx.strokeStyle = "#ff2a85";
    ctx.lineWidth = Math.max(2, s.w * 0.014);
    ctx.fillRect(leftX, topY, rightX - leftX, bannerH);
    ctx.strokeRect(leftX, topY, rightX - leftX, bannerH);

    if (s.w > 70) {
      ctx.fillStyle = "#ffe600";
      ctx.font = `900 ${Math.max(11, Math.floor(bannerH * 0.56))}px monospace`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(`${this.config.gameTitle} • CHECKPOINT`, s.x, topY + bannerH / 2);
    }
    ctx.restore();
  }

  drawTrafficCar(ctx, seg, car) {
    const s = seg.p1.screen;
    if (s.w < 12) return;
    const cw = s.w * 0.40;
    const ch = cw * 0.54;
    const cx = s.x + car.x * s.w;
    const cy = s.y;

    if (cy - ch > seg.clip) return;

    ctx.save();
    ctx.beginPath();
    ctx.rect(0, 0, this.width, seg.clip);
    ctx.clip();

    ctx.fillStyle = "rgba(0,0,0,0.45)";
    ctx.fillRect(cx - cw * 0.52, cy - ch * 0.1, cw * 1.04, ch * 0.14);

    ctx.fillStyle = car.color;
    ctx.fillRect(cx - cw / 2, cy - ch * 0.62, cw, ch * 0.55);

    ctx.fillStyle = "#0e1026";
    ctx.fillRect(cx - cw * 0.34, cy - ch, cw * 0.68, ch * 0.42);

    const hazard = car.honkedTimer > 0 && Math.floor(performance.now() / 90) % 2 === 0;
    ctx.fillStyle = hazard ? "#ffe600" : "#ff1e42";
    ctx.fillRect(cx - cw * 0.44, cy - ch * 0.48, cw * 0.2, ch * 0.14);
    ctx.fillRect(cx + cw * 0.24, cy - ch * 0.48, cw * 0.2, ch * 0.14);

    ctx.restore();
  }

  drawPlayerCar(ctx, W, H) {
    const cx = W / 2 + this.steerVisual * 26; // Subtle lateral sway into turns!
    const cy = H - 96;
    const tilt = this.steerVisual * 0.16;     // Expressive car banking when steering!
    const bounce = this.speed > 400 ? Math.sin(performance.now() * 0.025) * 1.5 : 0;

    ctx.save();
    ctx.translate(cx, cy + bounce);
    ctx.rotate(tilt);

    // Underglow (Purple in 3s Turbo Power Mode!)
    ctx.fillStyle = this.nosActive ? "rgba(195, 45, 255, 0.58)" : "rgba(255, 42, 133, 0.32)";
    ctx.beginPath();
    ctx.ellipse(0, 24, 96, 19, 0, 0, Math.PI * 2);
    ctx.fill();

    // Rear tires
    ctx.fillStyle = "#090912";
    ctx.fillRect(-76, -4, 24, 34);
    ctx.fillRect(52, -4, 24, 34);

    // Chassis (shifts to electric purple sheen during Turbo Mode!)
    const bodyGrad = ctx.createLinearGradient(0, -44, 0, 24);
    bodyGrad.addColorStop(0, "#ffffff");
    bodyGrad.addColorStop(0.45, this.nosActive ? "#d45bff" : "#00f0ff");
    bodyGrad.addColorStop(1, this.nosActive ? "#450d7a" : "#182859");
    ctx.fillStyle = bodyGrad;
    ctx.beginPath();
    ctx.moveTo(-72, 18);
    ctx.lineTo(-64, -14);
    ctx.lineTo(-38, -42);
    ctx.lineTo(38, -42);
    ctx.lineTo(64, -14);
    ctx.lineTo(72, 18);
    ctx.closePath();
    ctx.fill();

    ctx.fillStyle = "#0a0820";
    ctx.beginPath();
    ctx.moveTo(-36, -38);
    ctx.lineTo(36, -38);
    ctx.lineTo(48, -16);
    ctx.lineTo(-48, -16);
    ctx.closePath();
    ctx.fill();

    ctx.fillStyle = this.nosActive ? "#f582ff" : "#ff2a85";
    ctx.fillRect(-68, -22, 136, 7);

    ctx.fillStyle = "#b80028";
    ctx.shadowColor = "#ff2a55";
    ctx.shadowBlur = 10;
    ctx.fillRect(-56, -4, 112, 9);
    ctx.shadowBlur = 0;

    ctx.fillStyle = "#070714";
    ctx.fillRect(-20, 6, 40, 13);
    ctx.fillStyle = "#ffe600";
    ctx.font = "900 9px monospace";
    ctx.textAlign = "center";
    ctx.fillText("UNO-Q", 0, 15);

    // Dual Purple Turbo Exhaust Flames!
    if (this.nosActive) {
      const flameH = 26 + Math.random() * 26;
      ctx.fillStyle = "#c83bff";
      ctx.beginPath();
      ctx.moveTo(-35, 20); ctx.lineTo(-21, 20); ctx.lineTo(-28, 20 + flameH); ctx.closePath();
      ctx.moveTo(21, 20); ctx.lineTo(35, 20); ctx.lineTo(28, 20 + flameH); ctx.closePath();
      ctx.fill();

      ctx.fillStyle = "#f7a8ff";
      ctx.beginPath();
      ctx.moveTo(-31, 20); ctx.lineTo(-25, 20); ctx.lineTo(-28, 20 + flameH * 0.6); ctx.closePath();
      ctx.moveTo(25, 20); ctx.lineTo(31, 20); ctx.lineTo(28, 20 + flameH * 0.6); ctx.closePath();
      ctx.fill();
    }

    // Glowing Electric Cyan Forcefield Dome during 2.5s Neon Shield!
    if (this.shieldActive) {
      const pulse = 0.65 + 0.35 * Math.sin(performance.now() * 0.025);
      ctx.strokeStyle = `rgba(0, 240, 255, ${pulse})`;
      ctx.fillStyle = "rgba(0, 240, 255, 0.16)";
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.ellipse(0, -10, 96, 56, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }

    if (Math.abs(this.steerVisual) > 0.68) {
      ctx.fillStyle = this.nosActive ? "#f582ff" : (this.shieldActive ? "#00f0ff" : "#ffe600");
      for (let i = 0; i < 6; i++) {
        ctx.fillRect(-75 + Math.random() * 150, 18 + Math.random() * 16, 4, 4);
      }
    }

    ctx.restore();
  }

  drawSpeedLines(ctx, W, H) {
    ctx.strokeStyle = "rgba(212, 91, 255, 0.42)";
    ctx.lineWidth = 2.4;
    for (let i = 0; i < 18; i++) {
      const angle = (i / 18) * Math.PI * 2 + (performance.now() * 0.004);
      const r1 = Math.min(W, H) * 0.35;
      const r2 = Math.max(W, H) * 0.72;
      ctx.beginPath();
      ctx.moveTo(W / 2 + Math.cos(angle) * r1, H / 2 + Math.sin(angle) * r1);
      ctx.lineTo(W / 2 + Math.cos(angle) * r2, H / 2 + Math.sin(angle) * r2);
      ctx.stroke();
    }
  }
}

window.addEventListener("DOMContentLoaded", () => {
  new TurboQGame();
});
