import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from inference import InferenceSession
from protocol import (
    ClientControl,
    MessageType,
    ResumeContext,
    SessionMode,
    SessionSettings,
    SessionState,
)
from quran_index import QuranIndex


@pytest.fixture(scope="module")
def index() -> QuranIndex:
    return QuranIndex()


def _verse_words(index: QuranIndex, surah: int, ayah: int) -> str:
    verse = next(v for v in index.verses if v["surah"] == surah and v["ayah"] == ayah)
    return verse["norm"]


def _interactive_settings(**kwargs) -> SessionSettings:
    return SessionSettings(
        mode=SessionMode.INTERACTIVE, auto_detect=False, start_surah=112, start_ayah=1, **kwargs
    )


# ------------------------------------------------------------------ protocol
def test_control_parses_mode_settings_and_resume():
    control = ClientControl.from_dict(
        {
            "action": "start",
            "epoch": 3,
            "settings": {
                "mode": "quiz",
                "range_type": "juz",
                "range_start": 1,
                "range_end": 2,
                "passage_ayahs": 3,
            },
        }
    )
    assert control.settings.mode == SessionMode.QUIZ
    assert control.settings.range_type == "juz"
    assert control.settings.range_end == 2
    assert control.settings.passage_ayahs == 3

    control = ClientControl.from_dict(
        {
            "action": "start",
            "epoch": 4,
            "resume": {
                "settings": {"mode": "interactive", "auto_detect": False, "start_surah": 112, "start_ayah": 1},
                "position": 100,
                "phase": "user",
                "round_progress": 0,
            },
        }
    )
    assert control.resume.settings.mode == SessionMode.INTERACTIVE
    assert control.resume.position == 100
    assert control.resume.phase == "user"


def test_control_rejects_bad_mode_config():
    with pytest.raises(ValueError, match="unsupported session mode"):
        ClientControl.from_dict({"action": "start", "settings": {"mode": "chaos"}})
    with pytest.raises(ValueError, match="ordered"):
        ClientControl.from_dict(
            {"action": "start", "settings": {"mode": "quiz", "range_type": "juz", "range_start": 5, "range_end": 2}}
        )
    with pytest.raises(ValueError, match="starting surah"):
        ClientControl.from_dict({"action": "start", "settings": {"mode": "interactive", "auto_detect": False}})
    with pytest.raises(ValueError, match="unsupported action"):
        ClientControl.from_dict({"action": "explode"})


def test_app_recitation_ended_action_accepted():
    control = ClientControl.from_dict({"action": "app_recitation_ended", "epoch": 2})
    assert control.action == "app_recitation_ended"


# ------------------------------------------------------------------ normal
def test_normal_auto_detect_unchanged(index):
    session = InferenceSession(index)
    events = session.start(1)
    assert session.settings.mode == SessionMode.NORMAL
    assert events[0].type == MessageType.STATE
    assert session.state == SessionState.LISTENING


def test_normal_selected_start_locks_at_location(index):
    session = InferenceSession(index)
    settings = SessionSettings(mode=SessionMode.NORMAL, auto_detect=False, start_surah=55, start_ayah=1)
    events = session.start(1, settings=settings)
    position = next(e for e in events if e.type == MessageType.POSITION)
    assert position.payload["surah"] == 55
    assert position.payload["ayah"] == 1
    assert session.state == SessionState.LOCKED
    assert session.tracker.pos == index.flat_index_at(55, 1)


