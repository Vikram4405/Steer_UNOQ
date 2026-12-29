# SPDX-License-Identifier: MPL-2.0
"""
TURBO Q — UNO Q #2 Camera Capture & Alignment Tool (capture_dataset.py)
=======================================================================
Captures cropped road-region frames from the Arduino UNO Media Carrier camera
(V4L2 /dev/video*) so you can upload them straight to Edge Impulse Studio to
train an Object Detection (FOMO) obstacle model.

Also serves a live MJPEG preview at http://<UNO_Q2_IP>:8081 so you can aim the
camera at the TURBO Q game screen from any browser on the same Wi-Fi.

Usage:
  # Aim camera + auto-capture 2 frames/sec of the road region into ./dataset
  python3 capture_dataset.py --camera 0 --auto-fps 2

  # Custom normalized road ROI (x1,y1,x2,y2 in 0.0..1.0)
  python3 capture_dataset.py --camera 0 --roi 0.12,0.35,0.88,0.92 --auto-fps 1.5

  # Preview only (no saving) while positioning the camera
  python3 capture_dataset.py --camera 0 --preview-only
"""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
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


class FrameStore:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.jpeg: bytes = b""

    def set(self, frame) -> None:
        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        if ok:
            with self.lock:
                self.jpeg = buf.tobytes()

    def get(self) -> bytes:
        with self.lock:
            return self.jpeg


def start_mjpeg_server(store: FrameStore, port: int) -> None:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            if self.path == "/":
                html = (
                    b"<html><body style='margin:0;background:#111;color:#fff;font-family:sans-serif;text-align:center'>"
                    b"<h3 style='margin:8px'>TURBO Q Camera Alignment Preview</h3>"
                    b"<img src='/stream.mjpg' style='max-width:98vw;max-height:88vh;border:2px solid #00f0ff'/>"
                    b"</body></html>"
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
                return

            if self.path.startswith("/stream.mjpg"):
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.end_headers()
                try:
                    while True:
                        jpg = store.get()
                        if jpg:
                            self.wfile.write(
                                b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                + str(len(jpg)).encode()
                                + b"\r\n\r\n"
                                + jpg
                                + b"\r\n"
                            )
                        time.sleep(0.05)
                except (BrokenPipeError, ConnectionResetError):
                    return

            self.send_response(404)
            self.end_headers()

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"[PREVIEW] Live alignment stream: http://0.0.0.0:{port}/", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Capture road ROI frames for Edge Impulse FOMO")
    parser.add_argument("--camera", default="0", help="Camera index (0) or device path (/dev/video0)")
    parser.add_argument("--width", type=int, default=640, help="Capture width")
    parser.add_argument("--height", type=int, default=480, help="Capture height")
    parser.add_argument("--roi", default="0.10,0.35,0.90,0.95", help="Normalized road ROI: x1,y1,x2,y2")
    parser.add_argument("--out", default="dataset/images", help="Output folder for captured frames")
    parser.add_argument("--auto-fps", type=float, default=1.0, help="Frames/sec to save automatically (0 = off)")
    parser.add_argument("--max-images", type=int, default=250, help="Stop saving after N images")
    parser.add_argument("--port", type=int, default=8081, help="MJPEG preview port")
    parser.add_argument("--preview-only", action="store_true", help="Only stream alignment preview, do not save")
    args = parser.parse_args()

    roi = parse_roi(args.roi)
    out_dir = Path(args.out)
    if not args.preview_only:
        out_dir.mkdir(parents=True, exist_ok=True)

    source = int(args.camera) if str(args.camera).isdigit() else args.camera
    cap = cv2.VideoCapture(source, cv2.CAP_V4L2)
    if not cap.isOpened():
        cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open camera {args.camera}. Check /dev/video* and Media Carrier overlay.")

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)

    store = FrameStore()
    start_mjpeg_server(store, args.port)

    saved = 0
    interval = (1.0 / args.auto_fps) if args.auto_fps > 0 else 0.0
    last_save = 0.0

    print(f"[CAPTURE] ROI={roi} | preview_only={args.preview_only} | out={out_dir}", flush=True)
    print("[CAPTURE] Press Ctrl+C to stop.", flush=True)

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                time.sleep(0.05)
                continue

            roi_img, (x1, y1, x2, y2) = crop_roi(frame, roi)
            now = time.monotonic()

            if not args.preview_only and interval > 0 and saved < args.max_images:
                if (now - last_save) >= interval:
                    fname = out_dir / f"road_{int(time.time() * 1000)}_{saved:04d}.jpg"
                    cv2.imwrite(str(fname), roi_img, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
                    saved += 1
                    last_save = now
                    print(f"[SAVED] {saved}/{args.max_images} -> {fname.name}", flush=True)

            # Draw alignment overlay on preview stream
            vis = frame.copy()
            cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 240, 255), 2)
            # Draw lane thirds inside the ROI
            roi_w = x2 - x1
            cv2.line(vis, (x1 + roi_w // 3, y1), (x1 + roi_w // 3, y2), (0, 240, 255), 1)
            cv2.line(vis, (x1 + (2 * roi_w) // 3, y1), (x1 + (2 * roi_w) // 3, y2), (0, 240, 255), 1)
            status = "PREVIEW ONLY" if args.preview_only else f"SAVED: {saved}/{args.max_images}"
            cv2.putText(vis, status, (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 140), 2)
            store.set(vis)
    except KeyboardInterrupt:
        print("\n[CAPTURE] Stopped.", flush=True)
    finally:
        cap.release()


if __name__ == "__main__":
    main()
