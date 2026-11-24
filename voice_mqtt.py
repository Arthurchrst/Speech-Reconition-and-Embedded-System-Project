
import queue
import time
from argparse import ArgumentParser
from collections import deque
from getpass import getpass

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel
from faster_whisper.vad import VadOptions, get_speech_timestamps
import paho.mqtt.client as mqtt

from command_parser import parse_command


#config
SAMPLE_RATE = 16000
BLOCK_SIZE = 4000

END_SILENCE = 0.9
PREVIEW_INTERVAL = 0.5
MAX_SPEECH_SECONDS = 10
INPUT_HINT_DELAY = 12

VOICE_OPTIONS = VadOptions(
    threshold=0.4,
    min_speech_duration_ms=64,
    min_silence_duration_ms=96,
    speech_pad_ms=0,
)

MQTT_BROKER = "10.76.234.36"
MQTT_PORT = 1883
MQTT_USER = "iotuser"
parser = ArgumentParser(description="Control MQTT devices with voice commands.")
parser.add_argument(
    "--mic",
    type=int,
    help="microphone device ID (see python -m sounddevice for device IDs)",
)
args = parser.parse_args()

try:
    mic = sd.query_devices(args.mic, kind="input")
    sd.check_input_settings(
        device=mic["index"], samplerate=SAMPLE_RATE, channels=1, dtype="float32"
    )
except (ValueError, sd.PortAudioError) as error:
    parser.error(
        f"Could not use the microphone: {error}. List devices with python -m sounddevice."
    )

MQTT_PASSWORD = getpass("MQTT password: ")

audio_queue = queue.Queue()


#load whisper
print("Loading Whisper model...")

model = WhisperModel(
    "tiny.en",
    device="cpu",
    compute_type="int8"
)


def transcribe(audio):
    segments, _ = model.transcribe(
        audio,
        language="en",
        beam_size=1,
        condition_on_previous_text=False,
        vad_filter=False
    )

    return " ".join(
        s.text.strip() for s in segments
    ).strip()

def show_transcript_progress(transcript, displayed_words):
    words = transcript.rstrip(".!?").split()
    if not words or words == displayed_words:
        return displayed_words

    shared_words = 0
    for previous_word, word in zip(displayed_words, words):
        if previous_word != word:
            break
        shared_words += 1

    
    first_length = min(shared_words + 1, len(words))
    for length in range(first_length, len(words) + 1):
        print(" ".join(words[:length]), flush=True)

    return words



#mqtt commands
def on_mqtt_connect(client, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        print(f"MQTT connection refused by {MQTT_BROKER}:{MQTT_PORT}: {reason_code}")
    else:
        print(f"MQTT connected to {MQTT_BROKER}:{MQTT_PORT}")


def execute_command(transcript, mqtt_client):
    command = parse_command(transcript)

    if command is None:
        print("No valid command detected.")
        return

    device = command["device"]
    action = command["action"]

    print(f"Detected: {device} -> {action}")

    
    if device != "LIGHT":
        print("Device not connected yet.")
        return

    if action not in ("ON", "OFF"):
        return

    if not mqtt_client.is_connected():
        print("MQTT is disconnected. Wait for it to connect and repeat the command.")
        return

    try:
        result = mqtt_client.publish("home/light/set", payload=action, qos=1)
        result.wait_for_publish(timeout=5)
        if result.is_published():
            print(f"MQTT broker acknowledged {action} on home/light/set")
        else:
            print("MQTT broker acknowledgement timed out.")
    except (RuntimeError, ValueError) as error:
        print(f"MQTT publish failed: {error}")


#mic callback
def audio_callback(indata, frames, time_info, status):
    if status:
        print(status)

    audio_queue.put(
        (indata[:, 0].copy(), time.monotonic())
    )

#realtime loop
recording = False
speech_chunks = []
recent_chunks = deque(maxlen=2)

speech_start = 0
last_voice = 0
last_preview = 0

mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
mqtt_client.username_pw_set(MQTT_USER, MQTT_PASSWORD)
mqtt_client.on_connect = on_mqtt_connect

try:
    try:
        mqtt_client.connect(MQTT_BROKER, MQTT_PORT)
    except OSError as error:
        raise SystemExit(
            f"Could not reach MQTT broker at {MQTT_BROKER}:{MQTT_PORT}: {error}"
        ) from error
    mqtt_client.loop_start()

    print("\nSmart Home Voice Control Ready!")

    with sd.InputStream(
        device=mic["index"],
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="float32",
        blocksize=BLOCK_SIZE,
        callback=audio_callback
    ):
        print(f"Listening on {mic['name']}... Press Ctrl+C to stop.\n", flush=True)
        listening_since = time.monotonic()
        waiting_for_speech = True

        while True:
            try:
                chunk, timestamp = audio_queue.get(timeout=2)
            except queue.Empty:
                raise SystemExit(
                    f"No audio received from {mic['name']}. Check the microphone connection."
                ) from None

            recent_chunks.append(chunk)
            audio_window = np.concatenate(recent_chunks)
            speech = get_speech_timestamps(
                audio_window, vad_options=VOICE_OPTIONS, sampling_rate=SAMPLE_RATE
            )
            # The previous block gives context. Count only speech in the current block.
            block_start = audio_window.size - chunk.size
            has_voice = bool(speech and speech[-1]["end"] > block_start)

            if waiting_for_speech:
                if has_voice:
                    waiting_for_speech = False
                elif timestamp - listening_since >= INPUT_HINT_DELAY:
                    print(
                        "No speech detected yet. Check your microphone input level "
                        "or select a device with --mic."
                    )
                    waiting_for_speech = False

            # Detect speech beginning
            if not recording:
                if has_voice:
                    recording = True
                    speech_chunks = list(recent_chunks)
                    speech_start = timestamp
                    last_voice = timestamp
                    last_preview = timestamp
                    displayed_words = []

                    print("\nSpeech detected...")

                continue

            speech_chunks.append(chunk)

            if has_voice:
                last_voice = timestamp

            duration = timestamp - speech_start
            silence_duration = timestamp - last_voice

            # Update partial transcription
            if (
                timestamp - last_preview >= PREVIEW_INTERVAL
                and last_voice > last_preview
                and silence_duration < END_SILENCE
            ):
                audio = np.concatenate(speech_chunks)
                partial = transcribe(audio)
                displayed_words = show_transcript_progress(partial, displayed_words)
                last_preview = timestamp

            # Process once speech has ended
            if silence_duration >= END_SILENCE:
                audio = np.concatenate(speech_chunks)
                final_text = transcribe(audio)
                show_transcript_progress(final_text, displayed_words)
                execute_command(final_text, mqtt_client)

                
                recording = False
                speech_chunks = []
                recent_chunks.clear()

            elif duration >= MAX_SPEECH_SECONDS:
                print("Speech too long. Resetting.")
                recording = False
                speech_chunks = []
                recent_chunks.clear()

except sd.PortAudioError as error:
    raise SystemExit(f"Could not capture audio from {mic['name']}: {error}") from error
except KeyboardInterrupt:
    print("\nVoice control stopped.")
finally:
    mqtt_client.disconnect()
    mqtt_client.loop_stop()