# ------------------------------------------------------------------ interactive
def test_interactive_user_first_then_app_turn(index):
    session = InferenceSession(index)
    session.start(1, settings=_interactive_settings(starter="user"))
    assert session.state == SessionState.LOCKED

    events = session.accept_hypothesis(1, _verse_words(index, 112, 1), final=True)
    app_event = next((e for e in events if e.type == MessageType.APP_RECITATION), None)
    assert app_event is not None
    assert app_event.payload["surah"] == 112
    assert app_event.payload["ayah"] == 2
    # App turns play the whole ayah as its ordered clips (single clip here:
    # 112:2 is short, so one clip covers it entirely).
    assert app_event.payload["audio_urls"] == ["/api/corrections/112/2/0"]
    assert "audio_url" not in app_event.payload
    assert app_event.state == SessionState.APP_RECITING
    assert session.state == SessionState.APP_RECITING

    # During app recitation, hypotheses are ignored.
    assert session.accept_hypothesis(1, _verse_words(index, 112, 2), final=True) == []

    ack = session.app_recitation_ended(1)
    assert any(e.type == MessageType.STATE and e.payload["detail"] == "user_turn" for e in ack)
    position = next(e for e in ack if e.type == MessageType.POSITION)
    # Alternating: user recited 112:1, app recited 112:2, user resumes at 112:3.
    assert position.payload["surah"] == 112 and position.payload["ayah"] == 3
    assert session.state == SessionState.LOCKED
    assert session.tracker.pos == index.flat_index_at(112, 3)


def test_interactive_app_first(index):
    session = InferenceSession(index)
    events = session.start(1, settings=_interactive_settings(starter="app"))
    assert events[0].type == MessageType.APP_RECITATION
    assert events[0].payload["surah"] == 112 and events[0].payload["ayah"] == 1
    assert session.state == SessionState.APP_RECITING

    # stale epoch ack is ignored
    assert session.app_recitation_ended(99) == []
    ack = session.app_recitation_ended(1)
    position = next(e for e in ack if e.type == MessageType.POSITION)
    assert position.payload["ayah"] == 2


def test_interactive_correction_defers_turn_completion(index):
    session = InferenceSession(index)
    session.start(1, settings=_interactive_settings(starter="user"))
    wrong = _verse_words(index, 112, 1).replace("احد", "قل قل قل", 1)
    events = session.accept_hypothesis(1, wrong, final=True)
    if any(e.type == MessageType.CORRECTION for e in events):
        assert session.state == SessionState.CORRECTING
        assert not any(e.type == MessageType.APP_RECITATION for e in events)


# ------------------------------------------------------------------ teacher
def _teacher_settings(**kwargs) -> SessionSettings:
    options = {"start_surah": 112, "start_ayah": 1, **kwargs}
    return SessionSettings(mode=SessionMode.TEACHER, auto_detect=False, **options)


def test_teacher_requires_start_location():
    with pytest.raises(ValueError, match="teacher mode requires a starting surah"):
        ClientControl.from_dict({"action": "start", "settings": {"mode": "teacher", "auto_detect": False}})


def test_show_verse_setting_round_trips():
    control = ClientControl.from_dict(
        {"action": "start", "settings": {"mode": "teacher", "start_surah": 112, "start_ayah": 1, "show_verse": False}}
    )
    assert control.settings.show_verse is False
    # Default stays on for learners.
    control = ClientControl.from_dict(
        {"action": "start", "settings": {"mode": "teacher", "start_surah": 112, "start_ayah": 1}}
    )
    assert control.settings.show_verse is True


def test_teacher_app_recites_then_user_repeats_same_ayah(index):
    session = InferenceSession(index)
    events = session.start(1, settings=_teacher_settings())
    prompt = events[0]
    assert prompt.type == MessageType.APP_RECITATION
    assert prompt.payload["surah"] == 112 and prompt.payload["ayah"] == 1
    assert prompt.payload["detail"] == "teacher"
    assert prompt.payload["audio_urls"]
    assert session.state == SessionState.APP_RECITING

    # Unlike interactive mode, the user repeats the SAME ayah they just heard.
    # The lock skips the basmala prefix the index adds to surah openers —
    # users repeat the ayah content, not necessarily the basmala.
    ack = session.app_recitation_ended(1)
    assert any(e.type == MessageType.STATE and e.payload["detail"] == "user_turn" for e in ack)
    position = next(e for e in ack if e.type == MessageType.POSITION)
    assert position.payload["surah"] == 112 and position.payload["ayah"] == 1
    assert session.tracker.pos == index.flat_index_at(112, 1) + 4

    # Correct repetition: the app moves on and recites the NEXT ayah.
    events = session.accept_hypothesis(1, _verse_words(index, 112, 1), final=True)
    app_event = next((e for e in events if e.type == MessageType.APP_RECITATION), None)
    assert app_event is not None
    assert app_event.payload["surah"] == 112 and app_event.payload["ayah"] == 2
    assert app_event.payload["detail"] == "teacher"
    assert session.state == SessionState.APP_RECITING


