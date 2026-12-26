# TURBO Q — Arduino UNO Q Dual-Brain Steering Wheel & Arcade Racer

An interactive,  OutRun-style neon arcade racing game controlled by an **Arduino UNO Q** steering wheel with **5 daisy-chained Qwiic Modulinos** — engineered to offload animations, matrix rendering, and audio sequencing to the **Qualcomm Dragonwing QRB2210** Linux MPU while keeping the **STM32U585** MCU as a deterministic 40 Hz hardware I/O driver.

---

## Hardware Architecture (UNO Q #1 — Steering Wheel)

All 5 Modulinos are daisy-chained directly on the UNO Q's 3.3 V Qwiic (`Wire1`) port:

| Module | I2C Address | Role |
| :--- | :--- | :--- |
| **Modulino Movement** | `0x6A` | 6-axis IMU tilt steering (with 3D gravity-vector Left/Center/Right calibration) |
| **Modulino Buttons** | `0x7C` | **Btn A**: 2.5s Neon Shield (6s CD) / Menu `←` • **Btn B**: 3s Purple Turbo (5s CD) / Menu `ENTER` • **Btn C**: Cyber Siren / Menu `→` |
| **Modulino Knob** | `0x74` | Endless 360° F1 Engine Power Dial (`50% ECO → 100% SPORT → 120% OVERDRIVE`) + Click |
| **Modulino Pixels** | `0x6C` | F1 `3-2-1-GO!` Countdown lights, live RPM shift bar, pulsing Purple Turbo wave & Cyan Shield shimmer |
| **Modulino Buzzer** | `0x3C` | 15-SFX non-blocking arcade melody sequencer driven by the QRB2210 |
| **Onboard 8×13 LED Matrix** | Built-in | Countdown digits (`3 / 2 / 1 / GO`), live steering gauge, Turbo chevrons & Shield border |

### Dual-Brain Split
* **STM32U585 MCU (`applab-app/turbo-q-steering/sketch/sketch.ino`)**: Ultra-lean (~4 KB) deterministic 40 Hz Qwiic I2C driver exposing compact integer-only RPCs (`px1`, `px2`, `mx`, `bz`) via `Arduino_RouterBridge`.
* **Qualcomm QRB2210 Linux MPU (`applab-app/turbo-q-steering/python/main.py`)**: Runs LED Pixel animations, 8×13 Matrix bitmap packing, the 15-SFX multi-note Buzzer sequencer thread, and 40 Hz Wi-Fi UDP streaming.

---

## Quick Start

### 1. Deploy Standalone App to Arduino UNO Q (Zero Laptop Scripts Needed!)
1. Open **Arduino App Lab** and connect to your UNO Q.
2. Click **`+` (Create new App)** → **Import or install App** → select [`turbo-q-steering-v2.zip`](turbo-q-steering-v2.zip).
3. Click **Run** (or set it as the board's default startup app so it launches automatically on boot!).
4. Open **`http://Arduino.local:7000`** (or **`http://<UNO_Q_IP>:7000`**) in any browser on the same Wi-Fi!
   * **Pulsing RED Pixels**: Waiting for a browser to connect.
   * **Glowing GREEN Pixels**: Connected & Ready — press **Button B** to launch a fixed **30-second** race!
   * **3D Calibration Studio**: `http://Arduino.local:7000/calibrate.html`

### 2. Optional Local Laptop Fallback Mode
```bash
pip install websockets
python laptop_bridge.py
```
*(Or double-click `START_TURBO_Q.bat` on Windows to serve `http://localhost:8000`.)*

---

## Customization
Edit [`web-game/config.json`](web-game/config.json) to customize trackside neon billboards, race duration options (`30s / 45s / 60s`), game title, and end-screen CTA link in seconds — no build step required.

## Controls Summary

| Action | Steering Wheel (Modulino) | Keyboard Fallback |
| :--- | :--- | :--- |
| **Throttle** | Constant Auto-Throttle | Automatic |
| **Steer** | Tilt Wheel (**Movement**) | `A` / `D` or `←` / `→` |
| **Engine Power (50–120%)** | Twist **Knob** | `Q` / `E`, `↑` / `↓`, or Mouse Wheel |
| **2.5s Neon Shield Smash** | **Button A** | `S` or `Shift` |
| **3s Purple Turbo Power** | **Button B** | `Space` or `N` |
| **Cyber Siren (Clear Traffic)** | **Button C** | `H` |
| **Menu Navigation & Confirm** | **Btn A (`←`) • Btn C (`→`) • Btn B (`ENTER`)** | `←` / `→` + `Enter` |
| **CV High-Contrast Mode** | — | `V` *(for UNO Q #2 Camera Co-Pilot)* |
