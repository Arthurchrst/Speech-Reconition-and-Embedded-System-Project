# Run the voice-controlled smart home

Run these commands from the repository root. Start **Mosquitto → Wokwi → the Python voice app**, and leave all three running while you test.

## 1. Start the MQTT broker

On CachyOS or Arch Linux, install Mosquitto and the PortAudio library if needed:

```sh
sudo pacman -S --needed mosquitto portaudio
```

If you haven't created `mqtt_passwords.txt` yet, create it and choose a password for `iotuser`:

```sh
mosquitto_passwd -c mqtt_passwords.txt iotuser
chmod 600 mqtt_passwords.txt
```

Use `-c` only when creating the file; it overwrites an existing password file.

Create `mosquitto-lan.conf` in the repository root if you don't already have one:

```conf
listener 1883 127.0.0.1
allow_anonymous false
password_file mqtt_passwords.txt
```

Start the broker in its own terminal and leave it open:

```sh
mosquitto -c mosquitto-lan.conf -v
```

## 2. Start the Wokwi simulation

Install the **PlatformIO IDE** and **Wokwi for VS Code** extensions if needed. Copy the credentials template if `embedded/include/secrets.h` doesn't already exist:

```sh
cp -n embedded/include/secrets.example.h embedded/include/secrets.h
```

In `embedded/include/secrets.h`, set `MQTT_USER` to `iotuser` and `MQTT_PASS` to the broker password. Wokwi uses `Wokwi-GUEST` Wi-Fi and reaches the local broker through `host.wokwi.internal`.

Build the simulator firmware:

```sh
pio run -d embedded -e esp32dev_wokwi
```

If `pio` isn't on your PATH, use `~/.platformio/penv/bin/pio` in place of `pio`.

Open the `embedded/` folder in VS Code (`code embedded`). Press `Ctrl+Shift+P`, choose **Wokwi: Start Simulator**, and wait for `MQTT connected!` in the simulator's serial output. Rebuild and restart the simulator after changing the firmware or its credentials.

## 3. Run the Python voice app

If you haven't set up `.venv` yet, run the following with Python 3.13:

```sh
python -m venv .venv
.venv/bin/python -m pip install numpy sounddevice faster-whisper "paho-mqtt>=2"
```

In a separate terminal at the repository root, run:

```sh
.venv/bin/python voice_mqtt.py
```

Enter the `iotuser` password when prompted. The first launch may download the Whisper model. Once the app prints `MQTT connected` and `Listening`, try:

| Say | Look for in Wokwi |
| --- | --- |
| “Turn on the light” | Green LED turns on |
| “Turn on the fan” | Blue LED turns on |
| “Open the door” | Servo moves |

Wokwi also reports temperature, humidity, and motion in its serial output.

## Quick troubleshooting

- **`Connection refused` at `127.0.0.1:1883`:** Start Mosquitto from the repository root and keep its terminal open.
- **Wokwi can't find `firmware.bin`:** Build `esp32dev_wokwi` and open `embedded/` as the VS Code folder.
- **Wrong microphone:** Run `.venv/bin/python -m sounddevice`, then run `.venv/bin/python voice_mqtt.py --mic ID` with the input device number.
- **Parser only:** Run `python command_parser.py` to try the built-in examples without a microphone or broker.

## Optional: use a physical ESP32

In `mosquitto-lan.conf`, add a second `listener 1883 YOUR_LAN_IP` line, replacing `YOUR_LAN_IP` with your computer's LAN IP, and restart Mosquitto. Keep the existing loopback listener for the Python app. In `embedded/include/secrets.h`, set `WIFI_SSID`, `WIFI_PASS`, and `MQTT_PHYSICAL_HOST` (the same LAN IP). Connect the board over USB and run:

```sh
pio run -d embedded -e esp32dev -t upload
```

The physical firmware supports the light on GPIO 2. See [`embedded/README.md`](embedded/README.md) for the firmware notes.