def test_teacher_repeat_without_basmala_passes(index):
    session = InferenceSession(index)
    session.start(1, settings=_teacher_settings())
    session.app_recitation_ended(1)
    events = session.accept_hypothesis(1, "قل هو الله احد", final=True)
    app_event = next((e for e in events if e.type == MessageType.APP_RECITATION), None)
    assert app_event is not None
    assert app_event.payload["ayah"] == 2


def test_teacher_repeat_with_istiatha_preamble_passes(index):
    # A natural preamble must not derail the session — muraja'ah survives it
    # via detection gates; teacher mode via the end-of-utterance verdict.
    session = InferenceSession(index)
    session.start(1, settings=_teacher_settings())
    session.app_recitation_ended(1)
    events = session.accept_hypothesis(
        1, "اعوذ بالله من الشيطان الرجيم بسم الله الرحمن الرحيم قل هو الله احد", final=True
    )
    app_event = next((e for e in events if e.type == MessageType.APP_RECITATION), None)
    assert app_event is not None
    assert app_event.payload["surah"] == 112 and app_event.payload["ayah"] == 2


def test_teacher_partial_repeat_resumes_without_replay(index):
    session = InferenceSession(index)
    session.start(1, settings=_teacher_settings(start_surah=2, start_ayah=2))
    session.app_recitation_ended(1)
    # First half of 2:2 — no mistake, just unfinished: resume, don't replay.
    events = session.accept_hypothesis(1, "ذلك الكتاب لا ريب", final=True)
    assert not any(e.type == MessageType.APP_RECITATION for e in events)
    assert session.state == SessionState.LOCKED
    # Finishing the ayah advances to the app's next recitation.
    events = session.accept_hypothesis(1, "فيه هدي للمتقين", final=True)
    app_event = next((e for e in events if e.type == MessageType.APP_RECITATION), None)
    assert app_event is not None
    assert app_event.payload["surah"] == 2 and app_event.payload["ayah"] == 3


def test_teacher_basmala_only_ayah(index):
    # 1:1 is entirely the basmala — the content-start skip must not apply.
    session = InferenceSession(index)
    session.start(1, settings=_teacher_settings(start_surah=1, start_ayah=1))
    session.app_recitation_ended(1)
    assert session.tracker.pos == index.flat_index_at(1, 1)
    events = session.accept_hypothesis(1, "بسم الله الرحمن الرحيم", final=True)
    app_event = next((e for e in events if e.type == MessageType.APP_RECITATION), None)
    assert app_event is not None
    assert app_event.payload["surah"] == 1 and app_event.payload["ayah"] == 2


def test_teacher_mistake_replays_ayah_instead_of_word_correction(index):
    session = InferenceSession(index)
    session.start(1, settings=_teacher_settings())
    session.app_recitation_ended(1)

    # A confirmed mistake needs two consecutive unmatched words at the same
    # position (MISTAKE_CONFIRM) — one wrong word only raises a suspicion.
    wrong = _verse_words(index, 112, 1).replace("احد", "زيد بكر", 1)
    events = session.accept_hypothesis(1, wrong, final=True)
    assert any(e.type == MessageType.SUSPECTED_MISTAKE for e in events)
    events = session.accept_hypothesis(1, "زيد بكر", final=True)
    replay = next((e for e in events if e.type == MessageType.APP_RECITATION), None)
    assert replay is not None
    assert replay.payload["surah"] == 112 and replay.payload["ayah"] == 1
    # Teacher mode never uses word-window correction clips.
    assert not any(e.type == MessageType.CORRECTION for e in events)
    assert session.state == SessionState.APP_RECITING

    # After the replay the user repeats the same ayah again (content start,
    # basmala skipped).
    ack = session.app_recitation_ended(1)
    position = next(e for e in ack if e.type == MessageType.POSITION)
    assert position.payload["ayah"] == 1
    assert session.tracker.pos == index.flat_index_at(112, 1) + 4

    # Getting it right afterwards advances to the next ayah.
    events = session.accept_hypothesis(1, _verse_words(index, 112, 1), final=True)
    app_event = next((e for e in events if e.type == MessageType.APP_RECITATION), None)
    assert app_event is not None
    assert app_event.payload["ayah"] == 2


