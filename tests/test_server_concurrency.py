import asyncio
import json
import sys
import threading
import time
import types
from types import SimpleNamespace
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

jose_stub = types.ModuleType("jose")
jose_stub.jwt = SimpleNamespace(decode=lambda *args, **kwargs: {})
jose_stub.JWTError = Exception
sys.modules.setdefault("jose", jose_stub)

faster_whisper_stub = types.ModuleType("faster_whisper")
faster_whisper_stub.WhisperModel = object
sys.modules.setdefault("faster_whisper", faster_whisper_stub)

import server


def test_shared_asr_concurrency_is_bounded(monkeypatch):
    active = 0
    peak = 0
    guard = threading.Lock()

    def fake_transcribe(audio):
        nonlocal active, peak
        with guard:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with guard:
            active -= 1
        return str(len(audio))

    async def run():
        server._asr_semaphore = asyncio.Semaphore(1)
        results = await asyncio.gather(
            server._transcribe(np.zeros(10, dtype=np.float32)),
            server._transcribe(np.zeros(20, dtype=np.float32)),
        )
        return results

    monkeypatch.setattr(server, "_transcribe_sync", fake_transcribe)
    assert asyncio.run(run()) == ["10", "20"]
    assert peak == 1


def test_websocket_queues_final_job_while_partial_is_running(monkeypatch):
    started = threading.Event()
    release = threading.Event()

    class FakeBuffer:
        def __init__(self, config):
            self.calls = 0

        def reset(self):
            self.calls = 0

        def push_pcm16(self, data, epoch, locked=False):
            self.calls += 1
            if self.calls == 1:
                return server.AudioJob(epoch, np.zeros(1, dtype=np.float32), False, time.monotonic())
            if self.calls == 2:
                return server.AudioJob(epoch, np.zeros(2, dtype=np.float32), True, time.monotonic())
            return None

        def flush(self, epoch):
            return None

    class FakeSession:
        def __init__(self, index, epoch=0):
            self.epoch = epoch
            self.sequence = 0
            self.state = server.SessionState.IDLE
            self.tracker = SimpleNamespace(reset=lambda: None)
            self.stabilizer = SimpleNamespace(reset=lambda: None)
            self.settings = SimpleNamespace(mode=server.SessionMode.NORMAL)

        def _event(self, message_type, payload):
            self.sequence += 1
            return server.SessionEvent(message_type, self.epoch, self.sequence, self.state, payload)

        def start(self, epoch, resume_position=None, settings=None, resume=None):
            self.epoch = epoch
            self.sequence = 0
            self.state = server.SessionState.LISTENING
            if settings is not None:
                self.settings = settings
            return [self._event(server.MessageType.STATE, {"detail": "listening"})]

        def stop(self):
            self.state = server.SessionState.IDLE
            return [self._event(server.MessageType.STATE, {"detail": "stopped"})]

        def accept_hypothesis(self, epoch, text, final=False):
            self.epoch = epoch
            if final:
                self.state = server.SessionState.LOCKED
                return [self._event(server.MessageType.POSITION, {"detail": "locked"})]
            self.state = server.SessionState.DETECTING
            return [self._event(server.MessageType.STATE, {"detail": "detecting"})]

        def correction_ended(self, epoch):
            return []

        def app_recitation_ended(self, epoch):
            return []

    async def fake_transcribe(audio):
        if len(audio) == 1:
            started.set()
            await asyncio.to_thread(release.wait, 1.0)
            return "partial"
        return "final"

    monkeypatch.setattr(server, "verify_token", lambda token: {"sub": "user", "sid": "session", "sec": 600})
    monkeypatch.setattr(server, "get_index", lambda: object())
    monkeypatch.setattr(server, "get_asr", lambda: object())
    monkeypatch.setattr(server, "AudioWindowBuffer", FakeBuffer)
    monkeypatch.setattr(server, "InferenceSession", FakeSession)
    monkeypatch.setattr(server, "_transcribe", fake_transcribe)

    with TestClient(server.app) as client:
        with client.websocket_connect("/ws?token=test-token") as ws:
            ws.send_text(json.dumps({"action": "start", "epoch": 1, "sample_rate": 16000}))
            assert ws.receive_json()["payload"]["detail"] == "listening"

            ws.send_bytes(b"first")
            assert started.wait(1.0)
            ws.send_bytes(b"second")
            release.set()

            detecting = ws.receive_json()
            locked = ws.receive_json()

    assert detecting["type"] == "state"
    assert detecting["payload"]["detail"] == "detecting"
    assert locked["type"] == "position"
    assert locked["state"] == server.SessionState.LOCKED.value
