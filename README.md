# Run the voice-controlled smart home

Run these commands from the repository root. For terminal-based voice control,
start **Mosquitto → Wokwi → the Python voice app**. To transcribe uploaded audio
without device control, see [Local speech recognition service](#local-speech-recognition-service).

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
.venv/bin/python -m pip install -r requirements.txt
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

## Local speech recognition service

HomeSync's Python HTTP service transcribes short recordings and returns a
recognized command, if any. It does not need a microphone, broker, or Wokwi.
In the next phase, Express will forward browser recordings to this service
and pass recognized commands through its existing device command path with
`source: "voice"`. Nothing is executed by `/transcribe`.

Use the same Python 3.13 environment and `requirements.txt` as the terminal
app. FastAPI, Uvicorn, and `python-multipart` provide the HTTP interface;
Faster-Whisper and its bundled PyAV decoder handle audio. No system FFmpeg
is needed. The first run may download `tiny.en`.

```sh
.venv/bin/python -m uvicorn speech_service:app --host 127.0.0.1 --port 8001
```

Keep the host on loopback; you can change the port with `--port`. Run one
worker so one model serves the process. The microphone-to-MQTT fallback is
still available via `.venv/bin/python voice_mqtt.py` (see section 3).

### `GET /health`

```sh
curl http://127.0.0.1:8001/health
```

HTTP `200` means the service is running. `modelStatus` is `loading`, `ready`,
or `unavailable`; `modelReady` is true only after initialization succeeds.
The service loads the English `tiny.en` model once per process on CPU using
`int8`.

```json
{"status":"ok","modelReady":true,"modelStatus":"ready"}
```

### `POST /transcribe`

Send one file as multipart/form-data in the `audio` field. WAV, WebM/Opus,
Ogg/Opus, and MP4/AAC are supported. The limit is **5 MiB per file** and
**10 seconds of decoded audio**. To try it, record “Turn on the light” and
substitute the path to your recording:

```sh
curl -i -F 'audio=@./turn-on-light.wav' http://127.0.0.1:8001/transcribe
curl -i -F 'audio=@./turn-on-light.webm' http://127.0.0.1:8001/transcribe
```

HTTP `200` always returns `transcription` and `command`:

```json
{"transcription":"Turn on the light.","command":{"device":"light","action":"ON"}}
{"transcription":"Hello, how are you?","command":null}
{"transcription":"","command":null}
```

| Device | Actions |
| --- | --- |
| `light` | `ON`, `OFF` |
| `fan` | `ON`, `OFF` |
| `door` | `OPEN`, `CLOSE` |

Use one standalone phrase, such as “Switch the fan off” or “Close the
front door”. `lamp` maps to `light`. Negated commands, commands embedded
in conversation, unsupported devices, repeats, and compound commands return
`command: null`. The terminal app still tolerates repeated copies of the
same phrase. `CLOSE` is the action; `CLOSED` is a device state report.

Errors use `{"detail":"..."}`:

| Status | Meaning |
| --- | --- |
| `400` | Missing or empty `audio` file, or malformed multipart request |
| `409` | Another transcription request is in progress |
| `413` | Upload or decoded recording exceeds the limit |
| `415` | Unsupported audio format or codec |
| `422` | Corrupted audio, missing audio track, or no decoded samples |
| `503` | Model still loading or unavailable |
| `500` | Transcription failed |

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
