# Run the voice-controlled smart home

Run these commands from the repository root. Start Mosquitto and Wokwi first,
then choose the [HomeSync dashboard](#run-the-homesync-dashboard) or the
[terminal voice app](#3-run-the-python-voice-app). For transcription without
device control, see [Local speech recognition service](#local-speech-recognition-service).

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

## Run the HomeSync dashboard

1. Start Mosquitto on port `1883` and wait for `MQTT connected!` in Wokwi.
   The broker can be connected while Wokwi is offline.
2. Start [FastAPI](#local-speech-recognition-service) on `127.0.0.1:8001`.
   Check that `GET /health` reports `"modelReady":true`.
3. From the [backend repository](https://github.com/DffaFyyz/smart-home-backend),
   use Node.js 24 and run `npm ci`. Copy `.env.example` to `.env` if needed.
   Set `MQTT_USERNAME=iotuser` and `MQTT_PASSWORD` for the authenticated
   broker above, then run `npm run dev`. Check `http://127.0.0.1:8000/api/health` for
   `"mqtt":{"connected":true}`.
4. From the [frontend repository](https://github.com/DffaFyyz/smart-home-frontend),
   follow its local startup instructions and open `http://localhost:5173`.
   Use `VITE_API_BASE_URL=http://127.0.0.1:8000/api` and keep
   `http://localhost:5173` in the backend's `CORS_ORIGINS`.
   **Live** means the dashboard has synchronized with Express. **Speech ready**
   means the Whisper model is ready. Device controls and monitoring can still
   work when FastAPI is offline.

Keep the unauthenticated Express control API on loopback for a local demo.
The terminal voice app is a separate fallback and is not required by the
dashboard.

## Local speech recognition service

HomeSync's Python HTTP service transcribes completed recordings and cumulative
audio snapshots. It does not need a microphone, broker, or Wokwi. Express
already forwards completed browser recordings and uses its device command path
with `source: "voice"` when `/transcribe` returns a command. The Python HTTP
service never executes commands or publishes MQTT messages.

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

### `POST /transcribe/partial`

Send one complete audio file as multipart/form-data in the `audio` field. Each
file contains all audio captured so far for that recording. Use WAV with mono,
16 kHz, signed 16-bit little-endian PCM when assembling snapshots from raw
samples. Complete WebM/Opus, Ogg/Opus, and MP4/AAC files also work. Individual
MediaRecorder fragments may lack the headers needed to decode on their own.
Both endpoints use PyAV to decode and convert audio to mono at 16 kHz. Both
enforce **5 MiB per file** and **10 seconds of decoded audio**. Uploads are
closed after processing, and the service keeps no audio or transcript history.

```sh
curl -i -F 'audio=@./partial-recording.wav;type=audio/wav' \
  http://127.0.0.1:8001/transcribe/partial
```

HTTP `200` returns the current hypothesis for the whole snapshot:

```json
{"transcription":"Turn on the","isFinal":false}
```

Silence or a snapshot with no recognized speech returns
`{"transcription":"","isFinal":false}`. A partial never includes a command.
Replace the displayed text with the latest hypothesis. More audio can change
earlier words, and a short snapshot may yield no text. Faster-Whisper decodes
each snapshot from scratch with the same voice activity detection and inference
settings as the final endpoint. It does not keep a streaming decoder state.
Background noise and clipped words can still lead to recognition errors.

To try cumulative snapshots with FFmpeg installed, cut one spoken recording
from its beginning at several offsets. FFmpeg is optional for this example.

```sh
for seconds in 1 2 4 8; do
  ffmpeg -v error -y -i ./recording.wav -t "$seconds" \
    -ac 1 -ar 16000 -c:a pcm_s16le "/tmp/homesync-${seconds}s.wav"
  curl -sS -F "audio=@/tmp/homesync-${seconds}s.wav;type=audio/wav" \
    http://127.0.0.1:8001/transcribe/partial
  printf '\n'
done
```

### Capacity and errors

Both endpoints share one model and one slot for upload, decoding, and
inference. A competing request gets HTTP `409` immediately with
`{"detail":"Another transcription request is in progress."}`. There is no
inference queue. Inference runs off the event loop, so `/health` stays
available and continues to report model readiness while the slot is busy.
Disconnecting the HTTP client during inference does not interrupt the work.

Both endpoints use `{"detail":"..."}` for errors:

| Status | Meaning |
| --- | --- |
| `400` | Missing or empty `audio` file, or malformed multipart request |
| `409` | Another transcription request is in progress |
| `413` | Upload or decoded recording exceeds the limit |
| `415` | Unsupported audio format or codec |
| `422` | Corrupted audio, missing audio track, or no decoded samples |
| `503` | Model still loading or unavailable |
| `500` | Transcription failed |

### Measured latency and dashboard integration

With the model warmed up on an Intel Core Ultra 5 125H, five loopback requests
per duration used cumulative prefixes of the same recorded speech. Inference
timing includes collecting Whisper's text segments. HTTP timing also includes
upload, decoding, VAD, and the response.

| Audio | Inference median | HTTP median | HTTP range |
| --- | ---: | ---: | ---: |
| 1 s | 381 ms | 394 ms | 375 to 422 ms |
| 2 s | 326 ms | 354 ms | 273 to 452 ms |
| 4 s | 334 ms | 352 ms | 260 to 451 ms |
| 8 s | 323 ms | 370 ms | 350 to 410 ms |

The browser streams PCM to Express over Socket.IO. Express wraps the
cumulative audio in WAV and calls `/transcribe/partial` about once a second,
skipping intermediate snapshots while inference is active. CPU load and
the amount of recognized speech affect response time.

When recording stops, Express stops scheduling partials and coordinates
outstanding work with the final REST upload. Python cannot preempt an active
partial. If Express times out or aborts its request, inference can still
occupy the slot, and `/health` continues to report model readiness. Only a
successful final response can supply a command for execution.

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
