/*
 * TURBO Q — Arduino UNO Q Steering Wheel & Calibration Firmware (UNO Q #1)
 *
 * Hardware daisy-chained on UNO Q Qwiic (Wire1):
 *   1. Modulino Buttons  (0x7C) — Bottom-Left  (A: Brake/Drift, B: NOS, C: Horn)
 *   2. Modulino Buzzer   (0x3C) — Bottom-Right (Countdown, Horn, Shift & Calib Beeps)
 *   3. Modulino Pixels   (0x6C) — Center       (8 RGB LEDs: Calib Steer Gauge / F1 Shift Bar)
 *   4. Modulino Movement (0x6A) — Top-Right    (LSM6DSOX 6-Axis IMU: Tilt Steering)
 *   5. Modulino Knob     (0x74) — Top-Left     (360 Rotary Encoder + Click: Engine Power Dial)
 *   + Onboard 8x13 Blue LED Matrix             (Live Steer Indicator / NOS / Status)
 *
 * Streams raw + status JSON at ~40 Hz over Wi-Fi UDP (BridgeUDP) to the laptop
 * and accepts real-time LED / Buzzer / Matrix feedback packets on UDP port 8888.
 */

#include <Arduino.h>
#include <Arduino_Modulino.h>
#include <Arduino_LED_Matrix.h>
#include <Arduino_RouterBridge.h>

// Modulino instances
ModulinoMovement movement;
ModulinoButtons  buttons;
ModulinoKnob     knob;
ModulinoPixels   pixels;
ModulinoBuzzer   buzzer;

// Onboard 8x13 LED Matrix
Arduino_LED_Matrix matrix;

// Wi-Fi UDP via UNO Q RouterBridge
BridgeUDP<1024> Udp(Bridge);
const uint16_t LOCAL_UDP_PORT = 8888;

// Default laptop IP on current Wi-Fi (auto-updates whenever laptop sends PING/cmd!)
char targetIp[32] = "192.168.1.5";
uint16_t targetPort = 8889;

// Hardware discovery flags
bool okMov = false;
bool okBtn = false;
bool okKnb = false;
bool okPix = false;
bool okBuz = false;

// Display mode controlled by laptop bridge:
// 0 = Raw IMU / waiting for calibration, 1 = Calibrated steer bar (-100..100), 2 = Race RPM bar
int displayMode = 0;
int calSteerPct = 0;   // -100 (full left) .. +100 (full right)
int raceRpmPct  = 0;   // 0 .. 100
bool raceNos    = false;
bool raceRed    = false;

unsigned long lastSendMs = 0;
const unsigned long SEND_INTERVAL_MS = 25; // 40 Hz

// 8x13 grayscale framebuffer (values 0..7 when setGrayscaleBits(3))
uint8_t frame[8 * 13];

void clearFrame() {
  memset(frame, 0, sizeof(frame));
}

void setPixelMatrix(int r, int c, uint8_t val) {
  if (r >= 0 && r < 8 && c >= 0 && c < 13) {
    frame[r * 13 + c] = val;
  }
}

// Draw a crisp steering gauge on the 8x13 blue LED matrix:
// Center reference ticks at col 6, moving 2x4 steering cursor across cols 0..12
void drawMatrixSteerGauge(int steerPct, bool btnA, bool btnB, bool btnC) {
  clearFrame();

  // Top & bottom center reference ticks (col 6)
  setPixelMatrix(0, 6, 3);
  setPixelMatrix(7, 6, 3);

  // Horizontal guide rail on row 3-4
  for (int c = 0; c < 13; c++) {
    setPixelMatrix(3, c, 1);
    setPixelMatrix(4, c, 1);
  }

  // Map -100..+100 -> col 0..12
  int clamped = constrain(steerPct, -100, 100);
  int col = map(clamped, -100, 100, 0, 12);

  for (int r = 1; r <= 6; r++) {
    setPixelMatrix(r, col, 7);
    if (col > 0 && r >= 2 && r <= 5) setPixelMatrix(r, col - 1, 3);
    if (col < 12 && r >= 2 && r <= 5) setPixelMatrix(r, col + 1, 3);
  }

  // Bottom corners show button presses (A=left, B=center-bright, C=right)
  if (btnA) { setPixelMatrix(7, 0, 7); setPixelMatrix(7, 1, 7); }
  if (btnB) { setPixelMatrix(0, 5, 7); setPixelMatrix(0, 6, 7); setPixelMatrix(0, 7, 7); }
  if (btnC) { setPixelMatrix(7, 11, 7); setPixelMatrix(7, 12, 7); }

  matrix.draw(frame);
}

