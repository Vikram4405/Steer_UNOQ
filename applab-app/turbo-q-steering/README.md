# Turbo Q Steering (Arduino UNO Q + 5 Modulinos)

Streams all 5 daisy-chained Qwiic Modulinos at 40 Hz to the **Turbo Q** Calibration Studio & Arcade Racing Game on your laptop over Wi-Fi UDP:

- **Modulino Movement (`0x6A`)**: 3D Tilt Steering
- **Modulino Buttons (`0x7C`)**: Button A (Drift/Brake), Button B (NOS), Button C (Horn) + Button LEDs
- **Modulino Knob (`0x74`)**: 360° Engine Power Dial + Push-Click (Hands-free Calibration & Start)
- **Modulino Pixels (`0x6C`)**: Live Left/Center/Right Calibration Bar & F1 RPM Shift Lights
- **Modulino Buzzer (`0x3C`)**: Startup Self-Test, Calibration Beeps & Race Alerts
- **Onboard 8x13 LED Matrix**: Real-Time Steering Position & Button Indicator

Click **Run** in Arduino App Lab, then open **http://localhost:8000/calibrate.html** on your laptop!
