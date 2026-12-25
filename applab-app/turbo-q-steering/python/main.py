# SPDX-License-Identifier: MPL-2.0
"""
TURBO Q v3 — Qualcomm Dragonwing QRB2210 Engine (python/main.py)
Runs ALL LED animations, 8x13 Matrix rendering, 15-SFX Buzzer Melody Sequencer,
and 40 Hz Wi-Fi UDP networking on the Quad-Core 2.0 GHz Linux MPU.
Sends only tiny, thread-safe integer RPCs (px, mx, bz) to the STM32 I/O driver!
"""

import json
import socket
import threading
import time
from arduino.app_utils import App, Bridge

LAPTOP_DEFAULT_IP = "192.168.1.5"
LAPTOP_UDP_PORT = 8889
LOCAL_BIND_PORT = 8888

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    sock.bind(("0.0.0.0", LOCAL_BIND_PORT))
except OSError:
    sock.bind(("0.0.0.0", 0))
sock.setblocking(False)

laptop_addr = (LAPTOP_DEFAULT_IP, LAPTOP_UDP_PORT)
laptop_locked = False
last_broadcast_ts = 0.0
last_log_ts = 0.0
packet_count = 0

bridge_lock = threading.Lock()
state_lock = threading.Lock()
mcu_ready = threading.Event()

display_mode = 0     # 0=raw, 1=cal steer, 2=race, 3=countdown
cal_steer = 0        # -100..+100
raw_ax = 0.0
race_rpm = 0         # 0..100
race_turbo = False   # 3s Purple Turbo Power Mode
race_shield = False  # 2.5s Cyan Neon Shield Mode
race_red = False
countdown_step = 3   # 3, 2, 1, 0(GO!)
btn_state = (False, False, False)
rainbow_until = 0.0

last_px_sent = None
last_mx_sent = None
last_redline_chirp = 0.0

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
    play_melody([(523, 85, 100), (784, 135, 150)])  # Boot chime once STM32 is live!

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


def build_pixel_ints(now: float) -> tuple[tuple[int, ...], int]:
    if now < rainbow_until:
        palette = [
            (255, 0, 60), (255, 100, 0), (255, 220, 0), (0, 255, 60),
            (0, 240, 255), (0, 100, 255), (180, 0, 255), (255, 40, 200),
        ]
        step = int(now * 20) % 8
        cols = tuple(pack_rgb(*palette[(i + step) % 8]) for i in range(8))
        return cols, 32

    cols = [0] * 8
    bright = 35

    if display_mode == 3:
        bright = 45
        if countdown_step == 3:
            for i in range(2): cols[i] = pack_rgb(255, 0, 20)
        elif countdown_step == 2:
            for i in range(4): cols[i] = pack_rgb(255, 0, 20)
        elif countdown_step == 1:
            for i in range(6): cols[i] = pack_rgb(255, 190, 0)
        else:
            for i in range(8): cols[i] = pack_rgb(0, 255, 40)
    elif display_mode == 2:
        if race_turbo:
            bright = 52
            wave = int(now * 14) % 8
            for i in range(8):
                cols[i] = pack_rgb(240, 75, 255) if (i == wave or i == (wave + 4) % 8) else pack_rgb(165, 0, 255)
        elif race_shield:
            bright = 48
            pulse = int(now * 12) % 2
            for i in range(8):
                cols[i] = pack_rgb(180, 255, 255) if (i % 2 == pulse) else pack_rgb(0, 220, 255)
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
    else:
        pct = cal_steer if display_mode == 1 else max(-100, min(100, int(raw_ax * 100)))
        if abs(pct) <= 10:
            cols[3] = pack_rgb(0, 255, 40)
            cols[4] = pack_rgb(0, 255, 40)
        else:
            idx = max(0, min(7, int((pct + 100) * 7 / 200)))
            cols[3] = pack_rgb(0, 35, 10)
            cols[4] = pack_rgb(0, 35, 10)
            cols[idx] = pack_rgb(0, 220, 255) if pct < 0 else pack_rgb(255, 30, 140)

    return tuple(cols), bright


