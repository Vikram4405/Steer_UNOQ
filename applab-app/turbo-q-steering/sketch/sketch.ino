/*
 * TURBO Q v3 — Ultra-Lean STM32U585 Hardware I/O Driver (sketch/sketch.ino)
 *
 * All LED animations, 8x13 matrix bitmaps, and 15-SFX Buzzer melodies run
 * on the Quad-Core Qualcomm QRB2210 Linux MPU (python/main.py).
 *
 * Every RPC uses <= 4 integer arguments (zero String allocs, zero stack bloat):
 *   - px1(c0, c1, c2, c3) : LEDs 0..3 packed as 0xBBRRGGBB (BB = brightness 0..100)
 *   - px2(c4, c5, c6, c7) : LEDs 4..7 packed as 0xBBRRGGBB + triggers pixels.show()
 *   - mx(m0, m1, m2, m3)  : 8x13 LED Matrix 104-bit mask packed into 4 ints
 *   - bz(freq, durMs)     : Modulino Buzzer tone
 */

#include <Arduino.h>
#include <Arduino_Modulino.h>
#include <Arduino_LED_Matrix.h>
#include <Arduino_RouterBridge.h>

ModulinoMovement movement;
ModulinoButtons  buttons;
ModulinoKnob     knob;
ModulinoPixels   pixels;
ModulinoBuzzer   buzzer;
Arduino_LED_Matrix matrix;

bool okMov = false, okBtn = false, okKnb = false, okPix = false, okBuz = false;

bool dirtyPx = false;
uint32_t pxPacked[8] = {0};

bool dirtyMx = false;
uint8_t mxFrame[104] = {0};

bool dirtyBz = false;
int bzFreq = 0;
int bzDur  = 0;

unsigned long lastTickMs = 0;
const unsigned long TICK_MS = 25; // 40 Hz

void rpc_px1(int c0, int c1, int c2, int c3) {
  pxPacked[0] = (uint32_t)c0;
  pxPacked[1] = (uint32_t)c1;
  pxPacked[2] = (uint32_t)c2;
  pxPacked[3] = (uint32_t)c3;
}

void rpc_px2(int c4, int c5, int c6, int c7) {
  pxPacked[4] = (uint32_t)c4;
  pxPacked[5] = (uint32_t)c5;
  pxPacked[6] = (uint32_t)c6;
  pxPacked[7] = (uint32_t)c7;
  dirtyPx = true;
}

void rpc_mx(int m0, int m1, int m2, int m3) {
  uint32_t words[4] = { (uint32_t)m0, (uint32_t)m1, (uint32_t)m2, (uint32_t)m3 };
  for (int i = 0; i < 104; i++) {
    int w = i / 32;
    int b = 31 - (i % 32);
    mxFrame[i] = ((words[w] >> b) & 1u) ? 7 : 0;
  }
  dirtyMx = true;
}

void rpc_bz(int freq, int durMs) {
  bzFreq = freq;
  bzDur = durMs;
  dirtyBz = true;
}

void setup() {
  Bridge.begin();
  Bridge.provide_safe("px1", rpc_px1);
  Bridge.provide_safe("px2", rpc_px2);
  Bridge.provide_safe("mx", rpc_mx);
  Bridge.provide_safe("bz", rpc_bz);

  matrix.begin();
  matrix.setGrayscaleBits(3);
  matrix.clear();

  Modulino.begin();
  okMov = movement.begin();
  okBtn = buttons.begin();
  okKnb = knob.begin();
  okPix = pixels.begin();
  okBuz = buzzer.begin();

  if (okBtn) {
    buttons.setLeds(true, true, true);
    delay(200);
    buttons.setLeds(false, false, false);
  }
}

void loop() {
  if (dirtyBz) {
    dirtyBz = false;
    if (okBuz) {
      if (bzFreq > 0 && bzDur > 0) buzzer.tone((size_t)bzFreq, (size_t)bzDur);
      else buzzer.noTone();
    }
  }
  if (dirtyPx) {
    dirtyPx = false;
    if (okPix) {
      for (int i = 0; i < 8; i++) {
        uint8_t br = (pxPacked[i] >> 24) & 0x7F;
        uint8_t r  = (pxPacked[i] >> 16) & 0xFF;
        uint8_t g  = (pxPacked[i] >> 8)  & 0xFF;
        uint8_t b  =  pxPacked[i]        & 0xFF;
        pixels.set(i, r, g, b, br);
      }
      pixels.show();
    }
  }
  if (dirtyMx) {
    dirtyMx = false;
    matrix.draw(mxFrame);
  }

  unsigned long now = millis();
  if (now - lastTickMs < TICK_MS) return;
  lastTickMs = now;

  float ax = 0, ay = 0, az = 0, gx = 0, gy = 0, gz = 0;
  if (okMov) {
    movement.update();
    ax = movement.getX(); ay = movement.getY(); az = movement.getZ();
    gx = movement.getRoll(); gy = movement.getPitch(); gz = movement.getYaw();
  }

  bool btnA = false, btnB = false, btnC = false;
  if (okBtn) {
    buttons.update();
    btnA = (buttons.isPressed(0) == HIGH);
    btnB = (buttons.isPressed(1) == HIGH);
    btnC = (buttons.isPressed(2) == HIGH);
    buttons.setLeds(btnA, btnB, btnC);
  }

  int16_t knobVal = 0;
  bool knobPressed = false;
  if (okKnb) {
    knobVal = knob.get();
    knobPressed = knob.isPressed();
  }

  char payload[240];
  snprintf(
    payload, sizeof(payload),
    "{\"ok\":[%d,%d,%d,%d,%d],\"ax\":%.3f,\"ay\":%.3f,\"az\":%.3f,"
    "\"gx\":%.2f,\"gy\":%.2f,\"gz\":%.2f,\"kn\":%d,\"kc\":%d,\"a\":%d,\"b\":%d,\"c\":%d}",
    okMov ? 1 : 0, okBtn ? 1 : 0, okKnb ? 1 : 0, okPix ? 1 : 0, okBuz ? 1 : 0,
    ax, ay, az, gx, gy, gz,
    (int)knobVal, knobPressed ? 1 : 0,
    btnA ? 1 : 0, btnB ? 1 : 0, btnC ? 1 : 0
  );

  Bridge.notify("telemetry", String(payload));
}
