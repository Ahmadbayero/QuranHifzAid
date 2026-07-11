"""FastAPI WebSocket server for streaming Quran recitation inference.

Usage:
    uvicorn src.server:app --host 0.0.0.0 --port 8000
"""
import asyncio
import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from asr import ASR
from inference import AudioWindowBuffer, InferenceSession, StreamingConfig
from protocol import ClientControl, MessageType, SessionEvent, SessionState
from quran_index import QuranIndex

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger("quran_server")

ROOT = Path(__file__).resolve().parent.parent
CORRECTION_DIR = ROOT / "corrections"

_asr: ASR | None = None
_index: QuranIndex | None = None


def get_asr() -> ASR:
    global _asr
    if _asr is None:
        _asr = ASR("quran-ft")
    return _asr


def get_index() -> QuranIndex:
    global _index
    if _index is None:
        _index = QuranIndex()
    return _index


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Loading Quran index ...")
    get_index()
    logger.info("Loading ASR model ...")
    get_asr()
    logger.info("Server ready.")
    yield


app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health():
    return {"status": "ok", "model": "quran-ft"}


@app.get("/api/corrections/{surah}/{ayah}/{word_index}")
async def correction_clip(surah: int, ayah: int, word_index: int):
    clip = CORRECTION_DIR / f"{surah:03d}{ayah:03d}_{word_index:03d}.wav"
    if clip.exists():
        return FileResponse(clip, media_type="audio/wav")
    whole = ROOT / "000_versebyverse" / f"{surah:03d}{ayah:03d}.mp3"
    if whole.exists():
        return FileResponse(whole, media_type="audio/mpeg")
    return {"error": "correction audio not found"}


def _transcribe_sync(audio: np.ndarray) -> str:
    return get_asr().transcribe(audio)


async def _transcribe(audio: np.ndarray) -> str:
    return await asyncio.to_thread(_transcribe_sync, audio)


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    index = get_index()
    session = InferenceSession(index)
    config = StreamingConfig()
    audio_buffer = AudioWindowBuffer(config)
    epoch = 0
    transcribe_lock = asyncio.Lock()
    pending_job = None

    async def send_events(events: list[SessionEvent]) -> None:
        for event in events:
            await ws.send_json(event.to_dict())

    async def run_transcription(audio: np.ndarray, job_epoch: int, final: bool) -> None:
        nonlocal pending_job
        async with transcribe_lock:
            if session.epoch != job_epoch or session.state == SessionState.IDLE:
                return
            text = await _transcribe(audio)
            logger.debug("transcribed: %r (final=%s)", text, final)
            events = session.accept_hypothesis(job_epoch, text, final=final)
            if events:
                logger.debug("events: %s", [e.type.value for e in events])
            await send_events(events)
        pending_job = None

    try:
        while True:
            raw = await ws.receive()
            if raw.get("type") == "websocket.disconnect":
                break

            text_data = raw.get("text")
            bytes_data = raw.get("bytes")

            if text_data:
                msg = json.loads(text_data)
                logger.debug("control: %s", msg)
                try:
                    control = ClientControl.from_dict(msg)
                except ValueError as exc:
                    await ws.send_json({"type": "error", "detail": str(exc)})
                    continue

                if control.action == "start":
                    epoch += 1
                    audio_buffer.reset()
                    events = session.start(epoch)
                    logger.info("session started, epoch=%d", epoch)
                    await send_events(events)
                elif control.action == "stop":
                    events = session.stop()
                    await send_events(events)
                elif control.action == "correction_ended":
                    events = session.correction_ended(control.epoch)
                    await send_events(events)
                elif control.action == "reset":
                    epoch += 1
                    audio_buffer.reset()
                    session.tracker.reset()
                    session.stabilizer.reset()
                    events = session.start(epoch)
                    await send_events(events)

            elif bytes_data:
                if session.state == SessionState.IDLE:
                    continue
                job = audio_buffer.push_pcm16(bytes_data, session.epoch)
                if job is None:
                    continue
                logger.debug("audio job: epoch=%d final=%s samples=%d", job.epoch, job.final, len(job.audio))
                if pending_job and not pending_job.done():
                    pending_job.cancel()
                pending_job = asyncio.create_task(
                    run_transcription(job.audio, job.epoch, job.final)
                )

    except WebSocketDisconnect:
        logger.info("Client disconnected")
    except Exception as exc:
        logger.exception("WebSocket error: %s", exc)
        try:
            await ws.send_json({"type": "error", "detail": str(exc)})
        except Exception:
            pass
