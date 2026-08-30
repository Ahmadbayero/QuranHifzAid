import { useCallback, useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { AlertCircle, Loader2, Settings } from "lucide-react";
import { useWebSocket, useAudioCapture, useInternetQuality, type ControlExtra } from "./hooks/useWebSocket";
import { VerseDisplay } from "./components/VerseDisplay";
import { SubscriptionBar } from "./components/SubscriptionBar";
import { AuthScreen, type AuthMode } from "./components/AuthScreen";
import { OnboardingFlow } from "./components/OnboardingFlow";
import { AppLogo } from "./components/AppLogo";
import { WelcomeGuideModal } from "./components/WelcomeGuideModal";
import { StatusToasts } from "./components/StatusToasts";
import { UserMenu } from "./components/UserMenu";
import { ReadingSettingsModal } from "./components/ReadingSettingsModal";
import { SubscriptionModal } from "./components/SubscriptionModal";
import { SessionControls } from "./components/SessionControls";
import { SessionSettingsModal } from "./components/SessionSettingsModal";
import { SurahNavigator } from "./components/SurahNavigator";
import { useAuth } from "./hooks/useAuth";
import { getMe, requestInferenceSession, decodeJwtExp, QURAN_RECITERS, type Entitlement, type QuranReciterId } from "./lib/api";
import { QURAN_METADATA, fetchSurahAyahs, warmQuranData } from "./lib/quran";
import { defaultSettings } from "./lib/session";
import { t } from "./lib/i18n";
import type { QuranMetadata, ServerEvent, SessionMode, SessionSettings, SurahAyah, VersePayload } from "./types";

// Mic capture stays open during a session, but PCM is only streamed while the
// user is expected to be reciting — never during app playback or idle.
function recordingStateEnabled(state: string) {
  return state !== "idle" && state !== "app_reciting";
}

const INFERENCE_API_BASE = import.meta.env.VITE_API_BASE ?? window.location.origin;

function resolveAudioUrl(audioUrl?: string) {
  if (!audioUrl) return null;
  return new URL(audioUrl, INFERENCE_API_BASE).toString();
}

function versePayloadFromAyah(ayah: SurahAyah): VersePayload {
  return {
    surah: ayah.surah,
    surah_name: ayah.surah_name,
    ayah: ayah.ayah,
    text: ayah.text,
    word_index: -1,
    flat_index: ayah.start_flat_index,
  };
}

function storedMushafLocation(userId: string) {
  try {
    const value = JSON.parse(localStorage.getItem(`qha_mushaf_location_${userId}`) ?? "null") as {
      page?: number;
      surah?: number;
      ayah?: number;
    } | null;
    const surah = QURAN_METADATA.surahs.find((item) => item.number === value?.surah);
    if (surah && value?.ayah && value.ayah >= 1 && value.ayah <= surah.ayah_count) {
      return { page: value.page ?? 1, surah: surah.number, ayah: value.ayah };
    }
  } catch {}
  return { page: 1, surah: 1, ayah: 1 };
}

// 1-frame silent WAV used to bless the shared <audio> element during a user
// gesture so Safari allows later programmatic play() calls on it.
const SILENT_WAV =
  "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAIlYAAESsAAACABAAZGF0YQAAAAA=";


export default function App() {
  const verseByVerseView = window.location.pathname.replace(/\/+$/, "") === "/verse-by-verse";
  const { user, loading } = useAuth();
  const userId = user?.id;
  const [verse, setVerse] = useState<VersePayload | null>(null);
  const [issueVerse, setIssueVerse] = useState<VersePayload | null>(null);
  const [state, setState] = useState("idle");
  const [detectHint, setDetectHint] = useState<string | null>(null);
  const [turnHint, setTurnHint] = useState<string | null>(null);
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);
  const [entitlement, setEntitlement] = useState<Entitlement | null>(null);
  const [inferenceToken, setInferenceToken] = useState<string | null>(null);
  const [fetchingToken, setFetchingToken] = useState(false);
  const [pendingStart, setPendingStart] = useState(false);
  const [preparingLong, setPreparingLong] = useState(false);
  const [showSubscriptionModal, setShowSubscriptionModal] = useState(false);
  const [showWelcomeGuide, setShowWelcomeGuide] = useState(false);
  const [onboardingDone, setOnboardingDone] = useState(
    () => localStorage.getItem("qha_onboarding_done") === "1",
  );
  const [authMode, setAuthMode] = useState<AuthMode>("signin");

  const [mode, setMode] = useState<SessionMode>("normal");
  const [selectedMode, setSelectedMode] = useState<SessionMode | null>(null);
  const [pageBlurred, setPageBlurred] = useState(false);
  const [reciterId, setReciterId] = useState<QuranReciterId>(() => {
    const stored = Number(localStorage.getItem("qha_reciter_id"));
    return QURAN_RECITERS.some((reciter) => reciter.id === stored) ? stored as QuranReciterId : 10;
  });
  const [mobileChromeVisible, setMobileChromeVisible] = useState(true);
  const [settingsByMode, setSettingsByMode] = useState<Record<SessionMode, SessionSettings>>({
    normal: defaultSettings("normal"),
    interactive: defaultSettings("interactive"),
    quiz: defaultSettings("quiz"),
    teacher: defaultSettings("teacher"),
  });
  const [showModeSettings, setShowModeSettings] = useState(false);
  const [showReadingSettings, setShowReadingSettings] = useState(false);
  const [showNavigator, setShowNavigator] = useState(false);
  // Static bundled metadata — always available synchronously (no API wait).
  const metadata: QuranMetadata = QURAN_METADATA;
  const [previewVerse, setPreviewVerse] = useState<VersePayload | null>(null);
  const [readingVerse, setReadingVerse] = useState<VersePayload | null>(null);

  const lastEpochRef = useRef(0);
  const lastFlatIndexRef = useRef<number | null>(null);
  const lastVerseRef = useRef<VersePayload | null>(null);
  const quizRemainingRef = useRef(0);
  const isReconnectRef = useRef(false);
  const refreshTimerRef = useRef<number>(0);
  const mobileChromeTimerRef = useRef<number>(0);
  const chromePointerStartRef = useRef<{ id: number; x: number; y: number } | null>(null);
  const sessionAudioRef = useRef<HTMLAudioElement | null>(null);
  const wakeLockRef = useRef<WakeLockSentinel | null>(null);
  const wakeLockRequestRef = useRef(false);
  const wakeLockWantedRef = useRef(false);
  const readingLocationRequestRef = useRef(0);
  const stateRef = useRef("idle");
  stateRef.current = state;
  const modeRef = useRef<SessionMode>(mode);
  modeRef.current = mode;
  const appliedSettingsRef = useRef<SessionSettings>(defaultSettings("normal"));
  const sendControlRef = useRef<(action: string, ep?: number, extra?: ControlExtra) => void>(() => {});
  const stopCaptureRef = useRef<() => void>(() => {});
  const sessionChecksEnabled = fetchingToken || pendingStart || state !== "idle";
  const internetQuality = useInternetQuality(INFERENCE_API_BASE, sessionChecksEnabled);

  useEffect(() => {
    localStorage.setItem("qha_reciter_id", String(reciterId));
  }, [reciterId]);

  const revealMobileChrome = useCallback(() => {
    setMobileChromeVisible(true);
    window.clearTimeout(mobileChromeTimerRef.current);
    if (verseByVerseView || selectedMode === "quiz" || !window.matchMedia("(max-width: 900px)").matches) return;
    mobileChromeTimerRef.current = window.setTimeout(() => setMobileChromeVisible(false), 5000);
  }, [selectedMode, verseByVerseView]);

  const handleChromePointerDown = useCallback((event: ReactPointerEvent<HTMLDivElement>) => {
    if (!event.isPrimary) return;
    chromePointerStartRef.current = { id: event.pointerId, x: event.clientX, y: event.clientY };
  }, []);

  const handleChromePointerUp = useCallback((event: ReactPointerEvent<HTMLDivElement>) => {
    const start = chromePointerStartRef.current;
    chromePointerStartRef.current = null;
    if (!start || start.id !== event.pointerId) return;
    if (Math.hypot(event.clientX - start.x, event.clientY - start.y) < 10) revealMobileChrome();
  }, [revealMobileChrome]);

  const handleChromePointerCancel = useCallback(() => {
    chromePointerStartRef.current = null;
  }, []);

  useEffect(() => {
    revealMobileChrome();
    return () => window.clearTimeout(mobileChromeTimerRef.current);
  }, [selectedMode, revealMobileChrome]);

  const getSessionAudio = useCallback(() => {
    if (!sessionAudioRef.current) {
      sessionAudioRef.current = new Audio();
    }
    return sessionAudioRef.current;
  }, []);

  const stopSessionAudio = useCallback(() => {
    const audio = sessionAudioRef.current;
    if (audio) {
      audio.pause();
      audio.onended = null;
      audio.onerror = null;
    }
  }, []);

  // Safari blocks programmatic play() unless the element was previously
  // allowed by a user gesture. Call this synchronously inside a click handler
  // to bless the shared element before any awaits consume the activation.
  const unlockSessionAudio = useCallback(() => {
    const audio = getSessionAudio();
    if (audio.dataset.unlocked === "1") return;
    audio.onended = null;
    audio.onerror = null;
    audio.src = SILENT_WAV;
    audio.play().then(() => {
      audio.pause();
      audio.currentTime = 0;
      audio.dataset.unlocked = "1";
    }).catch(() => {});
  }, [getSessionAudio]);

  const releaseWakeLock = useCallback(() => {
    wakeLockWantedRef.current = false;
    const wakeLock = wakeLockRef.current;
    wakeLockRef.current = null;
    if (wakeLock) void wakeLock.release().catch(() => {});
  }, []);

  const acquireWakeLock = useCallback(async () => {
    if (
      !wakeLockWantedRef.current ||
      wakeLockRef.current ||
      wakeLockRequestRef.current ||
      document.visibilityState !== "visible" ||
      !("wakeLock" in navigator)
    ) return;

    wakeLockRequestRef.current = true;
    try {
      const wakeLock = await navigator.wakeLock.request("screen");
      if (!wakeLockWantedRef.current) {
        await wakeLock.release();
        return;
      }
      wakeLockRef.current = wakeLock;
      wakeLock.addEventListener("release", () => {
        if (wakeLockRef.current === wakeLock) wakeLockRef.current = null;
      });
    } catch {
      wakeLockRef.current = null;
    } finally {
      wakeLockRequestRef.current = false;
    }
  }, []);

  useEffect(() => {
    if (user) {
      getMe().then((me) => setEntitlement(me.entitlement)).catch(() => {});
    } else {
      setEntitlement(null);
      setInferenceToken(null);
      setPendingStart(false);
    }
  }, [user]);

  // Warm the lazy ayah-text chunk on mount so verse previews are instant even
  // for the first surah picked.
  useEffect(() => {
    warmQuranData();
  }, []);

  const setReadingLocation = useCallback((surah: number, ayah: number, page = 1) => {
    if (!userId) return;
    const requestId = ++readingLocationRequestRef.current;
    localStorage.setItem(
      `qha_mushaf_location_${userId}`,
      JSON.stringify({ page, surah, ayah }),
    );
    fetchSurahAyahs(surah)
      .then((ayahs) => {
        if (requestId !== readingLocationRequestRef.current) return;
        const selectedAyah = ayahs.find((item) => item.ayah === ayah) ?? ayahs[0];
        if (selectedAyah) setReadingVerse(versePayloadFromAyah(selectedAyah));
      })
      .catch(() => {});
  }, [userId]);

  useEffect(() => {
    if (!userId) {
      readingLocationRequestRef.current += 1;
      setReadingVerse(null);
      return;
    }
    const location = storedMushafLocation(userId);
    setReadingLocation(location.surah, location.ayah, location.page);
  }, [setReadingLocation, userId]);

  // Returning from a successful checkout: refresh the balance and strip the param.
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("billing") === "success") {
      getMe().then((me) => setEntitlement(me.entitlement)).catch(() => {});
      setShowSubscriptionModal(false);
      params.delete("billing");
      const query = params.toString();
      window.history.replaceState(null, "", query ? `?${query}` : window.location.pathname);
    }
  }, []);

  const refreshPreview = useCallback((settings: SessionSettings) => {
    const needsPreview =
      (settings.mode === "normal" && !settings.auto_detect) ||
      settings.mode === "interactive" ||
      settings.mode === "teacher";
    if (!needsPreview || settings.start_surah === null || settings.start_ayah === null) {
      setPreviewVerse(null);
      return;
    }
    const { start_surah, start_ayah } = settings;
    fetchSurahAyahs(start_surah)
      .then((ayahs) => {
        const ayah = ayahs.find((a) => a.ayah === start_ayah) ?? ayahs[0];
        if (!ayah) return;
        setPreviewVerse({
          surah: ayah.surah,
          surah_name: ayah.surah_name,
          ayah: ayah.ayah,
          text: ayah.text,
          word_index: -1,
          flat_index: ayah.start_flat_index,
        });
      })
      .catch((err) => console.error("Failed to load verse preview:", err));
  }, []);

  // Full runtime reset: stops mic + audio, tells the server to stop, and clears
  // every piece of tracker/mode state so nothing leaks into the next session.
  const resetSession = useCallback((refreshEntitlement = false) => {
    releaseWakeLock();
    stopSessionAudio();
    stopCaptureRef.current();
    sendControlRef.current("stop");
    lastEpochRef.current = 0;
    lastFlatIndexRef.current = null;
    lastVerseRef.current = null;
    quizRemainingRef.current = 0;
    isReconnectRef.current = false;
    setVerse(null);
    setIssueVerse(null);
    setState("idle");
    setDetectHint(null);
    setTurnHint(null);
    setSessionNotice(null);
    setInferenceToken(null);
    setPendingStart(false);
    if (refreshEntitlement) {
      getMe().then((me) => setEntitlement(me.entitlement)).catch(() => {});
    }
  }, [releaseWakeLock, stopSessionAudio]);

  // Quota ran out mid-session (server closed the socket) or the token refresh
  // was rejected with no_quota: stop everything and prompt for more minutes.
  const handleQuotaExhausted = useCallback(() => {
    resetSession(true);
    setShowSubscriptionModal(true);
  }, [resetSession]);

  const playSessionAudio = useCallback((
    event: ServerEvent,
    endedAction: "correction_ended" | "app_recitation_ended",
  ) => {
    // Whole-ayah playback is a playlist of the ayah's clips; corrections are
    // a single word-window clip. Both resolve to the same sequential player.
    const urls = (event.payload.audio_urls?.length
      ? event.payload.audio_urls
      : event.payload.audio_url
        ? [event.payload.audio_url]
        : []
    )
      .map((u) => resolveAudioUrl(u))
      .filter((u): u is string => Boolean(u));
    if (!urls.length) {
      sendControlRef.current(endedAction, event.epoch);
      return;
    }

    stopSessionAudio();
    const audio = getSessionAudio();
    let index = 0;
    let finished = false;
    const finish = (failed = false) => {
      if (finished) return;
      finished = true;
      audio.onended = null;
      audio.onerror = null;
      if (failed) {
        setSessionNotice(t(["turns", "audioFailed"]));
      }
      sendControlRef.current(endedAction, event.epoch);
    };
    const playClip = () => {
      audio.src = urls[index];
      audio.play().catch((playbackError) => {
        console.error("Session audio playback was blocked:", playbackError);
        finish(true);
      });
    };
    audio.onended = () => {
      index += 1;
      if (index >= urls.length) {
        finish();
      } else {
        playClip();
      }
    };
    audio.onerror = () => {
      console.error("Session audio playback failed:", audio.src);
      finish(true);
    };
    playClip();
  }, [getSessionAudio, stopSessionAudio]);

  // Deduped: the quota-close handler and the socket's onclose auth-failure
  // path can race to refresh — share one in-flight mint.
  const refreshPromiseRef = useRef<Promise<string | null> | null>(null);
  const refreshInferenceToken = useCallback((): Promise<string | null> => {
    if (refreshPromiseRef.current) return refreshPromiseRef.current;
    const promise = (async (): Promise<string | null> => {
      setFetchingToken(true);
      try {
        const result = await requestInferenceSession();
        if (result.allowed && result.token) {
          setInferenceToken(result.token);
          if (result.entitlement) setEntitlement(result.entitlement);
          return result.token;
        }
        if (result.entitlement) setEntitlement(result.entitlement);
        handleQuotaExhausted();
      } catch (err) {
        // The API answers a spent balance with 403 no_quota, which authFetch
        // throws — treat it as an explicit refusal and drop to the paywall
        // instead of leaving the session stuck in a reconnect loop.
        if (err instanceof Error && err.message === "no_quota") {
          handleQuotaExhausted();
        } else {
          console.error("Failed to obtain inference token:", err);
        }
      } finally {
        setFetchingToken(false);
      }
      return null;
    })();
    refreshPromiseRef.current = promise;
    void promise.finally(() => {
      if (refreshPromiseRef.current === promise) refreshPromiseRef.current = null;
    });
    return promise;
  }, [handleQuotaExhausted]);

  const handleEvent = useCallback((event: ServerEvent) => {
    // Quota messages carry no epoch — handle before the stale-epoch guard.
    if (event.type === "error" && event.payload.detail === "Session quota exhausted") {
      // The 10-minute server window closed mid-session. Re-mint silently
      // and resume where we left off; only truly exhausted balances fall
      // through to the paywall (no_quota inside refreshInferenceToken).
      stopSessionAudio();
      isReconnectRef.current = true;
      lastEpochRef.current = 0;
      setPendingStart(true);
      void refreshInferenceToken();
      return;
    }
    if (event.epoch < lastEpochRef.current) return;
    lastEpochRef.current = event.epoch;

    switch (event.type) {
      case "state":
        setState(event.state);
        setDetectHint(event.state === "detecting" ? (event.payload.detail ?? null) : null);
        if (event.payload.detail === "session_jump_blocked") {
          setSessionNotice(t(["app", "sessionJumpBlocked"]));
        }
        if (event.payload.detail === "quran_end") {
          setSessionNotice(t(["turns", "quranEnd"]));
        }
        if (event.payload.detail === "user_turn") {
          setTurnHint(t(["turns", modeRef.current === "teacher" ? "yourTurnRepeat" : "yourTurn"]));
        }
        if (event.state === "listening" || event.state === "detecting" || event.state === "idle") {
          setIssueVerse(null);
          setTurnHint(null);
        }
        if (event.state === "listening" || event.state === "locked") {
          setSessionNotice(null);
        }
        if (event.state !== "correcting" && event.state !== "app_reciting") {
          stopSessionAudio();
        }
        break;
      case "position":
        setState(event.state);
        setVerse(event.payload);
        lastVerseRef.current = event.payload;
        lastFlatIndexRef.current = event.payload.flat_index;
        if (typeof event.payload.round_progress === "number") {
          quizRemainingRef.current = event.payload.round_progress;
        }
        if (event.payload.detail === "user_turn") {
          setTurnHint(t(["turns", modeRef.current === "teacher" ? "yourTurnRepeat" : "yourTurn"]));
        }
        setSessionNotice(null);
        if (event.state === "locked") {
          setIssueVerse(null);
        }
        break;
      case "suspected_mistake":
      case "confirmed_mistake":
        setState(event.state);
        setVerse(event.payload);
        setIssueVerse(event.payload);
        lastVerseRef.current = event.payload;
        lastFlatIndexRef.current = event.payload.flat_index;
        break;
      case "correction":
        setState(event.state);
        setVerse(event.payload);
        setIssueVerse(event.payload);
        lastVerseRef.current = event.payload;
        lastFlatIndexRef.current = event.payload.flat_index;
        playSessionAudio(event, "correction_ended");
        break;
      case "app_recitation":
        setState("app_reciting");
        setVerse(event.payload);
        setIssueVerse(null);
        lastVerseRef.current = event.payload;
        lastFlatIndexRef.current = event.payload.flat_index;
        if (typeof event.payload.round_progress === "number") {
          quizRemainingRef.current = event.payload.round_progress;
        }
        setTurnHint(
          event.payload.detail === "quiz"
            ? t(["turns", "quizPrompt"])
            : event.payload.detail === "teacher"
              ? t(["turns", "teacherPrompt"])
              : t(["turns", "appTurn"]),
        );
        setSessionNotice(null);
        playSessionAudio(event, "app_recitation_ended");
        break;
      case "error":
        console.error("Server error:", event.payload.detail);
        if (event.payload.detail === "session_jump_blocked") {
          setSessionNotice(t(["app", "sessionJumpBlocked"]));
        } else if (event.payload.detail) {
          setSessionNotice(event.payload.detail);
        }
        break;
    }
  }, [playSessionAudio, stopSessionAudio, refreshInferenceToken]);

  const ensureInferenceToken = useCallback(async () => {
    if (inferenceToken) return inferenceToken;
    return refreshInferenceToken();
  }, [inferenceToken, refreshInferenceToken]);

  // Proactively refresh the inference token before it expires so the
  // WebSocket reconnects seamlessly instead of hitting 403 on expiry.
  useEffect(() => {
    clearTimeout(refreshTimerRef.current);
    if (!inferenceToken) return;
    const exp = decodeJwtExp(inferenceToken);
    if (!exp) return;
    const refreshAtMs = exp * 1000 - 30_000; // 30s before expiry
    const delay = refreshAtMs - Date.now();
    if (delay <= 0) {
      refreshInferenceToken();
      return;
    }
    refreshTimerRef.current = window.setTimeout(() => {
      refreshInferenceToken();
    }, delay);
    return () => clearTimeout(refreshTimerRef.current);
  }, [inferenceToken, refreshInferenceToken]);

  const { status, epoch, sendControl, sendAudio, backgroundNoise } = useWebSocket(
    handleEvent,
    inferenceToken,
    refreshInferenceToken,
  );
  sendControlRef.current = sendControl;
  const { recording, error, start, stop } = useAudioCapture(
    sendAudio,
    status === "connected" && recordingStateEnabled(state),
    epoch,
  );
  stopCaptureRef.current = stop;
  const wakeLockActive = fetchingToken || pendingStart || recording || state !== "idle";

  useEffect(() => {
    wakeLockWantedRef.current = wakeLockActive;
    if (wakeLockActive) {
      void acquireWakeLock();
    } else {
      releaseWakeLock();
    }
  }, [wakeLockActive, acquireWakeLock, releaseWakeLock]);

  useEffect(() => {
    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") void acquireWakeLock();
    };
    document.addEventListener("visibilitychange", handleVisibilityChange);
    return () => {
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      releaseWakeLock();
    };
  }, [acquireWakeLock, releaseWakeLock]);

  useEffect(() => {
    if (!pendingStart || status !== "connected") {
      return;
    }
    const settings = appliedSettingsRef.current;
    let extra: ControlExtra = { settings };
    if (isReconnectRef.current) {
      isReconnectRef.current = false;
      const position = lastVerseRef.current?.flat_index ?? lastFlatIndexRef.current;
      if (position !== null && position !== undefined) {
        extra = {
          resume: {
            settings,
            position,
            phase: stateRef.current === "app_reciting" ? "app" : "user",
            round_progress: quizRemainingRef.current,
          },
        };
      }
    } else {
      setVerse(null);
      setIssueVerse(null);
      setState("listening");
      setDetectHint(null);
      setTurnHint(null);
    }
    setSessionNotice(null);
    sendControl("start", undefined, extra);
    if (!recording) {
      start();
    }
    setPendingStart(false);
  }, [pendingStart, sendControl, start, status, recording]);

  useEffect(() => {
    if (status !== "connected" && recording) {
      setPendingStart(true);
      isReconnectRef.current = true;
      lastEpochRef.current = 0;
    }
  }, [status, recording]);

  // "Preparing" spans the whole startup sequence: fetching the token,
  // opening the WebSocket, and acquiring the microphone. It ends only
  // once the mic is actually live (recording === true). A background token
  // refresh mid-session must not re-enter the preparing state.
  const preparing =
    (fetchingToken && state === "idle") ||
    (pendingStart && !recording) ||
    (state !== "idle" && state !== "app_reciting" && !recording);

  useEffect(() => {
    if (!preparing) {
      setPreparingLong(false);
      return;
    }
    const t = window.setTimeout(() => setPreparingLong(true), 4000);
    return () => clearTimeout(t);
  }, [preparing]);

  useEffect(() => () => stopSessionAudio(), [stopSessionAudio]);

  const handleToggle = useCallback(async () => {
    if (recording) {
      resetSession(true);
    } else {
      if (!selectedMode) return;
      wakeLockWantedRef.current = true;
      void acquireWakeLock();
      unlockSessionAudio();
      const token = await ensureInferenceToken();
      if (!token && !inferenceToken) return;
      lastEpochRef.current = 0;
      lastFlatIndexRef.current = null;
      lastVerseRef.current = null;
      quizRemainingRef.current = 0;
      isReconnectRef.current = false;
      setVerse(null);
      setIssueVerse(null);
      setState("idle");
      setSessionNotice(null);
      setTurnHint(null);
      setPendingStart(true);
    }
  }, [recording, selectedMode, inferenceToken, acquireWakeLock, ensureInferenceToken, resetSession, unlockSessionAudio]);

  // Selecting a mode always opens its settings; any live session stops first.
  const handleModeSelect = useCallback((nextMode: SessionMode) => {
    if (stateRef.current !== "idle" || recording) {
      resetSession();
    }
    setMode(nextMode);
    appliedSettingsRef.current = settingsByMode[nextMode];
    refreshPreview(settingsByMode[nextMode]);
    setShowModeSettings(true);
  }, [recording, resetSession, settingsByMode, refreshPreview]);

  const handleApplySettings = useCallback((settings: SessionSettings) => {
    setSettingsByMode((current) => ({ ...current, [settings.mode]: settings }));
    appliedSettingsRef.current = settings;
    setSelectedMode(settings.mode);
    setShowModeSettings(false);
    refreshPreview(settings);
  }, [refreshPreview]);

  const handleOpenMushaf = useCallback(() => {
    if (stateRef.current !== "idle" || recording) resetSession();
    setSelectedMode(null);
    setPreviewVerse(null);
    setShowNavigator(true);
  }, [recording, resetSession]);

  const handleNavigatorSelect = useCallback((surah: number, ayah: number) => {
    if (stateRef.current !== "idle" || recording) resetSession();
    setSelectedMode(null);
    setPreviewVerse(null);
    setReadingLocation(surah, ayah);
  }, [recording, resetSession, setReadingLocation]);

  if (loading) {
    return (
      <div className="min-h-screen bg-cream flex items-center justify-center">
        <Loader2 size={32} className="animate-spin text-stone-500" />
      </div>
    );
  }

  if (!user) {
    if (!onboardingDone) {
      const openAuth = (mode: AuthMode) => {
        localStorage.setItem("qha_onboarding_done", "1");
        setAuthMode(mode);
        setOnboardingDone(true);
      };
      return (
        <OnboardingFlow
          onSignUp={() => openAuth("signup")}
          onSignIn={() => openAuth("signin")}
        />
      );
    }
    return <AuthScreen initialMode={authMode} />;
  }

  const hasQuota = entitlement ? entitlement.total_remaining > 0 : false;
  const sessionLive = recording || sessionChecksEnabled;
  const compactVerseLayout = selectedMode === "quiz" || verseByVerseView;
  const mobileChromeHidden = !compactVerseLayout && !mobileChromeVisible;
  const idleVerse = selectedMode ? previewVerse ?? readingVerse : readingVerse;
  const displayVerse = issueVerse ?? verse ?? (state === "idle" ? idleVerse : null);
  const locationLabel = displayVerse
    ? `${displayVerse.surah_name} — ${displayVerse.surah}:${displayVerse.ayah}`
    : t(["navigator", "title"]);

  return (
    <div
      className="relative min-h-screen bg-cream flex flex-col"
      onPointerDown={compactVerseLayout ? undefined : handleChromePointerDown}
      onPointerUp={compactVerseLayout ? undefined : handleChromePointerUp}
      onPointerCancel={compactVerseLayout ? undefined : handleChromePointerCancel}
    >
      <StatusToasts
        connectionStatus={status}
        backgroundNoise={backgroundNoise}
        internetQuality={internetQuality.status}
        internetLatencyMs={internetQuality.latencyMs}
      />

      <header className={`mobile-reading-header sticky top-0 z-40 w-full bg-cream/80 backdrop-blur-md border-b border-stone-700/60 px-3 sm:px-4 py-3${mobileChromeHidden ? " mobile-chrome-hidden" : ""}`}>
        <div className="max-w-4xl mx-auto flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 sm:gap-3 min-w-0">
            <AppLogo size={32} />
          </div>
          <div className="flex items-center gap-1 shrink-0">
            <button
              type="button"
              onClick={() => setShowReadingSettings(true)}
              aria-label={t(["readingSettings", "open"])}
              title={t(["readingSettings", "open"])}
              className="rounded-full p-2 text-stone-500 transition-colors hover:bg-stone-800 hover:text-stone-200"
            >
              <Settings size={18} />
            </button>
            <UserMenu entitlement={entitlement} />
          </div>
        </div>
      </header>

      {!hasQuota && <SubscriptionBar entitlement={entitlement} />}

      {showSubscriptionModal && (
        <SubscriptionModal
          entitlement={entitlement}
          message={t(["app", "quotaExhaustedMessage"])}
          onClose={() => {
            setShowSubscriptionModal(false);
            getMe().then((me) => setEntitlement(me.entitlement)).catch(() => {});
          }}
        />
      )}

      {showWelcomeGuide && (
        <WelcomeGuideModal
          onClose={() => {
            if (user) localStorage.setItem(`qha_guide_done_${user.id}`, "1");
            setShowWelcomeGuide(false);
          }}
        />
      )}

      {showModeSettings && (
        <SessionSettingsModal
          settings={settingsByMode[mode]}
          metadata={metadata}
          onApply={handleApplySettings}
          onCancel={() => setShowModeSettings(false)}
        />
      )}

      {showReadingSettings && (
        <ReadingSettingsModal
          pageBlurred={pageBlurred}
          blurDisabled={sessionLive}
          reciterId={reciterId}
          onBlurChange={setPageBlurred}
          onReciterChange={setReciterId}
          onClose={() => setShowReadingSettings(false)}
        />
      )}

      {showNavigator && (
        <SurahNavigator
          surahs={metadata.surahs}
          currentSurah={readingVerse?.surah ?? null}
          currentAyah={readingVerse?.ayah ?? null}
          onSelect={handleNavigatorSelect}
          onClose={() => setShowNavigator(false)}
        />
      )}

      <main className={`flex-1 w-full max-w-5xl mx-auto flex flex-col items-center px-4 ${compactVerseLayout ? "justify-center pb-28 sm:pb-32" : "justify-start pb-16"}`}>
        <VerseDisplay
          verse={displayVerse}
          state={state}
          mode={selectedMode ?? mode}
          legacyLayout={verseByVerseView}
          detectHint={detectHint}
          turnHint={turnHint}
          sessionActive={state !== "idle"}
          autoDetect={selectedMode === "normal" && settingsByMode.normal.auto_detect}
          locationLabel={locationLabel}
          onLocationClick={handleOpenMushaf}
          onPageChange={setReadingLocation}
          revealVerse={selectedMode === "teacher" && settingsByMode.teacher.show_verse}
          revealPage={!pageBlurred && !sessionLive}
          blurPage={pageBlurred && !sessionLive}
          allowVerseActions={!sessionLive}
          mobileChromeVisible={mobileChromeVisible}
          reciterId={reciterId}
        />

        {error && (
          <div className="flex items-center gap-2 text-red-400 text-sm mt-4 bg-red-950/40 px-3 py-2 rounded-xl border border-red-900/50">
            <AlertCircle size={16} />
            {error}
          </div>
        )}

        {sessionNotice && (
          <div className="mt-4 max-w-2xl rounded-2xl border border-amber-800/50 bg-amber-950/40 px-4 py-3 text-center text-sm text-amber-300">
            {sessionNotice}
          </div>
        )}

        {preparing && (
          <div className="flex items-center gap-2 text-stone-400 text-sm mt-4">
            <Loader2 size={16} className="animate-spin" />
            {preparingLong
              ? t(["app", "preparingLong"])
              : fetchingToken
                ? t(["app", "preparingSession"])
                : status !== "connected"
                  ? t(["app", "connecting"])
                  : t(["app", "enablingMic"])}
          </div>
        )}
      </main>

      <SessionControls
        mode={selectedMode}
        recording={recording}
        preparing={preparing}
        disabled={!hasQuota}
        mobileVisible={sessionLive || !mobileChromeHidden}
        onMushafOpen={handleOpenMushaf}
        onGuideOpen={() => setShowWelcomeGuide(true)}
        onModeSelect={handleModeSelect}
        onToggle={handleToggle}
      />
    </div>
  );
}
