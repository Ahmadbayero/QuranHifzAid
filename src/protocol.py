from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class SessionState(StrEnum):
    IDLE = "idle"
    LISTENING = "listening"
    DETECTING = "detecting"
    LOCKED = "locked"
    CORRECTING = "correcting"
    LOST = "lost"


class MessageType(StrEnum):
    READY = "ready"
    STATE = "state"
    POSITION = "position"
    SUSPECTED_MISTAKE = "suspected_mistake"
    CONFIRMED_MISTAKE = "confirmed_mistake"
    SKIP = "skip"
    REPETITION = "repetition"
    HESITATION = "hesitation"
    CORRECTION = "correction"
    NOISE = "noise"
    ERROR = "error"


@dataclass(frozen=True)
class SessionEvent:
    type: MessageType
    epoch: int
    sequence: int
    state: SessionState
    payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["type"] = self.type.value
        result["state"] = self.state.value
        return result


@dataclass(frozen=True)
class ClientControl:
    action: str
    epoch: int
    sample_rate: int = 16000
    resume_position: int | None = None

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "ClientControl":
        action = str(value.get("action", ""))
        if action not in {"start", "stop", "correction_ended", "reset"}:
            raise ValueError(f"unsupported action: {action}")
        epoch = int(value.get("epoch", 0))
        sample_rate = int(value.get("sample_rate", 16000))
        if sample_rate != 16000:
            raise ValueError("audio must be mono PCM16 at 16000 Hz")
        resume_position = value.get("resume_position")
        if resume_position is not None:
            resume_position = int(resume_position)
        return cls(action=action, epoch=epoch, sample_rate=sample_rate, resume_position=resume_position)