// Update the 8 RGB Modulino Pixels
void updateModulinoPixels(float rawAx) {
  if (!okPix) return;
  pixels.clear();

  if (displayMode == 2) {
    // RACE MODE: F1 RPM Shift Light Bar
    bool flash = ((millis() / 80) % 2) == 0;
    int lit = (raceRpmPct * 8 + 50) / 100;
    for (int i = 0; i < 8; i++) {
      if (raceNos) {
        if (flash || (i % 2 == 0)) pixels.set(i, 0, 240, 255, 35);
      } else if (raceRed && flash) {
        pixels.set(i, 255, 0, 40, 40);
      } else if (i < lit) {
        if (i < 4)      pixels.set(i, 0, 255, 30, 25);   // Green
        else if (i < 6) pixels.set(i, 255, 200, 0, 28);  // Yellow
        else            pixels.set(i, 255, 15, 30, 35);  // Red
      }
    }
  } else {
    // CALIBRATION / STEER TEST MODE:
    // Lights center 2 LEDs green when centered, slides Cyan Left (0..3) or Magenta Right (4..7)!
    int pct = (displayMode == 1) ? calSteerPct : constrain((int)(rawAx * 100.0f), -100, 100);
    if (abs(pct) <= 10) {
      pixels.set(3, 0, 255, 40, 25);
      pixels.set(4, 0, 255, 40, 25);
    } else {
      int idx = map(constrain(pct, -100, 100), -100, 100, 0, 7);
      for (int i = 0; i < 8; i++) {
        if (i == idx) {
          if (pct < 0) pixels.set(i, 0, 220, 255, 35);   // Left = Cyan
          else         pixels.set(i, 255, 30, 140, 35);  // Right = Pink/Magenta
        } else if (i == 3 || i == 4) {
          pixels.set(i, 0, 40, 10, 8);                   // Dim center reference
        }
      }
    }
  }
  pixels.show();
}

void runRainbowTest() {
  if (!okPix) return;
  const uint8_t cols[8][3] = {
    {255, 0, 60}, {255, 100, 0}, {255, 220, 0}, {0, 255, 60},
    {0, 240, 255}, {0, 100, 255}, {160, 40, 255}, {255, 40, 200}
  };
  for (int step = 0; step < 16; step++) {
    for (int i = 0; i < 8; i++) {
      int c = (i + step) % 8;
      pixels.set(i, cols[c][0], cols[c][1], cols[c][2], 30);
    }
    pixels.show();
    delay(35);
  }
}

void handleIncomingUdp() {
  Udp.setTimeout(1);
  int packetSize = Udp.parsePacket();
  if (packetSize <= 0) return;

  // Auto-pair with whichever laptop IP sent us a packet!
  IPAddress remote = Udp.remoteIP();
  if (remote[0] != 0) {
    snprintf(targetIp, sizeof(targetIp), "%d.%d.%d.%d", remote[0], remote[1], remote[2], remote[3]);
  }

  char buf[256];
  int len = Udp.read(buf, sizeof(buf) - 1);
  if (len <= 0) return;
  buf[len] = '\0';

  // Parse simple fast commands from laptop_bridge.py:
  //   PING:<replyPort>
  //   TONE:<freq>:<ms>
  //   RAINBOW
  //   CAL:<steerPct_-100_to_100>
  //   RPM:<rpm_0_100>:<nos_0_1>:<red_0_1>:<steerPct>
  if (strncmp(buf, "PING:", 5) == 0) {
    int p = atoi(buf + 5);
    if (p > 0) targetPort = (uint16_t)p;
  } else if (strncmp(buf, "TONE:", 5) == 0) {
    int freq = 0, dur = 0;
    if (sscanf(buf + 5, "%d:%d", &freq, &dur) == 2 && okBuz) {
      if (freq > 0 && dur > 0) buzzer.tone((size_t)freq, (size_t)dur);
      else buzzer.noTone();
    }
  } else if (strncmp(buf, "RAINBOW", 7) == 0) {
    runRainbowTest();
  } else if (strncmp(buf, "CAL:", 4) == 0) {
    displayMode = 1;
    calSteerPct = atoi(buf + 4);
  } else if (strncmp(buf, "RPM:", 4) == 0) {
    int r = 0, n = 0, rd = 0, st = 0;
    if (sscanf(buf + 4, "%d:%d:%d:%d", &r, &n, &rd, &st) >= 3) {
      displayMode = 2;
      raceRpmPct = constrain(r, 0, 100);
      raceNos = (n != 0);
      raceRed = (rd != 0);
      calSteerPct = st;
    }
  }
}

