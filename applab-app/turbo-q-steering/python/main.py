# SPDX-License-Identifier: MPL-2.0
"""
TURBO Q v4 — 100% Standalone Qualcomm QRB2210 WebUI Engine (python/main.py)
===========================================================================
Hosts the entire TURBO Q arcade game + 3D Calibration Studio directly on the
Arduino UNO Q using the official `arduino:web_ui` Brick (FastAPI + Socket.IO
on port 7000). Zero laptop Python scripts required!

Physical Modulino Pixels Status:
  - Pulsing RED   : No browser / screen connected yet (searching / waiting)
  - Glowing GREEN : Browser connected & READY to play!
  - Cyan/Green/Pink : Live Steering Calibration Gauge (on calibrate.html)
  - F1 Red->Yel->Grn : 3-2-1-GO! Race Start Countdown
  - Pulsing PURPLE : 3s Purple Turbo Power Mode (Button B)
  - Shimmer CYAN   : 2.5s Neon Shield Smash Mode (Button A)
  - Green->Yel->Red: Live RPM Shift Light Bar during racing
"""

from collections import deque
import json
import math
import os
from pathlib import Path
import socket
import threading
import time

from arduino.app_bricks.web_ui import WebUI
from arduino.app_utils import App, Bridge

# Persistent calibration storage inside app directory
APP_DIR = Path(__file__).resolve().parent.parent
CAL_FILE = APP_DIR / "calibration.json"

DEFAULT_CALIBRATION = {
    "calibrated": True,
    "center": [-0.0286, 1.0108, 0.2288],
    "left": [0.9956, -0.0584, 0.2043],
    "right": [-0.9493, -0.2115, 0.1829],
    "deadzone": 0.07,
    "smoothing": 0.35,
    "invert_knob": False,
    "button_map": {"btnA": "a", "btnB": "b", "btnC": "c"},
}


class CalibrationStore:
    def __init__(self, path: Path):
        self.path = path
        self.data = dict(DEFAULT_CALIBRATION)
        self.load()

    def load(self) -> None:
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                self.data.update(loaded)
                print(f"[CAL] Loaded {self.path} (calibrated={self.data.get('calibrated')})", flush=True)
            except Exception as exc:
                print(f"[CAL] Warning reading {self.path}: {exc}", flush=True)
        else:
            self.save()

    def save(self) -> None:
        try:
            self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        except Exception as exc:
            print(f"[CAL] Warning saving {self.path}: {exc}", flush=True)

    def compute_steer(self, ax: float, ay: float, az: float) -> float:
        c = self.data["center"]
        l = self.data["left"]
        r = self.data["right"]

        axis = [r[0] - l[0], r[1] - l[1], r[2] - l[2]]
        if axis[0] ** 2 + axis[1] ** 2 + axis[2] ** 2 < 1e-5:
            return max(-1.0, min(1.0, ax / 0.6))

        rel = [ax - c[0], ay - c[1], az - c[2]]
        proj = rel[0] * axis[0] + rel[1] * axis[1] + rel[2] * axis[2]

        left_rel = [l[0] - c[0], l[1] - c[1], l[2] - c[2]]
        right_rel = [r[0] - c[0], r[1] - c[1], r[2] - c[2]]
        proj_left = left_rel[0] * axis[0] + left_rel[1] * axis[1] + left_rel[2] * axis[2]
        proj_right = right_rel[0] * axis[0] + right_rel[1] * axis[1] + right_rel[2] * axis[2]

        if proj < 0:
            denom = abs(proj_left) if abs(proj_left) > 1e-4 else 0.35
            val = proj / denom
        else:
            denom = abs(proj_right) if abs(proj_right) > 1e-4 else 0.35
            val = proj / denom

        val = max(-1.0, min(1.0, val))
        dz = float(self.data.get("deadzone", 0.07))
        if abs(val) < dz:
            return 0.0
        sign = 1.0 if val > 0 else -1.0
        return sign * ((abs(val) - dz) / max(1e-4, 1.0 - dz))


