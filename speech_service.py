import asyncio
import logging
from contextlib import asynccontextmanager
from itertools import chain

import av
import numpy as np
from fastapi import FastAPI, HTTPException, Request
from faster_whisper.vad import get_speech_timestamps
from python_multipart.multipart import parse_options_header
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from command_parser import parse_command
from whisper_recognition import (
    MAX_SPEECH_SECONDS, SAMPLE_RATE, VOICE_OPTIONS, load_model, transcribe,
)


logger = logging.getLogger("uvicorn.error")
MAX_AUDIO_BYTES = 5 * 1024 * 1024
MAX_REQUEST_BYTES = MAX_AUDIO_BYTES + 16 * 1024  # Multipart headers and boundary.
MAX_SAMPLES = MAX_SPEECH_SECONDS * SAMPLE_RATE
UNSUPPORTED_FORMAT = "Unsupported format. Use WAV, WebM/Opus, Ogg/Opus, or MP4/AAC."


async def initialize_model(app):
    logger.info("Loading Whisper model...")
    try:
        app.state.model = await run_in_threadpool(load_model)
    except Exception:
        app.state.model_status = "unavailable"
        logger.exception("Whisper model initialization failed.")
    else:
        app.state.model_status = "ready"
        logger.info("Whisper model ready.")


@asynccontextmanager
async def lifespan(app):
    app.state.model = None
    app.state.model_status = "loading"
    app.state.transcription_lock = asyncio.Lock()
    initialization = asyncio.create_task(initialize_model(app))
    try:
        yield
    finally:
        await initialization


app = FastAPI(title="HomeSync Speech Recognition", lifespan=lifespan)


@app.get("/health")
async def health():
    status = app.state.model_status
    return {"status": "ok", "modelReady": status == "ready", "modelStatus": status}


def decode_frames(container):
    for packet in container.demux(audio=0):
        if packet.is_corrupt:
            raise HTTPException(422, "Invalid or corrupted audio.")
        for frame in packet.decode():
            if frame.is_corrupt:
                raise HTTPException(422, "Invalid or corrupted audio.")
            yield frame


def decode_recording(file):
    # Inspect the container/codec rather than trusting the filename or MIME type.
    header = file.read(12)
    if header.startswith(b"RIFF") and header[8:12] == b"WAVE":
        declared_size = int.from_bytes(header[4:8], "little")
        if declared_size != 0xFFFFFFFF and declared_size + 8 > file.seek(0, 2):
            raise HTTPException(422, "Invalid or corrupted audio.")
    file.seek(0)
    known_header = (
        header.startswith((b"\x1a\x45\xdf\xa3", b"OggS"))
        or header[8:12] == b"WAVE"
        or header[4:8] == b"ftyp"
    )
    try:
        container = av.open(file, mode="r")
    except av.FFmpegError:
        if known_header:
            raise HTTPException(422, "Invalid or corrupted audio.") from None
        raise HTTPException(415, UNSUPPORTED_FORMAT) from None

    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
    samples = bytearray()
    try:
        with container:
            if not container.streams.audio:
                raise HTTPException(422, "The upload contains no audio track.")

            formats = set(container.format.name.split(","))
            codec_context = container.streams.audio[0].codec_context
            if codec_context is None:
                raise HTTPException(415, UNSUPPORTED_FORMAT)
            codec = codec_context.name
            if not (
                "wav" in formats
                or (codec == "opus" and formats.intersection({"webm", "ogg"}))
                or (codec == "aac" and "mp4" in formats)
            ):
                raise HTTPException(415, UNSUPPORTED_FORMAT)

            # Resample as Faster-Whisper does, enforcing the limit as frames
            # decode so compressed or metadata-free recordings are bounded too.
            for frame in chain(decode_frames(container), (None,)):
                for resampled in resampler.resample(frame):
                    if len(samples) // 2 + resampled.samples > MAX_SAMPLES:
                        raise HTTPException(413, f"Recording exceeds {MAX_SPEECH_SECONDS} seconds.")
                    samples.extend(resampled.to_ndarray().tobytes())
    except av.DecoderNotFoundError:
        raise HTTPException(415, UNSUPPORTED_FORMAT) from None
    except (av.FFmpegError, ValueError):
        raise HTTPException(422, "Invalid or corrupted audio.") from None

    if not samples:
        raise HTTPException(422, "The upload contains no audio samples.")
    return np.frombuffer(samples, dtype=np.int16).astype(np.float32) / 32768.0


def transcribe_recording(model, file):
    audio = decode_recording(file)
    speech = get_speech_timestamps(audio, vad_options=VOICE_OPTIONS, sampling_rate=SAMPLE_RATE)
    return transcribe(model, audio) if speech else ""


def recognize_recording(model, file):
    text = transcribe_recording(model, file)
    command = parse_command(text, standalone=True)
    if command:
        command["device"] = command["device"].lower()
    return {"transcription": text, "command": command}


def recognize_partial_recording(model, file):
    return {"transcription": transcribe_recording(model, file), "isFinal": False}


@app.post("/transcribe")
async def transcribe_audio(request: Request):
    return await process_upload(request, recognize_recording)


@app.post("/transcribe/partial")
async def transcribe_partial_audio(request: Request):
    return await process_upload(request, recognize_partial_recording)


async def process_upload(request, recognize):
    if app.state.model_status == "loading":
        raise HTTPException(503, "Whisper model is still loading.")
    if app.state.model_status != "ready":
        raise HTTPException(503, "Whisper model is unavailable.")

    lock = app.state.transcription_lock
    if lock.locked():
        raise HTTPException(409, "Another transcription request is in progress.")

    content_type, _ = parse_options_header(request.headers.get("content-type"))
    if content_type != b"multipart/form-data":
        raise HTTPException(400, "Send one audio file in the multipart field 'audio'.")

    received = 0

    async def receive_limited():
        nonlocal received
        message = await request.receive()
        if message["type"] == "http.disconnect":
            raise HTTPException(400, "Audio upload was interrupted.")
        received += len(message.get("body", b""))
        if received > MAX_REQUEST_BYTES:
            raise HTTPException(413, "Audio upload exceeds 5 MiB.")
        return message

    async with lock:
        bounded_request = Request(request.scope, receive_limited)
        async with bounded_request.form(max_files=1, max_fields=0) as form:
            audio = form.get("audio")
            if not isinstance(audio, UploadFile):
                raise HTTPException(400, "Send one audio file in the multipart field 'audio'.")
            if not audio.size:
                raise HTTPException(400, "The audio file is empty.")
            if audio.size > MAX_AUDIO_BYTES:
                raise HTTPException(413, "Audio upload exceeds 5 MiB.")

            try:
                return await run_in_threadpool(recognize, app.state.model, audio.file)
            except HTTPException:
                raise
            except Exception:
                logger.exception("Audio transcription failed.")
                raise HTTPException(500, "Audio transcription failed.") from None
