"""FastAPI WebSocket server for streaming Quran recitation inference.

Usage:
    uvicorn src.server:app --host 0.0.0.0 --port 8000
"""
import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import httpx
import numpy as np
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from jose import jwt, JWTError

from asr import ASR
from inference import AudioJob, AudioWindowBuffer, InferenceSession, StreamingConfig
from protocol import ClientControl, MessageType, SessionEvent, SessionMode, SessionState
from quran_index import QuranIndex

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger("quran_server")

ROOT = Path(__file__).resolve().parent.parent
CORRECTION_DIR = ROOT / "corrections"
MANIFEST_PATH = ROOT / "data" / "word_timings.json"

_clip_manifest: dict | None = None


def _load_manifest() -> dict:
    global _clip_manifest
    if _clip_manifest is None:
        if MANIFEST_PATH.exists():
            _clip_manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        else:
            _clip_manifest = {}
    return _clip_manifest


def _resolve_clip(surah: int, ayah: int, word_index: int) -> Path | None:
    manifest = _load_manifest()
    entry = manifest.get("entries", {}).get(f"{surah}:{ayah}")
    if not entry or "clips" not in entry:
        clip = CORRECTION_DIR / f"{surah:03d}{ayah:03d}_000.wav"
        return clip if clip.exists() else None
    for clip_info in entry["clips"]:
        if clip_info["word_start_index"] <= word_index <= clip_info["word_end_index"]:
            clip = CORRECTION_DIR / clip_info["file"]
            return clip if clip.exists() else None
    fallback = CORRECTION_DIR / f"{surah:03d}{ayah:03d}_000.wav"
    return fallback if fallback.exists() else None

DEFAULT_INFERENCE_TOKEN_SECRET = "change-me-in-production"
INFERENCE_TOKEN_SECRET = os.environ.get("INFERENCE_TOKEN_SECRET", DEFAULT_INFERENCE_TOKEN_SECRET)
APP_API_URL = os.environ.get("APP_API_URL", "http://localhost:8001")
APP_API_AUTH_TOKEN = os.environ.get("APP_API_AUTH_TOKEN", "")
ASR_MODEL_NAME = os.environ.get("ASR_MODEL", "quran-ft")

_asr: ASR | None = None
_index: QuranIndex | None = None
_asr_semaphore = asyncio.Semaphore(max(1, int(os.environ.get("ASR_MAX_CONCURRENCY", "1"))))
_active_sessions = 0
MAX_AUDIO_CHUNK_BYTES = int(os.environ.get("MAX_AUDIO_CHUNK_BYTES", "65536"))
NOISE_INTERVAL_SECONDS = float(os.environ.get("NOISE_INTERVAL_SECONDS", "0.25"))
SERVER_BUILD = "2026-07-14-events-v2"


def verify_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, INFERENCE_TOKEN_SECRET, algorithms=["HS256"])
    except JWTError:
        return None


async def report_usage(user_id: str, session_id: str, seconds: int) -> None:
    if not APP_API_AUTH_TOKEN:
        logger.warning("Skipping usage report: APP_API_AUTH_TOKEN is not set (session=%s seconds=%d)", session_id, seconds)
        return
    if seconds <= 0:
        return
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                f"{APP_API_URL}/api/inference/usage",
                json={"session_id": session_id, "seconds": seconds},
                headers={"Authorization": f"Bearer {APP_API_AUTH_TOKEN}"},
            )
            logger.info("Usage reported: session=%s seconds=%d status=%d", session_id, seconds, resp.status_code)
    except Exception as exc:
        logger.warning("Failed to report usage: %s", exc)


def get_asr() -> ASR:
    global _asr
    if _asr is None:
        _asr = ASR(ASR_MODEL_NAME)
    return _asr


def get_index() -> QuranIndex:
    global _index
    if _index is None:
        _index = QuranIndex()
    return _index


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Server build: %s", SERVER_BUILD)
    if INFERENCE_TOKEN_SECRET == DEFAULT_INFERENCE_TOKEN_SECRET:
        logger.warning("INFERENCE_TOKEN_SECRET is using the default value; inference tokens minted by the app API will be rejected unless both services share the same secret.")
    logger.info("App API URL: %s", APP_API_URL)
    logger.info("Configured ASR model: %s", ASR_MODEL_NAME)
    if not APP_API_AUTH_TOKEN:
        logger.warning("APP_API_AUTH_TOKEN is not set; usage reporting is disabled.")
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


