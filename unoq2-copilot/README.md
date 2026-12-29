# TURBO Q — UNO Q #2 Obstacle Co-Pilot (Edge Impulse FOMO)

Single-camera **Obstacle Detection Co-Pilot** running on **Arduino UNO Q #2** with the **Arduino UNO Media Carrier** (`CAMERA0` MIPI-CSI).

## 1. Hardware & OS Setup (UNO Q #2)
1. **Power off** UNO Q #2 before connecting ribbon cables.
2. Stack UNO Q #2 onto the **Arduino UNO Media Carrier** (`JMEDIA` / `JMISC`).
3. Plug your **IMX219** camera (e.g. Raspberry Pi Camera Module 2 with a 15-pin → 22-pin adapter) into **`CAMERA0`**.
4. Open **Arduino App Lab** → **Settings → Board extensions**:
   * Enable **Carriers connected to your board**.
   * Select **`CAMERA0`** → **`type1-2lanes`** (15-pin Pi Camera v2 adapter) or **`type1-4lanes`** (native 22-pin).
   * Click **Reboot and Apply**.
5. Verify in the UNO Q #2 terminal:
   ```bash
   ls /dev/video*
   v4l2-ctl --list-formats-ext
   ```

## 2. Install Dependencies on UNO Q #2
```bash
pip install opencv-python-headless edge_impulse_linux
```

## 3. Aim Camera & Capture Training Dataset
1. Open **TURBO Q** on your screen and press **`V`** (enables high-contrast CV Mode).
2. Run preview mode to aim the camera so the road fits inside the cyan ROI box:
   ```bash
   python3 capture_dataset.py --camera 0 --preview-only
   ```
   Open **`http://<UNO_Q2_IP>:8081`** in your browser to align the camera.
3. Play a few rounds while auto-capturing ~200–250 frames:
   ```bash
   python3 capture_dataset.py --camera 0 --auto-fps 1.5 --max-images 250
   ```

## 4. Train FOMO Model in Edge Impulse Studio
1. Create a new project in Edge Impulse Studio (Labeling method: **Bounding boxes / Object Detection**).
2. Upload the images from `dataset/images/`.
3. Draw bounding boxes around oncoming traffic cars / obstacles with label **`obstacle`**.
4. Create an Impulse:
   * **Image data**: `96×96` or `160×160` (RGB)
   * **Processing**: Image
   * **Learning**: **Object Detection (Images)** → **FOMO (MobileNetV2 0.35)**
5. Train, test on your holdout split, and go to **Deployment** → export **Linux (AARCH64)** `.eim` binary (or pull it on-device via `edge-impulse-linux-runner --download modelfile.eim`).

## 5. Run the Live Co-Pilot
```bash
python3 copilot_runner.py --model ./modelfile.eim --target-ip <UNO_Q1_IP> --target-port 5006
```
* **Live Proof-of-AI Stream**: `http://<UNO_Q2_IP>:8081`
* **Live JSON Status**: `http://<UNO_Q2_IP>:8081/api/status`
* Sends compact UDP JSON packets to **UNO Q #1** (`port 5006`):
  ```json
  {
    "type": "copilot",
    "alert": "danger_center",
    "safeLane": "right",
    "laneRisk": { "left": 0.0, "center": 0.91, "right": 0.12 },
    "count": 1,
    "latencyMs": 28.4
  }
  ```
