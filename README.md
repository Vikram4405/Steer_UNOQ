# 🏎️ TURBO Q — A Ridiculously Fun Arduino UNO Q Steering Wheel & Arcade Racer

What happens when you grab an **Arduino UNO Q**, five **Qwiic Modulinos**, a piece of cardboard, and way too much nostalgia for classic OutRun-style arcade racers?

You get **TURBO Q** — a completely wireless, standalone steering wheel that hosts its own neon retro racing game right inside the board. Plug it into a power bank, open the URL on your laptop, tablet, or TV, smash **Button B**, and start dodging traffic at fake 250 km/h while the wheel flashes, beeps, blasts an **MLG airhorn**, and animates a tiny pixel race car on its built-in **8×13 LED matrix**!

No laptop scripts. No drivers. No calibration screens. Just power on and drive.

---

## 🎮 What Does Everything Do?

All 5 Modulinos daisy-chain together over a single 3.3 V Qwiic (`Wire1`) cable — zero soldering required:

| Part | What It Does |
| :--- | :--- |
| **Modulino Movement** (`0x6A`) | Tilt left & right to steer! (Calibration is baked right in so it's grab-and-play.) |
| **Modulino Buttons** (`0x7C`) | **A:** 2.5s **Neon Shield** (smash straight through traffic!) <br> **B:** **START / 3s Purple Turbo Power Mode** <br> **C:** **MLG Airhorn** (`BAP-BAP-BAP-BAAAAAAAA!`) to scare cars out of your lane |
| **Modulino Knob** (`0x74`) | Twist 360° like an F1 rotary dial to crank your engine power from **50% (chill)** to **120% (overdrive!)** |
| **Modulino Pixels** (`0x6C`) | Pulsing **RED** while waiting → Glowing **GREEN** when ready → **`3-2-1-GO!`** F1 start lights → live RPM shift bar → **Purple Turbo wave** → **Cyan Shield shimmer** → rainbow finish celebration |
| **Modulino Buzzer** (`0x3C`) | Plays 15 non-blocking retro arcade sound effects: countdown beeps, turbo roar, shield smash, final 5-second ticks, MLG airhorn, and finish fanfare |
| **Onboard 8×13 LED Matrix** | Radar sweep when waiting → zooming pixel car when ready → `3-2-1-GO!` → **mini scrolling OutRun highway with a live tilt-steering car!** → Turbo flame chevrons → Shield crest → Airhorn strobe → giant final `5-4-3-2-1` → waving checkered flag! |

---

## 🧠 Why It Feels So Snappy (Dual-Brain Setup)

The UNO Q has two chips on one board, and this project actually puts both to work:

* **STM32U585 MCU (`applab-app/turbo-q-steering/sketch/sketch.ino`)** — A tiny (~4 KB) real-time hardware driver that just polls the Qwiic Modulinos at **40 Hz** and executes compact integer-only RPC commands (`px1`, `px2`, `mx`, `bz`) via `Arduino_RouterBridge`.
* **Qualcomm Dragonwing QRB2210 MPU (`applab-app/turbo-q-steering/python/main.py`)** — The quad-core Linux side runs **all** the fun stuff: 3D tilt-vector math, Pixel & 8×13 Matrix animations, the 15-SFX melody sequencer thread, and Arduino App Lab's built-in **`arduino:web_ui`** Brick (FastAPI + Socket.IO on port `7000`) serving the game directly to any browser on your Wi-Fi!

```text
5 Modulinos ──(Qwiic I2C)──▶ STM32U585 ──(RouterBridge RPC)──▶ QRB2210 (WebUI :7000) ──(Wi-Fi)──▶ Any Browser
```

---

## 🚀 Try It Yourself!

1. Open **Arduino App Lab** and connect to your **Arduino UNO Q**.
2. Click **`+` (Create new App)** → **Import or install App** → pick [`turbo-q-steering-v2.zip`](turbo-q-steering-v2.zip).
3. Click **Run** (pro tip: set it as the board's default startup app so it launches automatically on a power bank!).
4. Open **`http://Arduino.local:7000`** (or `http://<UNO_Q_IP>:7000`) in any browser on the same Wi-Fi.
5. Watch the Modulino Pixels flip from **pulsing RED → glowing GREEN**, tap **Button B**, and go beat the high score in 30 seconds!

*(Don't have the hardware yet? You can still play `web-game/index.html` right on your keyboard using `A/D` or `←/→` to steer, `Q/E` for power, `S` for Shield, `Space` for Turbo, and `H` for the MLG Airhorn!)*

---

## 🖨️ Bonus: 3D-Printable F1-Yoke Enclosure

Built it on cardboard first, then modeled a two-piece 3D-printable shell matching the exact layout:
* [`cad/turbo_q_steering_enclosure.step`](cad/turbo_q_steering_enclosure.step) — full parametric assembly
* [`cad/turbo_q_steering_enclosure_solid_0.stl`](cad/turbo_q_steering_enclosure_solid_0.stl) — Base Shell (prints flat, support-free)
* [`cad/turbo_q_steering_enclosure_solid_1.stl`](cad/turbo_q_steering_enclosure_solid_1.stl) — Front Faceplate (flip face-down, support-free)
* [`cad/turbo_q_steering_enclosure.py`](cad/turbo_q_steering_enclosure.py) — Build123d source if you want to tweak the layout or hole sizes

---

## 🔧 Make It Yours
* Want your own trackside billboards, game name, or colors? Edit [`web-game/config.json`](web-game/config.json) (and copy to `applab-app/turbo-q-steering/assets/config.json`).
* Mounting the accelerometer differently? Update the 3 vectors (`center`, `left`, `right`) right at the top of [`applab-app/turbo-q-steering/python/main.py`](applab-app/turbo-q-steering/python/main.py).

## 💡 Quick Safety Tip
If you power the wheel straight from a laptop plugged into a 2-prong wall charger, you might feel a tiny harmless buzz/tingle on the exposed Modulino metal edges (classic charger leakage current). Run it on a **USB-C power bank** — it's 100% wireless and completely isolated!

---

Built for fun with **Arduino UNO Q**, **Modulinos**, and way too many horn blasts. Feel free to fork it, remix the tracks, print the shell, and race your friends! 🏁