@app.get("/ping")
@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "build": SERVER_BUILD,
        "model": ASR_MODEL_NAME,
        "active_sessions": _active_sessions,
        "auth": {
            "inference_token_secret_configured": INFERENCE_TOKEN_SECRET != DEFAULT_INFERENCE_TOKEN_SECRET,
            "app_api_url": APP_API_URL,
            "app_api_auth_configured": bool(APP_API_AUTH_TOKEN),
        },
    }


@app.get("/api/corrections/{surah}/{ayah}/{word_index}")
async def correction_clip(surah: int, ayah: int, word_index: int):
    clip = _resolve_clip(surah, ayah, word_index)
    if clip and clip.exists():
        return FileResponse(clip, media_type="audio/wav")
    whole = ROOT / "000_versebyverse" / f"{surah:03d}{ayah:03d}.mp3"
    if whole.exists():
        return FileResponse(whole, media_type="audio/mpeg")
    raise HTTPException(status_code=404, detail="correction audio not found")


@app.get("/api/quran/metadata")
async def quran_metadata():
    index = get_index()
    return {"surahs": index.surah_summaries(), "juz": index.juz_summaries()}


@app.get("/api/quran/surahs/{surah}/ayahs")
async def quran_surah_ayahs(surah: int):
    try:
        return {"surah": surah, "ayahs": get_index().surah_ayahs(surah)}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _transcribe_sync(audio: np.ndarray) -> str:
    return get_asr().transcribe(audio)


async def _transcribe(audio: np.ndarray) -> str:
    async with _asr_semaphore:
        worker = asyncio.create_task(asyncio.to_thread(_transcribe_sync, audio))
        try:
            return await asyncio.shield(worker)
        except asyncio.CancelledError:
            await worker
            raise


