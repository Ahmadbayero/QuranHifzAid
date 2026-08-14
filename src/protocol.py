from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any, Literal


class SessionState(StrEnum):
    IDLE = "idle"
    LISTENING = "listening"
    DETECTING = "detecting"
    LOCKED = "locked"
    CORRECTING = "correcting"
    LOST = "lost"
    APP_RECITING = "app_reciting"


class SessionMode(StrEnum):
    NORMAL = "normal"
    INTERACTIVE = "interactive"
    QUIZ = "quiz"
    TEACHER = "teacher"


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
    APP_RECITATION = "app_recitation"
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
class SessionSettings:
    mode: SessionMode = SessionMode.NORMAL
    auto_detect: bool = True
    start_surah: int | None = None
    start_ayah: int | None = None
    starter: Literal["app", "user"] = "user"
    range_type: Literal["surah", "juz"] = "surah"
    range_start: int = 1
    range_end: int = 1
    passage_ayahs: int = 3
    show_verse: bool = True

    @classmethod
    def from_dict(cls, value: dict[str, Any] | None) -> "SessionSettings":
        if not value:
            return cls()
        try:
            mode = SessionMode(str(value.get("mode", SessionMode.NORMAL.value)))
        except ValueError as exc:
            raise ValueError(f"unsupported session mode: {value.get('mode')}") from exc
        starter = str(value.get("starter", "user"))
        if starter not in {"app", "user"}:
            raise ValueError("interactive starter must be 'app' or 'user'")
        range_type = str(value.get("range_type", "surah"))
        if range_type not in {"surah", "juz"}:
            raise ValueError("quiz range type must be 'surah' or 'juz'")
        settings = cls(
            mode=mode,
            auto_detect=bool(value.get("auto_detect", True)),
            start_surah=_optional_int(value, "start_surah"),
            start_ayah=_optional_int(value, "start_ayah"),
            starter=starter,
            range_type=range_type,
            range_start=int(value.get("range_start", 1)),
            range_end=int(value.get("range_end", 1)),
            passage_ayahs=int(value.get("passage_ayahs", 3)),
            show_verse=bool(value.get("show_verse", True)),
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        if self.mode == SessionMode.NORMAL:
            if self.auto_detect:
                return
            if self.start_surah is None or self.start_ayah is None:
                raise ValueError("normal mode requires a starting surah and ayah when auto-detect is off")
        elif self.mode in {SessionMode.INTERACTIVE, SessionMode.TEACHER}:
            if self.start_surah is None or self.start_ayah is None:
                raise ValueError(f"{self.mode.value} mode requires a starting surah and ayah")
        else:
            limit = 30 if self.range_type == "juz" else 114
            if self.range_start < 1 or self.range_end > limit or self.range_start > self.range_end:
                raise ValueError(f"quiz {self.range_type} range must be ordered and within 1..{limit}")
            if self.passage_ayahs < 1:
                raise ValueError("quiz passage length must be at least one ayah")

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["mode"] = self.mode.value
        return result


@dataclass(frozen=True)
class ResumeContext:
    settings: SessionSettings = field(default_factory=SessionSettings)
    position: int | None = None
    phase: Literal["user", "app"] = "user"
    round_progress: int = 0

    @classmethod
    def from_dict(cls, value: dict[str, Any] | None) -> "ResumeContext | None":
        if not value:
            return None
        phase = str(value.get("phase", "user"))
        if phase not in {"user", "app"}:
            raise ValueError("resume phase must be 'user' or 'app'")
        position = value.get("position")
        return cls(
            settings=SessionSettings.from_dict(value.get("settings")),
            position=int(position) if position is not None else None,
            phase=phase,
            round_progress=max(0, int(value.get("round_progress", 0))),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "settings": self.settings.to_dict(),
            "position": self.position,
            "phase": self.phase,
            "round_progress": self.round_progress,
        }


def _optional_int(value: dict[str, Any], key: str) -> int | None:
    raw = value.get(key)
    return int(raw) if raw is not None else None


@dataclass(frozen=True)
class ClientControl:
    action: str
    epoch: int
    sample_rate: int = 16000
    resume_position: int | None = None
    settings: SessionSettings | None = None
    resume: ResumeContext | None = None

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "ClientControl":
        action = str(value.get("action", ""))
        if action not in {"start", "stop", "correction_ended", "app_recitation_ended", "reset"}:
            raise ValueError(f"unsupported action: {action}")
        epoch = int(value.get("epoch", 0))
        sample_rate = int(value.get("sample_rate", 16000))
        if sample_rate != 16000:
            raise ValueError("audio must be mono PCM16 at 16000 Hz")
        resume_position = value.get("resume_position")
        if resume_position is not None:
            resume_position = int(resume_position)
        settings = value.get("settings")
        return cls(
            action=action,
            epoch=epoch,
            sample_rate=sample_rate,
            resume_position=resume_position,
            settings=SessionSettings.from_dict(settings) if settings is not None else None,
            resume=ResumeContext.from_dict(value.get("resume")),
        )