def build_matrix_words(now: float) -> tuple[int, int, int, int]:
    """Pack 8x13 (104 bits) into 4 signed 32-bit integers on QRB2210."""
    grid = [[0] * 13 for _ in range(8)]

    if display_mode == 3:
        if countdown_step in DIGITS_6X6:
            for r, line in enumerate(DIGITS_6X6[countdown_step]):
                for c, ch in enumerate(line):
                    if ch == "#": grid[r + 1][c + 3] = 1
        else:
            for r, line in enumerate(GO_6X12):
                for c, ch in enumerate(line):
                    if ch == "#": grid[r + 1][c] = 1
    else:
        if display_mode == 2 and race_turbo:
            phase = int(now * 10) % 4
            for r in range(1, 7):
                dist = abs(r - 3)
                cL = 5 - dist - phase
                cR = 7 + dist + phase
                if 0 <= cL < 13: grid[r][cL] = 1
                if 0 <= cR < 13: grid[r][cR] = 1
        elif display_mode == 2 and race_shield:
            for c in range(13): grid[0][c] = grid[7][c] = 1
            for r in range(8):  grid[r][0] = grid[r][12] = 1
        else:
            grid[0][6] = grid[7][6] = 1

        pct = cal_steer if display_mode >= 1 else max(-100, min(100, int(raw_ax * 100)))
        col = max(0, min(12, int((pct + 100) * 12 / 200)))
        for r in range(1, 7):
            grid[r][col] = 1

        bA, bB, bC = btn_state
        if bA: grid[7][0] = grid[7][1] = 1
        if bB: grid[0][5] = grid[0][6] = grid[0][7] = 1
        if bC: grid[7][11] = grid[7][12] = 1

    words = [0, 0, 0, 0]
    for i in range(104):
        r, c = divmod(i, 13)
        if grid[r][c]:
            words[i // 32] |= 1 << (31 - (i % 32))

    # Convert to signed 32-bit int for C++ `int` RPC compatibility
    def to_i32(u: int) -> int:
        return u - 0x100000000 if u >= 0x80000000 else u

    return (to_i32(words[0]), to_i32(words[1]), to_i32(words[2]), to_i32(words[3]))


def render_worker() -> None:
    global last_px_sent, last_mx_sent, last_redline_chirp
    mcu_ready.wait()  # Never send RPCs until STM32 is booted & streaming!

    while True:
        now = time.monotonic()
        with state_lock:
            px_cols, px_br = build_pixel_ints(now)
            mx_words = build_matrix_words(now)
            do_red_chirp = (display_mode == 2 and race_red and not race_turbo and not race_shield)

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

        time.sleep(0.05)  # 20 Hz crisp LED/Matrix updates


def on_telemetry(json_payload: str) -> None:
    global last_broadcast_ts, last_log_ts, packet_count, raw_ax, btn_state
    packet_count += 1
    if not mcu_ready.is_set():
        mcu_ready.set()

    data = json_payload.encode("utf-8")
    try:
        parsed = json.loads(json_payload)
        with state_lock:
            raw_ax = float(parsed.get("ax", 0.0))
            btn_state = (bool(parsed.get("a", 0)), bool(parsed.get("b", 0)), bool(parsed.get("c", 0)))
    except Exception:
        pass

    try:
        sock.sendto(data, laptop_addr)
    except OSError:
        pass

    now = time.monotonic()
    if not laptop_locked and (now - last_broadcast_ts) > 0.4:
        last_broadcast_ts = now
        try:
            sock.sendto(data, ("255.255.255.255", LAPTOP_UDP_PORT))
        except OSError:
            pass

    if (now - last_log_ts) > 3.0:
        last_log_ts = now
        status = "PAIRED" if laptop_locked else "SEARCHING"
        print(f"[TURBO-Q v3 QRB] pkts={packet_count} | {laptop_addr[0]}:{laptop_addr[1]} ({status})", flush=True)


Bridge.provide("telemetry", on_telemetry)
threading.Thread(target=buzzer_worker, daemon=True).start()
threading.Thread(target=render_worker, daemon=True).start()
print(f"[TURBO-Q v3 QRB] Quad-Core MPU Engine running! Waiting for STM32...", flush=True)


def udp_poll_loop() -> None:
    global laptop_addr, laptop_locked, display_mode, cal_steer, countdown_step
    global race_rpm, race_turbo, race_shield, race_red, rainbow_until

    while True:
        try:
            raw, addr = sock.recvfrom(512)
        except (BlockingIOError, OSError):
            break

        msg = raw.decode("utf-8", errors="ignore").strip()
        if addr[0] and not addr[0].startswith("127."):
            if not laptop_locked:
                print(f"[TURBO-Q v3 QRB] Paired with laptop {addr[0]}:{addr[1]}!", flush=True)
            laptop_locked = True
            laptop_addr = (addr[0], LAPTOP_UDP_PORT)

        if msg.startswith("PING:"):
            try:
                laptop_addr = (addr[0], int(msg.split(":", 1)[1]))
            except ValueError:
                pass
        elif msg.startswith("CAL:"):
            try:
                val = int(msg.split(":", 1)[1])
                with state_lock:
                    display_mode = 1
                    cal_steer = max(-100, min(100, val))
            except ValueError:
                pass
        elif msg.startswith("COUNT:"):
            try:
                step = int(msg.split(":", 1)[1])
                with state_lock:
                    display_mode = 3
                    countdown_step = max(0, min(3, step))
            except ValueError:
                pass
        elif msg.startswith("RPM:"):
            parts = msg.split(":")
            if len(parts) >= 5:
                try:
                    rpm = int(parts[1])
                    turbo = int(parts[2]) != 0
                    red = int(parts[3]) != 0
                    st = int(parts[4])
                    shield = int(parts[5]) != 0 if len(parts) >= 6 else False
                    with state_lock:
                        display_mode = 2
                        race_rpm = max(0, min(100, rpm))
                        race_turbo = turbo
                        race_red = red
                        cal_steer = max(-100, min(100, st))
                        race_shield = shield
                except ValueError:
                    pass
        elif msg.startswith("SFX:"):
            try:
                sfx_id = int(msg.split(":", 1)[1])
                if sfx_id in SFX_BANK:
                    play_melody(SFX_BANK[sfx_id])
            except ValueError:
                pass
        elif msg.startswith("TONE:"):
            parts = msg.split(":")
            if len(parts) >= 3:
                try:
                    f, d = int(parts[1]), int(parts[2])
                    play_melody([(f, d, d + 10)])
                except ValueError:
                    pass
        elif msg.startswith("RAINBOW"):
            with state_lock:
                rainbow_until = time.monotonic() + 1.2

    time.sleep(0.01)


App.run(user_loop=udp_poll_loop)