def get_board_ip() -> str:
    env_ip = os.getenv("HOST_IP")
    if env_ip and not env_ip.startswith("127."):
        return env_ip
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "Arduino.local"


# --- Global State ---
cal = CalibrationStore(CAL_FILE)
bridge_lock = threading.Lock()
state_lock = threading.Lock()
mcu_ready = threading.Event()

connected_sids: set[str] = set()
client_modes: dict[str, str] = {}  # sid -> 'game' | 'calibrate'

# Display modes:
#   0 = Waiting / Searching (Pulsing RED)
#   1 = Connected & Ready (Glowing GREEN)
#   2 = Calibrating (Cyan / Green / Pink steer gauge)
#   3 = Countdown (F1 3-2-1-GO!)
#   4 = Racing (RPM / Purple Turbo / Cyan Shield)
game_phase = "TITLE"   # 'TITLE' | 'COUNTDOWN' | 'RACING' | 'FINISH'
race_rpm = 0
race_turbo = False
race_shield = False
race_red = False
countdown_step = 3
rainbow_until = 0.0

raw_data = {
    "ok": [0, 0, 0, 0, 0],
    "ax": 0.0, "ay": 0.0, "az": 0.0,
    "gx": 0.0, "gy": 0.0, "gz": 0.0,
    "kn": 0, "kc": 0, "a": 0, "b": 0, "c": 0,
}
imu_history: deque[tuple[float, float, float]] = deque(maxlen=15)
smoothed_steer = 0.0
last_knob_val: int | None = None
last_knob_click = 0
pending_knob_delta = 0
pending_knob_click = False
packet_count = 0
last_log_ts = 0.0

last_px_sent = None
last_mx_sent = None
last_redline_chirp = 0.0

# --- 15-SFX Multi-Note Buzzer Sequencer (runs on QRB2210) ---
SFX_BANK: dict[int, list[tuple[int, int, int]]] = {
    1:  [(494, 130, 140)],                                                        # COUNT_TICK
    2:  [(880, 110, 120), (1175, 240, 250)],                                      # COUNT_GO
    3:  [(523, 60, 70), (784, 60, 70), (1047, 85, 95), (1319, 170, 180)],         # TURBO_ON (Purple!)
    4:  [(659, 60, 75), (988, 120, 130)],                                         # READY DING
    5:  [(220, 85, 95)],                                                          # COOLDOWN_WAIT
    6:  [(640, 70, 75), (960, 85, 95), (640, 70, 75), (1180, 135, 145)],          # CYBER SIREN!
    7:  [(784, 50, 60), (1175, 95, 105)],                                         # NEAR_MISS
    8:  [(587, 55, 65), (880, 55, 65), (1175, 110, 120)],                         # BOOST_PAD
    9:  [(988, 55, 90), (988, 70, 80)],                                           # SHARP_TURN
    10: [(196, 85, 95), (123, 150, 160)],                                         # CRASH
    11: [(720, 25, 30)],                                                          # NAV / KNOB TICK
    12: [(740, 65, 75)],                                                          # FINAL_SEC
    13: [(523, 95, 110), (659, 95, 110), (784, 95, 110), (1047, 250, 260)],       # FINISH FANFARE
    14: [(440, 55, 60), (659, 55, 60), (880, 90, 95), (1319, 110, 120)],          # SHIELD_ON
    15: [(330, 50, 55), (660, 65, 70), (1320, 120, 130)],                         # SHIELD_SMASH
}

sfx_lock = threading.Lock()
sfx_queue: list[tuple[int, int, int]] = []
sfx_event = threading.Event()


def safe_notify(method: str, *args: int) -> None:
    with bridge_lock:
        try:
            Bridge.notify(method, *args)
        except Exception:
            pass


def play_melody(notes: list[tuple[int, int, int]]) -> None:
    with sfx_lock:
        sfx_queue.clear()
        sfx_queue.extend(notes)
    sfx_event.set()


