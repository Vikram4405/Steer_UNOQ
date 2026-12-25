#!/usr/bin/env python3
"""
TURBO Q — Laptop Bridge, Calibration Engine & Local Web Server
===============================================================
- Game URL:        http://localhost:8000
- Calibration URL: http://localhost:8000/calibrate.html
- WebSocket Port:  ws://localhost:8765
- UDP Receiver:    0.0.0.0:8889 (pairs automatically with UNO Q on Wi-Fi)
"""

import asyncio
from collections import deque
from functools import partial
import http.server
import json
from pathlib import Path
import socket
import threading
import time
import websockets

ROOT_DIR = Path(__file__).resolve().parent
WEB_DIR = ROOT_DIR / "web-game"
CAL_FILE = ROOT_DIR / "calibration.json"

HTTP_PORT = 8000
WS_PORT = 8765
LOCAL_UDP_PORT = 8889
UNO_UDP_PORT = 8888
DEFAULT_UNO_IP = "192.168.1.19"

DEFAULT_CALIBRATION = {
    "calibrated": False,
    "center": [0.0, 0.0, 1.0],
    "left": [-0.55, 0.0, 0.83],
    "right": [0.55, 0.0, 0.83],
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

    def load(self):
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                self.data.update(loaded)
                print(f"[CAL] Loaded saved calibration from {self.path.name} (calibrated={self.data.get('calibrated')})", flush=True)
            except Exception as exc:
                print(f"[CAL] Warning: failed to read {self.path}: {exc}", flush=True)

    def save(self):
        self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")

    def compute_raw_steer(self, ax: float, ay: float, az: float) -> float:
        c = self.data["center"]
        l = self.data["left"]
        r = self.data["right"]

        axis = [r[0] - l[0], r[1] - l[1], r[2] - l[2]]
        axis_norm_sq = axis[0] ** 2 + axis[1] ** 2 + axis[2] ** 2
        if axis_norm_sq < 1e-5:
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


class BridgeState:
    def __init__(self):
        self.cal = CalibrationStore(CAL_FILE)
        self.uno_ip = self._discover_uno_ip()
        self.uno_port = UNO_UDP_PORT
        self.last_rx_time = 0.0
        self.rx_count = 0
        self.raw = {
            "ok": [0, 0, 0, 0, 0],
            "ax": 0.0, "ay": 0.0, "az": 0.0,
            "gx": 0.0, "gy": 0.0, "gz": 0.0,
            "kn": 0, "kc": 0,
            "a": 0, "b": 0, "c": 0,
        }
        self.imu_history = deque(maxlen=15)
        self.smoothed_steer = 0.0
        self.last_knob_val = None
        self.last_knob_click = 0
        self.pending_knob_delta = 0
        self.pending_knob_click = False
        self.in_race = False
        self.ws_clients = set()
        self.udp_transport = None

    def _discover_uno_ip(self) -> str:
        try:
            ip = socket.gethostbyname("Arduino.local")
            if ip and not ip.startswith("127."):
                return ip
        except Exception:
            pass
        return DEFAULT_UNO_IP

    @property
    def uno_connected(self) -> bool:
        return (time.monotonic() - self.last_rx_time) < 2.5

    def send_udp(self, msg: str):
        if self.udp_transport and self.uno_ip:
            data = msg.encode("utf-8")
            try:
                self.udp_transport.sendto(data, (self.uno_ip, self.uno_port))
                if self.uno_port != UNO_UDP_PORT:
                    self.udp_transport.sendto(data, (self.uno_ip, UNO_UDP_PORT))
            except Exception:
                pass

    def on_udp_packet(self, payload: dict, sender_addr: tuple[str, int]):
        was_connected = self.uno_connected
        self.uno_ip = sender_addr[0]
        self.uno_port = sender_addr[1]
        self.last_rx_time = time.monotonic()
        self.rx_count += 1
        if not was_connected:
            print(f"[UNO Q] Connected! Receiving live Modulino stream from {sender_addr[0]}:{sender_addr[1]}", flush=True)

        self.raw.update(payload)

        ax = float(self.raw.get("ax", 0.0))
        ay = float(self.raw.get("ay", 0.0))
        az = float(self.raw.get("az", 0.0))
        self.imu_history.append((ax, ay, az))

        target_steer = self.cal.compute_raw_steer(ax, ay, az)
        alpha = max(0.05, min(1.0, 1.0 - float(self.cal.data.get("smoothing", 0.35)) * 0.85))
        self.smoothed_steer += (target_steer - self.smoothed_steer) * alpha

        kn = int(self.raw.get("kn", 0))
        if self.last_knob_val is None:
            self.last_knob_val = kn
        delta = kn - self.last_knob_val
        self.last_knob_val = kn
        if self.cal.data.get("invert_knob", False):
            delta = -delta
        self.pending_knob_delta += delta

        kc = int(self.raw.get("kc", 0))
        if kc == 1 and self.last_knob_click == 0:
            self.pending_knob_click = True
        self.last_knob_click = kc

        if not self.in_race:
            pct = int(round(self.smoothed_steer * 100))
            self.send_udp(f"CAL:{pct}")

    def capture_pose(self, pose: str) -> list[float]:
        if self.imu_history:
            n = len(self.imu_history)
            avg = [
                round(sum(p[0] for p in self.imu_history) / n, 4),
                round(sum(p[1] for p in self.imu_history) / n, 4),
                round(sum(p[2] for p in self.imu_history) / n, 4),
            ]
        else:
            avg = [self.raw["ax"], self.raw["ay"], self.raw["az"]]

        self.cal.data[pose] = avg
        if pose == "right":
            self.cal.data["calibrated"] = True
        self.cal.save()

        tones = {"center": "TONE:523:120", "left": "TONE:659:120", "right": "TONE:880:200"}
        if pose in tones:
            self.send_udp(tones[pose])
        return avg


class UnoUdpProtocol(asyncio.DatagramProtocol):
    def __init__(self, state: BridgeState):
        self.state = state

    def connection_made(self, transport):
        self.state.udp_transport = transport
        print(f"[UDP] Listening on 0.0.0.0:{LOCAL_UDP_PORT} (UNO Q target {self.state.uno_ip}:{UNO_UDP_PORT})", flush=True)

    def datagram_received(self, data: bytes, addr):
        try:
            payload = json.loads(data.decode("utf-8", errors="ignore"))
            if isinstance(payload, dict):
                self.state.on_udp_packet(payload, addr)
        except Exception:
            pass


async def ws_handler(websocket, state: BridgeState):
    state.ws_clients.add(websocket)
    try:
        async for raw_msg in websocket:
            try:
                msg = json.loads(raw_msg)
            except Exception:
                continue

            cmd = msg.get("cmd")
            if cmd == "capture":
                pose = msg.get("pose")
                if pose in ("center", "left", "right"):
                    vec = state.capture_pose(pose)
                    print(f"[CAL] Captured {pose.upper()} = {vec}", flush=True)
            elif cmd == "settings":
                for key in ("deadzone", "smoothing", "invert_knob", "button_map"):
                    if key in msg:
                        state.cal.data[key] = msg[key]
                state.cal.save()
            elif cmd == "reset_cal":
                state.cal.data = dict(DEFAULT_CALIBRATION)
                state.cal.save()
                state.send_udp("TONE:330:140")
            elif cmd == "test_buzzer":
                state.send_udp("TONE:784:180")
            elif cmd == "test_pixels":
                state.send_udp("RAINBOW")
            elif cmd == "sfx":
                sfx_id = int(msg.get("id", 0))
                if sfx_id > 0:
                    state.send_udp(f"SFX:{sfx_id}")

            elif "state" in msg and "rpmPct" in msg:
                game_state = msg.get("state")
                state.in_race = game_state in ("COUNTDOWN", "RACING")
                if game_state == "COUNTDOWN":
                    c_step = int(msg.get("countdown", 3))
                    state.send_udp(f"COUNT:{max(0, min(3, c_step))}")
                elif game_state == "RACING":
                    rpm = int(round(float(msg.get("rpmPct", 0)) * 100))
                    nos = 1 if msg.get("nosActive") else 0
                    red = 1 if msg.get("redline") else 0
                    st = int(round(state.smoothed_steer * 100))
                    shd = 1 if msg.get("shieldActive") else 0
                    state.send_udp(f"RPM:{rpm}:{nos}:{red}:{st}:{shd}")
    finally:
        state.ws_clients.discard(websocket)
        if not state.ws_clients:
            state.in_race = False


async def broadcast_loop(state: BridgeState):
    while True:
        await asyncio.sleep(0.025)
        if not state.ws_clients:
            state.pending_knob_delta = 0
            state.pending_knob_click = False
            continue

        bmap = state.cal.data.get("button_map", DEFAULT_CALIBRATION["button_map"])
        ok = state.raw.get("ok", [0, 0, 0, 0, 0])

        packet = json.dumps({
            "type": "state",
            "unoConnected": state.uno_connected,
            "unoIp": state.uno_ip,
            "modulesOk": {
                "movement": bool(ok[0]) if len(ok) > 0 else False,
                "buttons": bool(ok[1]) if len(ok) > 1 else False,
                "knob": bool(ok[2]) if len(ok) > 2 else False,
                "pixels": bool(ok[3]) if len(ok) > 3 else False,
                "buzzer": bool(ok[4]) if len(ok) > 4 else False,
            },
            "raw": state.raw,
            "steer": round(state.smoothed_steer, 3),
            "knobDelta": state.pending_knob_delta,
            "knobClick": state.pending_knob_click,
            "btnA": bool(state.raw.get(bmap.get("btnA", "a"), 0)),
            "btnB": bool(state.raw.get(bmap.get("btnB", "b"), 0)),
            "btnC": bool(state.raw.get(bmap.get("btnC", "c"), 0)),
            "calibration": state.cal.data,
        })
        state.pending_knob_delta = 0
        state.pending_knob_click = False

        websockets.broadcast(state.ws_clients, packet)


async def ping_uno_loop(state: BridgeState):
    while True:
        if not state.uno_connected:
            ip = await asyncio.to_thread(state._discover_uno_ip)
            state.uno_ip = ip
        state.send_udp(f"PING:{LOCAL_UDP_PORT}")
        await asyncio.sleep(1.5)


def start_http_server():
    class NoCacheHandler(http.server.SimpleHTTPRequestHandler):
        def end_headers(self):
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
            super().end_headers()

        def log_message(self, fmt, *args):
            pass

    class ReusableHTTPServer(http.server.ThreadingHTTPServer):
        allow_reuse_address = True

    handler = partial(NoCacheHandler, directory=str(WEB_DIR))
    httpd = ReusableHTTPServer(("0.0.0.0", HTTP_PORT), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    print(f"[WEB] TURBO Q Game:   http://localhost:{HTTP_PORT}/", flush=True)
    print(f"[WEB] Calibration UI: http://localhost:{HTTP_PORT}/calibrate.html", flush=True)


async def main():
    start_http_server()
    state = BridgeState()

    loop = asyncio.get_running_loop()
    await loop.create_datagram_endpoint(
        lambda: UnoUdpProtocol(state),
        local_addr=("0.0.0.0", LOCAL_UDP_PORT),
    )

    async with websockets.serve(lambda ws: ws_handler(ws, state), "0.0.0.0", WS_PORT):
        print(f"[WS]  WebSocket ready on ws://localhost:{WS_PORT}", flush=True)
        await asyncio.gather(
            broadcast_loop(state),
            ping_uno_loop(state),
        )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nShutting down TURBO Q bridge.", flush=True)