void setup() {
  // 1. Start Bridge & UDP
  Bridge.begin();
  Monitor.begin(115200);
  Udp.begin(LOCAL_UDP_PORT);

  // 2. Start Onboard 8x13 LED Matrix
  matrix.begin();
  matrix.setGrayscaleBits(3);
  matrix.clear();

  // 3. Start Qwiic Modulino Chain (Wire1 on UNO Q)
  Modulino.begin();
  okMov = movement.begin();
  okBtn = buttons.begin();
  okKnb = knob.begin();
  okPix = pixels.begin();
  okBuz = buzzer.begin();

  // 4. Diagnostic Power-Up Feedback on Pixels + Buzzer!
  if (okPix) {
    pixels.clear();
    // Show module health on LEDs 0..4 (Green = detected, Red = missing)
    bool health[5] = { okMov, okBtn, okKnb, okPix, okBuz };
    for (int i = 0; i < 5; i++) {
      if (health[i]) pixels.set(i, 0, 255, 40, 30);
      else           pixels.set(i, 255, 0, 20, 35);
    }
    pixels.show();
  }

  if (okBtn) {
    buttons.setLeds(true, true, true);
  }

  if (okBuz) {
    buzzer.tone(523, 90);
    delay(110);
    buzzer.tone(784, 140);
  }

  delay(900);
  if (okBtn) {
    buttons.setLeds(false, false, false);
  }
}

void loop() {
  // Check for feedback commands from laptop
  handleIncomingUdp();

  unsigned long now = millis();
  if (now - lastSendMs < SEND_INTERVAL_MS) {
    return;
  }
  lastSendMs = now;

  // 1. Poll Modulino Movement (Accelerometer + Gyroscope)
  float ax = 0, ay = 0, az = 0;
  float gx = 0, gy = 0, gz = 0;
  if (okMov) {
    movement.update();
    ax = movement.getX();
    ay = movement.getY();
    az = movement.getZ();
    gx = movement.getRoll();
    gy = movement.getPitch();
    gz = movement.getYaw();
  }

  // 2. Poll Modulino Buttons (A, B, C) & mirror onto button LEDs
  bool btnA = false, btnB = false, btnC = false;
  if (okBtn) {
    buttons.update();
    btnA = (buttons.isPressed(0) == HIGH);
    btnB = (buttons.isPressed(1) == HIGH);
    btnC = (buttons.isPressed(2) == HIGH);
    buttons.setLeds(btnA, btnB, btnC);
  }

  // 3. Poll Modulino Knob (360 encoder value + push click)
  int16_t knobVal = 0;
  bool knobPressed = false;
  if (okKnb) {
    knobVal = knob.get();
    knobPressed = knob.isPressed();
  }

  // 4. Update physical LEDs on wheel (Modulino Pixels + 8x13 Matrix)
  updateModulinoPixels(ax);
  int matrixSteer = (displayMode >= 1) ? calSteerPct : constrain((int)(ax * 100.0f), -100, 100);
  drawMatrixSteerGauge(matrixSteer, btnA, btnB, btnC);

  // 5. Stream JSON telemetry packet over Wi-Fi UDP to Laptop
  char payload[240];
  int plen = snprintf(
    payload, sizeof(payload),
    "{\"ok\":[%d,%d,%d,%d,%d],\"ax\":%.3f,\"ay\":%.3f,\"az\":%.3f,"
    "\"gx\":%.2f,\"gy\":%.2f,\"gz\":%.2f,\"kn\":%d,\"kc\":%d,\"a\":%d,\"b\":%d,\"c\":%d}",
    okMov ? 1 : 0, okBtn ? 1 : 0, okKnb ? 1 : 0, okPix ? 1 : 0, okBuz ? 1 : 0,
    ax, ay, az, gx, gy, gz,
    (int)knobVal, knobPressed ? 1 : 0,
    btnA ? 1 : 0, btnB ? 1 : 0, btnC ? 1 : 0
  );

  if (Udp.beginPacket(targetIp, targetPort)) {
    Udp.write((const uint8_t*)payload, (size_t)plen);
    Udp.endPacket();
  }
}