def buzzer_worker() -> None:
    mcu_ready.wait()
    play_melody([(523, 80, 95), (784, 130, 145)])  # Boot chime
    while True:
        sfx_event.wait(timeout=0.2)
        sfx_event.clear()
        while True:
            with sfx_lock:
                if not sfx_queue:
                    break
                freq, dur, wait = sfx_queue.pop(0)
            safe_notify("bz", int(freq), int(dur))
            time.sleep(max(0.015, wait / 1000.0))


# --- QRB2210 Pixel & 8x13 Matrix Frame Builders ---
DIGITS_6X6 = {
    3: [" #### ", "     #", "  ### ", "     #", "     #", " #### "],
    2: [" #### ", "     #", "  ### ", " #    ", " #    ", " #####"],
    1: ["   #  ", "  ##  ", "   #  ", "   #  ", "   #  ", " #####"],
}
GO_6X12 = [
    " ####   ### ",
    "#      #   #",
    "#  ##  #   #",
    "#   #  #   #",
    "#   #  #   #",
    " ###    ### ",
]


def pack_rgb(r: int, g: int, b: int) -> int:
    return ((r & 0xFF) << 16) | ((g & 0xFF) << 8) | (b & 0xFF)


def current_display_mode() -> int:
    if not connected_sids:
        return 0  # Searching / Waiting -> Pulsing RED!
    if "calibrate" in client_modes.values():
        return 2  # Calibrating -> Cyan/Green/Pink steer bar!
    if game_phase == "COUNTDOWN":
        return 3  # F1 Starting Lights!
    if game_phase == "RACING":
        return 4  # RPM / Purple Turbo / Cyan Shield!
    return 1      # Connected & Ready to Play -> Glowing GREEN!


def build_pixel_ints(now: float, mode: int) -> tuple[tuple[int, ...], int]:
    if now < rainbow_until:
        palette = [
            (255, 0, 60), (255, 100, 0), (255, 220, 0), (0, 255, 60),
            (0, 240, 255), (0, 100, 255), (180, 0, 255), (255, 40, 200),
        ]
        step = int(now * 20) % 8
        return tuple(pack_rgb(*palette[(i + step) % 8]) for i in range(8)), 34

    cols = [0] * 8
    bright = 35

    if mode == 0:
        # NO CONNECTION / SEARCHING -> Smooth breathing RED across all 8 Pixels!
        wave = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(now * 3.8))
        bright = int(12 + 34 * wave)
        cols = [pack_rgb(255, 10, 15)] * 8
    elif mode == 1:
        # CONNECTED & READY TO PLAY -> Vibrant solid/gentle GREEN across all 8 Pixels!
        wave = 0.75 + 0.25 * (0.5 + 0.5 * math.sin(now * 2.4))
        bright = int(22 + 18 * wave)
        cols = [pack_rgb(0, 255, 55)] * 8
    elif mode == 2:
        # CALIBRATION GAUGE -> Cyan (Left), Green (Center), Pink (Right)
        pct = int(round(smoothed_steer * 100))
        if abs(pct) <= 10:
            cols[3] = pack_rgb(0, 255, 40)
            cols[4] = pack_rgb(0, 255, 40)
        else:
            idx = max(0, min(7, int((pct + 100) * 7 / 200)))
            cols[3] = pack_rgb(0, 35, 10)
            cols[4] = pack_rgb(0, 35, 10)
            cols[idx] = pack_rgb(0, 220, 255) if pct < 0 else pack_rgb(255, 30, 140)
    elif mode == 3:
        # F1 COUNTDOWN: 3->2 Red, 2->4 Red, 1->6 Yellow, 0(GO!)->8 Green
        bright = 46
        if countdown_step == 3:
            for i in range(2): cols[i] = pack_rgb(255, 0, 20)
        elif countdown_step == 2:
            for i in range(4): cols[i] = pack_rgb(255, 0, 20)
        elif countdown_step == 1:
            for i in range(6): cols[i] = pack_rgb(255, 190, 0)
        else:
            for i in range(8): cols[i] = pack_rgb(0, 255, 40)
    elif mode == 4:
        # RACING: Purple Turbo / Cyan Shield / F1 RPM Shift Bar
        if race_turbo:
            bright = 52
            w = int(now * 14) % 8
            for i in range(8):
                cols[i] = pack_rgb(240, 75, 255) if (i == w or i == (w + 4) % 8) else pack_rgb(165, 0, 255)
        elif race_shield:
            bright = 48
            p = int(now * 12) % 2
            for i in range(8):
                cols[i] = pack_rgb(180, 255, 255) if (i % 2 == p) else pack_rgb(0, 220, 255)
        else:
            flash = int(now * 12) % 2 == 0
            lit = (race_rpm * 8 + 50) // 100
            for i in range(8):
                if race_red and flash:
                    cols[i] = pack_rgb(255, 0, 40)
                elif i < lit:
                    if i < 4:   cols[i] = pack_rgb(0, 255, 30)
                    elif i < 6: cols[i] = pack_rgb(255, 200, 0)
                    else:       cols[i] = pack_rgb(255, 15, 30)

    return tuple(cols), bright


