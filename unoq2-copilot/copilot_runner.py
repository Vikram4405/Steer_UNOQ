# SPDX-License-Identifier: MPL-2.0
"""
TURBO Q — UNO Q #2 Edge Impulse FOMO Obstacle Co-Pilot (copilot_runner.py)
==========================================================================
Runs an Edge Impulse Linux `.eim` Object Detection (FOMO) model on the Arduino
UNO Media Carrier MIPI-CSI camera, maps detected obstacles into lane + proximity,
streams a live annotated "Proof-of-AI" MJPEG view at http://<UNO_Q2_IP>:8081,
and sends low-latency UDP JSON alerts to UNO Q #1 (port 5006).

Usage:
  # Run with your trained Edge Impulse .eim model
  python3 copilot_runner.py --model ./model.eim --target-ip 192.168.1.19

  # Preview camera + ROI + UDP heartbeat without a model yet
  python3 copilot_runner.py --camera 0 --no-model
"""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import threading
import time

import cv2


def parse_roi(text: str) -> tuple[float, float, float, float]:
    parts = [float(p.strip()) for p in text.split(",")]
    if len(parts) != 4:
        raise ValueError("ROI must be 4 comma-separated floats: x1,y1,x2,y2")
    x1, y1, x2, y2 = parts
    if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
        raise ValueError("ROI values must satisfy 0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1")
    return x1, y1, x2, y2


def crop_roi(frame, roi: tuple[float, float, float, float]):
    h, w = frame.shape[:2]
    x1 = int(roi[0] * w)
    y1 = int(roi[1] * h)
    x2 = int(roi[2] * w)
    y2 = int(roi[3] * h)
    return frame[y1:y2, x1:x2], (x1, y1, x2, y2)


def analyze_detections(detections: list[dict], img_w: int, img_h: int) -> dict:
    """
    Convert FOMO bounding-box detections into lane occupancy, proximity,
    and a recommended safe lane.
    """
    lane_risk = {"left": 0.0, "center": 0.0, "right": 0.0}
    obstacles = []

    for det in detections:
        x = det["x"] + det["width"] * 0.5
        y = det["y"] + det["height"] * 0.5
        nx = x / max(1.0, img_w)
        ny = y / max(1.0, img_h)  # 0.0 = horizon (far), 1.0 = bottom (close)

        if nx < 0.333:
            lane = "left"
        elif nx < 0.666:
            lane = "center"
        else:
            lane = "right"

        if ny >= 0.66:
            proximity = "close"
            weight = 1.0
        elif ny >= 0.38:
            proximity = "mid"
            weight = 0.55
        else:
            proximity = "far"
            weight = 0.25

        conf = float(det.get("value", 0.0))
        risk = weight * conf
        lane_risk[lane] = max(lane_risk[lane], risk)

        obstacles.append({
            "label": det.get("label", "obstacle"),
            "conf": round(conf, 2),
            "lane": lane,
            "proximity": proximity,
            "nx": round(nx, 3),
            "ny": round(ny, 3),
        })

    # Choose safest lane
    max_risk = max(lane_risk.values())
    if max_risk < 0.25:
        safe_lane = "clear"
        alert = "clear"
    else:
        safe_lane = min(lane_risk, key=lambda k: lane_risk[k])
        if lane_risk["center"] >= 0.65:
            alert = "danger_center"
        elif any(o["proximity"] == "close" for o in obstacles):
            alert = "caution_close"
        else:
            alert = "obstacle_ahead"

    return {
        "alert": alert,
        "safeLane": safe_lane,
        "laneRisk": {k: round(v, 2) for k, v in lane_risk.items()},
        "count": len(obstacles),
        "obstacles": obstacles,
    }


class FrameStore:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.jpeg: bytes = b""
        self.latest_json: dict = {"alert": "starting", "count": 0}

    def set(self, frame, payload: dict) -> None:
        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        with self.lock:
            if ok:
                self.jpeg = buf.tobytes()
            self.latest_json = payload

    def get_jpeg(self) -> bytes:
        with self.lock:
            return self.jpeg

    def get_json(self) -> dict:
        with self.lock:
            return dict(self.latest_json)


def start_stream_server(store: FrameStore, port: int) -> None:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            if self.path == "/":
                html = (
                    b"<html><body style='margin:0;background:#0a0a12;color:#fff;font-family:sans-serif;text-align:center'>"
                    b"<h3 style='margin:8px;color:#00f0ff'>TURBO Q — Edge Impulse AI Co-Pilot (Live)</h3>"
                    b"<img src='/stream.mjpg' style='max-width:98vw;max-height:86vh;border:2px solid #b84dff;border-radius:8px'/>"
                    b"</body></html>"
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
                return

            if self.path.startswith("/api/status"):
                data = json.dumps(store.get_json()).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            if self.path.startswith("/stream.mjpg"):
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.end_headers()
                try:
                    while True:
                        jpg = store.get_jpeg()
                        if jpg:
                            self.wfile.write(
                                b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                + str(len(jpg)).encode()
                                + b"\r\n\r\n"
                                + jpg
                                + b"\r\n"
                            )
                        time.sleep(0.04)
                except (BrokenPipeError, ConnectionResetError):
                    return

            self.send_response(404)
            self.end_headers()

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"[STREAM] Live AI Proof-of-Vision: http://0.0.0.0:{port}/", flush=True)