@app.websocket("/ws")
async def websocket_endpoint(
    ws: WebSocket,
    token: str = Query(default=""),
):
    global _active_sessions

    if not token:
        await ws.close(code=4401, reason="Missing inference token")
        return
    claims = verify_token(token)
    if not claims:
        await ws.close(code=4403, reason="Invalid or expired inference token")
        return

    user_id = claims.get("sub", "")
    session_id = claims.get("sid", "")
    allowed_seconds = claims.get("sec", 0)
    listening_start: float | None = None

    await ws.accept()
    _active_sessions += 1
    index = get_index()
    session = InferenceSession(index)
    config = StreamingConfig()
    audio_buffer = AudioWindowBuffer(config)
    epoch = 0
    last_noise_sent = 0.0
    transcribe_lock = asyncio.Lock()
    pending_job = None
    queued_job = None

    async def send_events(events: list[SessionEvent]) -> None:
        for event in events:
            logger.info("sending event: type=%s state=%s epoch=%d sequence=%d", event.type.value, event.state.value, event.epoch, event.sequence)
            await ws.send_json(event.to_dict())

    async def schedule_transcription(job: AudioJob) -> None:
        nonlocal pending_job, queued_job
        if pending_job and not pending_job.done():
            if job.final or queued_job is None or not queued_job.final:
                queued_job = job
                logger.debug("queued audio job: epoch=%d final=%s samples=%d", job.epoch, job.final, len(job.audio))
            return
        pending_job = asyncio.create_task(run_transcription(job))

    async def run_transcription(job: AudioJob) -> None:
        nonlocal pending_job, queued_job
        next_job = None
        try:
            async with transcribe_lock:
                if session.epoch != job.epoch or session.state in {
                    SessionState.IDLE,
                    SessionState.CORRECTING,
                    SessionState.APP_RECITING,
                }:
                    return
                text = await _transcribe(job.audio)
                if session.epoch != job.epoch or session.state in {
                    SessionState.IDLE,
                    SessionState.CORRECTING,
                    SessionState.APP_RECITING,
                }:
                    return
                logger.debug("transcribed: %r (final=%s)", text, job.final)
                events = session.accept_hypothesis(job.epoch, text, final=job.final)
                logger.info("inference events: %s", [e.type.value for e in events])
                await send_events(events)
        finally:
            if queued_job is not None:
                candidate = queued_job
                queued_job = None
                if session.epoch == candidate.epoch and session.state not in {SessionState.IDLE, SessionState.CORRECTING}:
                    next_job = candidate
            pending_job = None
            if next_job is not None:
                pending_job = asyncio.create_task(run_transcription(next_job))

    try:
        while True:
            raw = await ws.receive()
            if raw.get("type") == "websocket.disconnect":
                break

            text_data = raw.get("text")
            bytes_data = raw.get("bytes")

            if listening_start is not None and int(time.monotonic() - listening_start) >= allowed_seconds:
                await ws.send_json({"type": "error", "detail": "Session quota exhausted"})
                await ws.close(code=4408, reason="Session quota exhausted")
                break

            if text_data:
                try:
                    msg = json.loads(text_data)
                    control = ClientControl.from_dict(msg)
                except (json.JSONDecodeError, ValueError) as exc:
                    await ws.send_json({"type": "error", "detail": str(exc)})
                    continue
                logger.debug("control: %s", msg)

                if control.action == "start":
                    epoch += 1
                    audio_buffer.reset()
                    queued_job = None
                    try:
                        events = session.start(
                            epoch,
                            resume_position=control.resume_position,
                            settings=control.settings,
                            resume=control.resume,
                        )
                    except ValueError as exc:
                        await ws.send_json({"type": "error", "detail": str(exc)})
                        continue
                    logger.info(
                        "session started, epoch=%d mode=%s resume_pos=%s",
                        epoch,
                        session.settings.mode,
                        control.resume_position,
                    )
                    listening_start = time.monotonic()
                    await send_events(events)
                elif control.action == "stop":
                    if listening_start is not None:
                        elapsed = int(time.monotonic() - listening_start)
                        listening_start = None
                        await report_usage(user_id, session_id, elapsed)
                    final_job = audio_buffer.flush(session.epoch)
                    if final_job is not None:
                        queued_job = None
                        if pending_job and not pending_job.done():
                            pending_job.cancel()
                            with suppress(asyncio.CancelledError):
                                await pending_job
                        await run_transcription(final_job)
                    events = session.stop()
                    await send_events(events)
                elif control.action == "correction_ended":
                    queued_job = None
                    audio_buffer.reset()
                    if pending_job and not pending_job.done():
                        pending_job.cancel()
                        with suppress(asyncio.CancelledError):
                            await pending_job
                    pending_job = None
                    events = session.correction_ended(control.epoch)
                    await send_events(events)
                elif control.action == "app_recitation_ended":
                    queued_job = None
                    audio_buffer.reset()
                    if pending_job and not pending_job.done():
                        pending_job.cancel()
                        with suppress(asyncio.CancelledError):
                            await pending_job
                    pending_job = None
                    events = session.app_recitation_ended(control.epoch)
                    await send_events(events)
                elif control.action == "reset":
                    epoch += 1
                    audio_buffer.reset()
                    queued_job = None
                    try:
                        events = session.start(epoch, settings=control.settings or session.settings)
                    except ValueError as exc:
                        await ws.send_json({"type": "error", "detail": str(exc)})
                        continue
                    await send_events(events)

            elif bytes_data:
                if session.state in {SessionState.IDLE, SessionState.APP_RECITING}:
                    continue
                if len(bytes_data) > MAX_AUDIO_CHUNK_BYTES:
                    await ws.send_json({"type": "error", "detail": "audio chunk is too large"})
                    continue
                job = audio_buffer.push_pcm16(
                    bytes_data, session.epoch, locked=getattr(session.tracker, "locked", False)
                )
                prob = getattr(audio_buffer, "speech_probability", None)
                now = time.monotonic()
                if prob is not None and now - last_noise_sent >= NOISE_INTERVAL_SECONDS:
                    last_noise_sent = now
                    await ws.send_json({
                        "type": MessageType.NOISE.value,
                        "epoch": session.epoch,
                        "speech_probability": round(prob, 3),
                    })
                if job is None:
                    continue
                logger.debug("audio job: epoch=%d final=%s samples=%d", job.epoch, job.final, len(job.audio))
                await schedule_transcription(job)

    except WebSocketDisconnect:
        logger.info("Client disconnected")
    except Exception as exc:
        logger.exception("WebSocket error: %s", exc)
        try:
            await ws.send_json({"type": "error", "detail": str(exc)})
        except Exception:
            pass
    finally:
        queued_job = None
        if pending_job and not pending_job.done():
            pending_job.cancel()
            with suppress(asyncio.CancelledError):
                await pending_job
        if listening_start is not None:
            elapsed = int(time.monotonic() - listening_start)
            await report_usage(user_id, session_id, elapsed)
        _active_sessions -= 1