def build_matrix_words(now: float, mode: int) -> tuple[int, int, int, int]:
    grid = [[0] * 13 for _ in range(8)]

    if mode == 0:
        # Searching radar sweep dot across center row
        col = int((0.5 + 0.5 * math.sin(now * 3.0)) * 12)
        for r in range(3, 5):
            grid[r][col] = 1
            if col > 0: grid[r][col - 1] = 1
            if col < 12: grid[r][col + 1] = 1
    elif mode == 3:
        if countdown_step in DIGITS_6X6:
            for r, line in enumerate(DIGITS_6X6[countdown_step]):
                for c, ch in enumerate(line):
                    if ch == "#": grid[r + 1][c + 3] = 1
        else:
            for r, line in enumerate(GO_6X12):
                for c, ch in enumerate(line):
                    if ch == "#": grid[r + 1][c] = 1
    else:
        if mode == 4 and race_turbo:
            phase = int(now * 10) % 4
            for r in range(1, 7):
                dist = abs(r - 3)
                cL = 5 - dist - phase
                cR = 7 + dist + phase
                if 0 <= cL < 13: grid[r][cL] = 1
                if 0 <= cR < 13: grid[r][cR] = 1
        elif mode == 4 and race_shield:
            for c in range(13): grid[0][c] = grid[7][c] = 1
            for r in range(8):  grid[r][0] = grid[r][12] = 1
        else:
            grid[0][6] = grid[7][6] = 1

        pct = int(round(smoothed_steer * 100))
        col = max(0, min(12, int((pct + 100) * 12 / 200)))
        for r in range(1, 7):
            grid[r][col] = 1

        if raw_data.get("a"): grid[7][0] = grid[7][1] = 1
        if raw_data.get("b"): grid[0][5] = grid[0][6] = grid[0][7] = 1
        if raw_data.get("c"): grid[7][11] = grid[7][12] = 1

    words = [0, 0, 0, 0]
    for i in range(104):
        r, c = divmod(i, 13)
        if grid[r][c]:
            words[i // 32] |= 1 << (31 - (i % 32))

    def to_i32(u: int) -> int:
        return u - 0x100000000 if u >= 0x80000000 else u

    return (to_i32(words[0]), to_i32(words[1]), to_i32(words[2]), to_i32(words[3]))


def render_worker() -> None:
    global last_px_sent, last_mx_sent, last_redline_chirp
    mcu_ready.wait()
    while True:
        now = time.monotonic()
        with state_lock:
            mode = current_display_mode()
            px_cols, px_br = build_pixel_ints(now, mode)
            mx_words = build_matrix_words(now, mode)
            do_red_chirp = (mode == 4 and race_red and not race_turbo and not race_shield)

        px_sig = (px_cols, px_br)
        if px_sig != last_px_sent:
            last_px_sent = px_sig
            br_bits = (max(0, min(100, px_br)) & 0x7F) << 24
            packed = [br_bits | (c & 0xFFFFFF) for c in px_cols]
            safe_notify("px1", packed[0], packed[1], packed[2], packed[3])
            safe_notify("px2", packed[4], packed[5], packed[6], packed[7])

        if mx_words != last_mx_sent:
            last_mx_sent = mx_words
            safe_notify("mx", *mx_words)

        if do_red_chirp and (now - last_redline_chirp) > 0.9:
            last_redline_chirp = now
            with sfx_lock:
                if not sfx_queue:
                    sfx_queue.append((1047, 35, 40))
                    sfx_event.set()

        time.sleep(0.05)  # 20 Hz


# --- Arduino WebUI Brick (FastAPI + Socket.IO on Port 7000) ---
ui = WebUI()


def api_network_info() -> dict:
    ip = get_board_ip()
    return {
        "ip": ip,
        "hostname": "Arduino.local",
        "url": f"http://{ip}:7000",
        "clients": len(connected_sids),
    }


ui.expose_api("GET", "/api/network", api_network_info)


def on_ws_connect(sid: str) -> None:
    first = len(connected_sids) == 0
    with state_lock:
        connected_sids.add(sid)
        client_modes[sid] = "game"
    print(f"[WEBUI] Browser connected ({sid}) — total clients: {len(connected_sids)}", flush=True)
    if first:
        play_melody([(659, 65, 80), (988, 120, 130)])  # Connected & Ready chime!


def on_ws_disconnect(sid: str) -> None:
    global game_phase
    with state_lock:
        connected_sids.discard(sid)
        client_modes.pop(sid, None)
        if not connected_sids:
            game_phase = "TITLE"
    print(f"[WEBUI] Browser disconnected ({sid}) — remaining: {len(connected_sids)}", flush=True)


def capture_pose(pose: str) -> list[float]:
    if imu_history:
        n = len(imu_history)
        avg = [
            round(sum(p[0] for p in imu_history) / n, 4),
            round(sum(p[1] for p in imu_history) / n, 4),
            round(sum(p[2] for p in imu_history) / n, 4),
        ]
    else:
        avg = [raw_data["ax"], raw_data["ay"], raw_data["az"]]

    cal.data[pose] = avg
    if pose == "right":
        cal.data["calibrated"] = True
    cal.save()
    tones = {"center": (523, 120), "left": (659, 120), "right": (880, 200)}
    if pose in tones:
        f, d = tones[pose]
        play_melody([(f, d, d + 10)])
    print(f"[CAL] Captured {pose.upper()} = {avg}", flush=True)
    return avg


def on_ws_cmd(sid: str, msg: dict) -> None:
    global rainbow_until
    if not isinstance(msg, dict):
        return
    cmd = msg.get("cmd")
    if cmd == "mode":
        mode_name = msg.get("mode", "game")
        with state_lock:
            client_modes[sid] = mode_name
    elif cmd == "capture":
        pose = msg.get("pose")
        if pose in ("center", "left", "right"):
            capture_pose(pose)
    elif cmd == "settings":
        for key in ("deadzone", "smoothing", "invert_knob", "button_map"):
            if key in msg:
                cal.data[key] = msg[key]
        cal.save()
    elif cmd == "reset_cal":
        cal.data = dict(DEFAULT_CALIBRATION)
        cal.save()
        play_melody([(330, 140, 150)])
    elif cmd == "test_buzzer":
        play_melody([(784, 180, 190)])
    elif cmd == "test_pixels":
        with state_lock:
            rainbow_until = time.monotonic() + 1.2
    elif cmd == "sfx":
        sfx_id = int(msg.get("id", 0))
        if sfx_id in SFX_BANK:
            play_melody(SFX_BANK[sfx_id])


def on_ws_telemetry(sid: str, msg: dict) -> None:
    global game_phase, countdown_step, race_rpm, race_turbo, race_shield, race_red
    if not isinstance(msg, dict):
        return
    with state_lock:
        game_phase = str(msg.get("state", "TITLE"))
        if game_phase == "COUNTDOWN":
            countdown_step = max(0, min(3, int(msg.get("countdown", 3))))
        elif game_phase == "RACING":
            race_rpm = max(0, min(100, int(round(float(msg.get("rpmPct", 0)) * 100))))
            race_turbo = bool(msg.get("nosActive", False))
            race_shield = bool(msg.get("shieldActive", False))
            race_red = bool(msg.get("redline", False))


ui.on_connect(on_ws_connect)
ui.on_disconnect(on_ws_disconnect)
ui.on_message("cmd", on_ws_cmd)
ui.on_message("telemetry", on_ws_telemetry)


# --- STM32 Telemetry RPC (40 Hz) ---
def on_mcu_telemetry(json_payload: str) -> None:
    global smoothed_steer, last_knob_val, last_knob_click
    global pending_knob_delta, pending_knob_click, packet_count, last_log_ts

    packet_count += 1
    if not mcu_ready.is_set():
        mcu_ready.set()

    try:
        parsed = json.loads(json_payload)
    except Exception:
        return

    with state_lock:
        raw_data.update(parsed)
        ax = float(raw_data.get("ax", 0.0))
        ay = float(raw_data.get("ay", 0.0))
        az = float(raw_data.get("az", 0.0))
        imu_history.append((ax, ay, az))

        target_steer = cal.compute_steer(ax, ay, az)
        alpha = max(0.05, min(1.0, 1.0 - float(cal.data.get("smoothing", 0.35)) * 0.85))
        smoothed_steer += (target_steer - smoothed_steer) * alpha

        kn = int(raw_data.get("kn", 0))
        if last_knob_val is None:
            last_knob_val = kn
        delta = kn - last_knob_val
        last_knob_val = kn
        if cal.data.get("invert_knob", False):
            delta = -delta
        pending_knob_delta += delta

        kc = int(raw_data.get("kc", 0))
        if kc == 1 and last_knob_click == 0:
            pending_knob_click = True
        last_knob_click = kc

    now = time.monotonic()
    if (now - last_log_ts) > 4.0:
        last_log_ts = now
        print(f"[TURBO-Q STANDALONE] pkts={packet_count} | browsers={len(connected_sids)} | mode={current_display_mode()}", flush=True)


def broadcast_loop() -> None:
    global pending_knob_delta, pending_knob_click
    time.sleep(0.025)  # 40 Hz Socket.IO push
    if not connected_sids:
        with state_lock:
            pending_knob_delta = 0
            pending_knob_click = False
        return

    with state_lock:
        bmap = cal.data.get("button_map", DEFAULT_CALIBRATION["button_map"])
        ok = raw_data.get("ok", [0, 0, 0, 0, 0])
        payload = {
            "type": "state",
            "unoConnected": mcu_ready.is_set(),
            "unoIp": get_board_ip(),
            "modulesOk": {
                "movement": bool(ok[0]) if len(ok) > 0 else False,
                "buttons": bool(ok[1]) if len(ok) > 1 else False,
                "knob": bool(ok[2]) if len(ok) > 2 else False,
                "pixels": bool(ok[3]) if len(ok) > 3 else False,
                "buzzer": bool(ok[4]) if len(ok) > 4 else False,
            },
            "raw": dict(raw_data),
            "steer": round(smoothed_steer, 3),
            "knobDelta": pending_knob_delta,
            "knobClick": pending_knob_click,
            "btnA": bool(raw_data.get(bmap.get("btnA", "a"), 0)),
            "btnB": bool(raw_data.get(bmap.get("btnB", "b"), 0)),
            "btnC": bool(raw_data.get(bmap.get("btnC", "c"), 0)),
            "calibration": cal.data,
        }
        pending_knob_delta = 0
        pending_knob_click = False

    ui.send_message("state", payload)


Bridge.provide("telemetry", on_mcu_telemetry)
threading.Thread(target=buzzer_worker, daemon=True).start()
threading.Thread(target=render_worker, daemon=True).start()
print(f"[TURBO-Q STANDALONE] WebUI Ready on http://{get_board_ip()}:7000 !", flush=True)

App.run(user_loop=broadcast_loop)