def test_teacher_resume_phases(index):
    settings = _teacher_settings()
    session = InferenceSession(index)
    resume = ResumeContext(settings=settings, position=index.flat_index_at(112, 2), phase="app")
    events = session.start(5, resume=resume)
    assert events[0].type == MessageType.APP_RECITATION
    assert events[0].payload["ayah"] == 2
    assert events[0].payload["detail"] == "teacher"

    session = InferenceSession(index)
    resume = ResumeContext(settings=settings, position=index.flat_index_at(112, 2), phase="user")
    events = session.start(5, resume=resume)
    position = next(e for e in events if e.type == MessageType.POSITION)
    assert position.payload["ayah"] == 2
    assert session.state == SessionState.LOCKED


# ------------------------------------------------------------------ quiz
def test_quiz_prompt_then_fixed_passage_then_next_round(index):
    session = InferenceSession(index)
    settings = SessionSettings(
        mode=SessionMode.QUIZ, range_type="surah", range_start=112, range_end=112, passage_ayahs=1
    )
    events = session.start(1, settings=settings)
    prompt = next(e for e in events if e.type == MessageType.APP_RECITATION)
    assert prompt.payload["surah"] == 112
    assert 1 <= prompt.payload["ayah"] <= 3  # prompt must leave one ayah
    assert prompt.payload["range"] == {"type": "surah", "start": 112, "end": 112}
    assert session.state == SessionState.APP_RECITING

    ack = session.app_recitation_ended(1)
    user_position = next(e for e in ack if e.type == MessageType.POSITION)
    user_ayah = user_position.payload["ayah"]
    assert user_ayah == prompt.payload["ayah"] + 1

    events = session.accept_hypothesis(1, _verse_words(index, 112, user_ayah), final=True)
    next_prompt = next((e for e in events if e.type == MessageType.APP_RECITATION), None)
    assert next_prompt is not None  # new round begins automatically
    assert next_prompt.payload["surah"] == 112
    assert session.state == SessionState.APP_RECITING


def test_quiz_juz_range_and_short_range_validation(index):
    session = InferenceSession(index)
    settings = SessionSettings(
        mode=SessionMode.QUIZ, range_type="juz", range_start=30, range_end=30, passage_ayahs=3
    )
    events = session.start(1, settings=settings)
    prompt = next(e for e in events if e.type == MessageType.APP_RECITATION)
    assert prompt.payload["surah"] >= 78
    assert prompt.payload["range"]["type"] == "juz"

    too_short = SessionSettings(
        mode=SessionMode.QUIZ, range_type="surah", range_start=1, range_end=1, passage_ayahs=7
    )
    session2 = InferenceSession(index)
    with pytest.raises(ValueError, match="too short"):
        session2.start(1, settings=too_short)


def test_quiz_resume_user_phase(index):
    session = InferenceSession(index)
    settings = SessionSettings(
        mode=SessionMode.QUIZ, range_type="surah", range_start=112, range_end=112, passage_ayahs=2
    )
    resume = ResumeContext(settings=settings, position=index.flat_index_at(112, 3), phase="user", round_progress=1)
    events = session.start(5, resume=resume)
    position = next(e for e in events if e.type == MessageType.POSITION)
    assert position.payload["surah"] == 112 and position.payload["ayah"] == 3
    assert session.state == SessionState.LOCKED


