from faster_whisper import WhisperModel
from faster_whisper.vad import VadOptions


SAMPLE_RATE = 16000
MAX_SPEECH_SECONDS = 10
VOICE_OPTIONS = VadOptions(
    threshold=0.4,
    min_speech_duration_ms=64,
    min_silence_duration_ms=96,
    speech_pad_ms=0,
)


def load_model():
    return WhisperModel("tiny.en", device="cpu", compute_type="int8")


def transcribe(model, audio):
    segments, _ = model.transcribe(
        audio,
        language="en",
        beam_size=1,
        condition_on_previous_text=False,
        vad_filter=False,
    )
    return " ".join(segment.text.strip() for segment in segments).strip()