def draw_overlay(frame, roi_rect, detections, analysis, latency_ms: float):
    x1, y1, x2, y2 = roi_rect
    roi_w = x2 - x1
    vis = frame.copy()

    # ROI box + lane thirds
    color_map = {
        "clear": (0, 255, 140),
        "obstacle_ahead": (0, 220, 255),
        "caution_close": (0, 165, 255),
        "danger_center": (60, 60, 255),
    }
    hud_color = color_map.get(analysis["alert"], (0, 240, 255))
    cv2.rectangle(vis, (x1, y1), (x2, y2), hud_color, 2)
    cv2.line(vis, (x1 + roi_w // 3, y1), (x1 + roi_w // 3, y2), (180, 180, 180), 1)
    cv2.line(vis, (x1 + (2 * roi_w) // 3, y1), (x1 + (2 * roi_w) // 3, y2), (180, 180, 180), 1)

    # FOMO centroid markers
    for det in detections:
        cx = int(x1 + det["x"] + det["width"] * 0.5)
        cy = int(y1 + det["y"] + det["height"] * 0.5)
        r = max(8, int(max(det["width"], det["height"]) * 0.6))
        cv2.circle(vis, (cx, cy), r, (255, 60, 220), 2)
        cv2.circle(vis, (cx, cy), 3, (255, 255, 255), -1)
        label = f"{det.get('label', 'obs')} {det.get('value', 0.0):.2f}"
        cv2.putText(vis, label, (cx - 24, max(18, cy - r - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)

    # Top HUD bar
    header = f"ALERT: {analysis['alert'].upper()} | SAFE: {analysis['safeLane'].upper()} | {latency_ms:.0f} ms"
    cv2.rectangle(vis, (0, 0), (vis.shape[1], 34), (10, 10, 18), -1)
    cv2.putText(vis, header, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.62, hud_color, 2)
    return vis


def main() -> None:
    parser = argparse.ArgumentParser(description="TURBO Q Edge Impulse FOMO Obstacle Co-Pilot")
    parser.add_argument("--model", default="./model.eim", help="Path to Edge Impulse Linux .eim model")
    parser.add_argument("--camera", default="0", help="Camera index (0) or device path (/dev/video0)")
    parser.add_argument("--roi", default="0.10,0.35,0.90,0.95", help="Normalized road ROI: x1,y1,x2,y2")
    parser.add_argument("--target-ip", default="192.168.1.19", help="UNO Q #1 IP address for UDP packets")
    parser.add_argument("--target-port", type=int, default=5006, help="UNO Q #1 UDP listener port")
    parser.add_argument("--min-conf", type=float, default=0.55, help="Minimum detection confidence")
    parser.add_argument("--port", type=int, default=8081, help="MJPEG Proof-of-AI stream port")
    parser.add_argument("--no-model", action="store_true", help="Run camera/HUD preview without loading .eim")
    args = parser.parse_args()

    roi = parse_roi(args.roi)
    udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    store = FrameStore()
    start_stream_server(store, args.port)

    source = int(args.camera) if str(args.camera).isdigit() else args.camera
    cap = cv2.VideoCapture(source, cv2.CAP_V4L2)
    if not cap.isOpened():
        cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open camera {args.camera}. Check /dev/video* and Media Carrier overlay.")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    runner = None
    model_w, model_h = 96, 96
    if not args.no_model:
        from edge_impulse_linux.image import ImageImpulseRunner

        runner = ImageImpulseRunner(args.model)
        model_info = runner.init()
        mp = model_info["model_parameters"]
        model_w = int(mp["image_input_width"])
        model_h = int(mp["image_input_height"])
        print(
            f"[EI] Loaded {model_info['project']['owner']} / {model_info['project']['name']} "
            f"({model_w}x{model_h})",
            flush=True,
        )

    last_log = 0.0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                time.sleep(0.03)
                continue

            roi_img, roi_rect = crop_roi(frame, roi)
            roi_h, roi_w = roi_img.shape[:2]

            detections = []
            latency_ms = 0.0
            if runner is not None:
                t0 = time.monotonic()
                resized = cv2.resize(roi_img, (model_w, model_h))
                rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
                features = rgb.flatten().tolist()
                res = runner.classify(features)
                latency_ms = (time.monotonic() - t0) * 1000.0

                sx = roi_w / float(model_w)
                sy = roi_h / float(model_h)
                for bb in res.get("result", {}).get("bounding_boxes", []):
                    if float(bb.get("value", 0.0)) >= args.min_conf:
                        detections.append({
                            "label": bb.get("label", "obstacle"),
                            "value": float(bb.get("value", 0.0)),
                            "x": float(bb["x"]) * sx,
                            "y": float(bb["y"]) * sy,
                            "width": float(bb["width"]) * sx,
                            "height": float(bb["height"]) * sy,
                        })

            analysis = analyze_detections(detections, roi_w, roi_h)
            payload = {
                "type": "copilot",
                "ts": round(time.time(), 3),
                "latencyMs": round(latency_ms, 1),
                **analysis,
            }

            try:
                udp_sock.sendto(json.dumps(payload).encode("utf-8"), (args.target_ip, args.target_port))
            except OSError:
                pass

            vis = draw_overlay(frame, roi_rect, detections, analysis, latency_ms)
            store.set(vis, payload)

            now = time.monotonic()
            if (now - last_log) > 2.0:
                last_log = now
                print(
                    f"[COPILOT] alert={analysis['alert']} safe={analysis['safeLane']} "
                    f"objs={analysis['count']} latency={latency_ms:.1f}ms",
                    flush=True,
                )
    except KeyboardInterrupt:
        print("\n[COPILOT] Stopped.", flush=True)
    finally:
        cap.release()
        if runner is not None:
            runner.stop()


if __name__ == "__main__":
    main()