def test_app_recitation_prefers_r2_clip_playlist_when_configured(index, monkeypatch):
    import inference

    monkeypatch.setattr(
        inference,
        "whole_ayah_clip_urls",
        lambda surah, ayah: [
            f"https://r2.example/{surah:03d}{ayah:03d}_000.wav",
            f"https://r2.example/{surah:03d}{ayah:03d}_001.wav",
        ],
    )
    session = InferenceSession(index)
    events = session.start(1, settings=_interactive_settings(starter="app"))
    assert events[0].payload["audio_urls"] == [
        "https://r2.example/112001_000.wav",
        "https://r2.example/112001_001.wav",
    ]


def test_long_ayah_uses_all_its_clips_in_order(monkeypatch):
    import r2

    fake_manifest = {
        "entries": {
            "2:255": {
                "clips": [
                    {"file": "002255_002.wav", "word_start_index": 14, "word_end_index": 30},
                    {"file": "002255_000.wav", "word_start_index": 0, "word_end_index": 5},
                    {"file": "002255_001.wav", "word_start_index": 6, "word_end_index": 13},
                ]
            }
        }
    }
    monkeypatch.setattr(r2, "_manifest", lambda: fake_manifest)
    clips = r2.ayah_clips(2, 255)
    assert [c["file"] for c in clips] == ["002255_000.wav", "002255_001.wav", "002255_002.wav"]

    # Local fallback (R2 unconfigured): one URL per clip, in playback order.
    import inference

    urls = inference._whole_ayah_audio_urls(2, 255)
    assert urls == ["/api/corrections/2/255/0", "/api/corrections/2/255/6", "/api/corrections/2/255/14"]


def test_correction_still_uses_word_window_clip(index, monkeypatch):
    import inference

    monkeypatch.setattr(
        inference,
        "correction_clip_url",
        lambda surah, ayah, word_index: f"https://r2.example/{surah:03d}{ayah:03d}_w{word_index}.wav",
    )
    session = InferenceSession(index)
    session.start(1, settings=SessionSettings(mode=SessionMode.NORMAL, auto_detect=False, start_surah=55, start_ayah=1))
    events = session.accept_hypothesis(1, "قل قل قل قل", final=True)
    correction = next((e for e in events if e.type == MessageType.CORRECTION), None)
    if correction is not None:
        assert "_w" in correction.payload["audio_url"]
        assert correction.payload["audio_url"].endswith(".wav")


def test_quiz_resume_app_phase_replays_prompt(index):
    session = InferenceSession(index)
    settings = SessionSettings(
        mode=SessionMode.QUIZ, range_type="surah", range_start=112, range_end=112, passage_ayahs=1
    )
    resume = ResumeContext(settings=settings, position=index.flat_index_at(112, 2), phase="app")
    events = session.start(5, resume=resume)
    assert events[0].type == MessageType.APP_RECITATION
    assert events[0].payload["surah"] == 112 and events[0].payload["ayah"] == 2
    assert session.state == SessionState.APP_RECITING


def test_quiz_resume_app_phase_restores_full_passage(index):
    session = InferenceSession(index)
    settings = SessionSettings(
        mode=SessionMode.QUIZ, range_type="surah", range_start=112, range_end=112, passage_ayahs=2
    )
    resume = ResumeContext(settings=settings, position=index.flat_index_at(112, 1), phase="app")
    session.start(5, resume=resume)
    session.app_recitation_ended(5)
    # First completed ayah must not trigger a new round — one ayah remains.
    events = session.accept_hypothesis(5, _verse_words(index, 112, 2), final=True)
    assert not any(e.type == MessageType.APP_RECITATION for e in events)
    assert session.state == SessionState.LOCKED
    # Second completed ayah finishes the round.
    events = session.accept_hypothesis(5, _verse_words(index, 112, 3), final=True)
    assert any(e.type == MessageType.APP_RECITATION for e in events)
