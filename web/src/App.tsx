import { useCallback, useEffect, useRef, useState } from "react";
import { Mic, MicOff, AlertCircle, Loader2 } from "lucide-react";
import { useWebSocket, useAudioCapture, useInternetQuality } from "./hooks/useWebSocket";
import { VerseDisplay } from "./components/VerseDisplay";
import { SubscriptionBar } from "./components/SubscriptionBar";
import { AuthScreen } from "./components/AuthScreen";
import { OnboardingFlow } from "./components/OnboardingFlow";
import { AppLogo } from "./components/AppLogo";
import { WelcomeGuideModal } from "./components/WelcomeGuideModal";
import { StatusToasts } from "./components/StatusToasts";
import { ThemeToggle } from "./components/ThemeToggle";
import { UserMenu } from "./components/UserMenu";
import { SubscriptionModal } from "./components/SubscriptionModal";
import { useAuth } from "./hooks/useAuth";
import { getMe, requestInferenceSession, decodeJwtExp, type Entitlement } from "./lib/api";
import { t } from "./lib/i18n";
import type { ServerEvent, VersePayload } from "./types";

function recordingStateEnabled(state: string) {
  return state !== "idle";
}

const INFERENCE_API_BASE = import.meta.env.VITE_API_BASE ?? window.location.origin;

function resolveCorrectionAudioUrl(audioUrl?: string) {
  if (!audioUrl) return null;
  return new URL(audioUrl, INFERENCE_API_BASE).toString();
}

// 1-frame silent WAV used to bless the shared <audio> element during a user
// gesture so Safari allows later programmatic play() calls on it.
const SILENT_WAV =
  "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAIlYAAESsAAACABAAZGF0YQAAAAA=";


export default function App() {
  const { user, loading } = useAuth();
  const [verse, setVerse] = useState<VersePayload | null>(null);
  const [issueVerse, setIssueVerse] = useState<VersePayload | null>(null);
  const [state, setState] = useState("idle");
  const [detectHint, setDetectHint] = useState<string | null>(null);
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
  const lastEpochRef = useRef(0);
  const lastFlatIndexRef = useRef<number | null>(null);
  const isReconnectRef = useRef(false);
  const refreshTimerRef = useRef<number>(0);
  const correctionAudioRef = useRef<HTMLAudioElement | null>(null);
  const sendControlRef = useRef<(action: string, ep?: number, resumePosition?: number) => void>(() => {});
  const stopCaptureRef = useRef<() => void>(() => {});
  const sessionChecksEnabled = fetchingToken || pendingStart || state !== "idle";
  const internetQuality = useInternetQuality(INFERENCE_API_BASE, sessionChecksEnabled);

  const getCorrectionAudio = useCallback(() => {
    if (!correctionAudioRef.current) {
      correctionAudioRef.current = new Audio();
    }
    return correctionAudioRef.current;
  }, []);

  const stopCorrectionAudio = useCallback(() => {
    const audio = correctionAudioRef.current;
    if (audio) {
      audio.pause();
      audio.onended = null;
      audio.onerror = null;
    }
  }, []);

  // Safari blocks programmatic play() unless the element was previously
  // allowed by a user gesture. Call this synchronously inside a click handler
  // to bless the shared element before any awaits consume the activation.
  const unlockCorrectionAudio = useCallback(() => {
    const audio = getCorrectionAudio();
    if (audio.dataset.unlocked === "1") return;
    audio.onended = null;
    audio.onerror = null;
    audio.src = SILENT_WAV;
    audio.play().then(() => {
      audio.pause();
      audio.currentTime = 0;
      audio.dataset.unlocked = "1";
    }).catch(() => {});
  }, [getCorrectionAudio]);

  useEffect(() => {
    if (user) {
      getMe().then((me) => setEntitlement(me.entitlement)).catch(() => {});
    } else {
      setEntitlement(null);
      setInferenceToken(null);
      setPendingStart(false);
    }
  }, [user]);

  // Show the welcome guide once per user when they first reach the homescreen.
  useEffect(() => {
    if (!user) return;
    const key = `qha_guide_done_${user.id}`;
    if (!localStorage.getItem(key)) {
      setShowWelcomeGuide(true);
    }
  }, [user]);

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

  // Quota ran out mid-session (server closed the socket) or the token refresh
  // was rejected with no_quota: stop everything and prompt for more minutes.
  const handleQuotaExhausted = useCallback(() => {
    stopCorrectionAudio();
    stopCaptureRef.current();
    sendControlRef.current("stop");
    lastEpochRef.current = 0;
    lastFlatIndexRef.current = null;
    isReconnectRef.current = false;
    setVerse(null);
    setIssueVerse(null);
    setState("idle");
    setDetectHint(null);
    setSessionNotice(null);
    setInferenceToken(null);
    setPendingStart(false);
    setShowSubscriptionModal(true);
    getMe().then((me) => setEntitlement(me.entitlement)).catch(() => {});
  }, [stopCorrectionAudio]);

  const playCorrectionAudio = useCallback((event: ServerEvent) => {
    const correctionUrl = resolveCorrectionAudioUrl(event.payload.audio_url);
    if (!correctionUrl) {
      sendControlRef.current("correction_ended", event.epoch);
      return;
    }

    stopCorrectionAudio();
    const audio = getCorrectionAudio();
    audio.onended = () => {
      sendControlRef.current("correction_ended", event.epoch);
    };
    audio.onerror = () => {
      console.error("Correction audio playback failed:", correctionUrl);
      sendControlRef.current("correction_ended", event.epoch);
    };
    audio.src = correctionUrl;
    audio.play().catch((playbackError) => {
      console.error("Correction audio playback was blocked:", playbackError);
      sendControlRef.current("correction_ended", event.epoch);
    });
  }, [getCorrectionAudio, stopCorrectionAudio]);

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
        console.error("Failed to obtain inference token:", err);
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
      stopCorrectionAudio();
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
          setSessionNotice("للاِنتقال إلى موضع بعيد، أوقف الجلسة وابدأ جلسة جديدة.");
        }
        if (event.state === "listening" || event.state === "detecting" || event.state === "idle") {
          setIssueVerse(null);
        }
        if (event.state === "listening" || event.state === "locked") {
          setSessionNotice(null);
        }
        if (event.state !== "correcting") {
          stopCorrectionAudio();
        }
        break;
      case "position":
        setState(event.state);
        setVerse(event.payload);
        lastFlatIndexRef.current = event.payload.flat_index;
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
        lastFlatIndexRef.current = event.payload.flat_index;
        break;
      case "correction":
        setState(event.state);
        setVerse(event.payload);
        setIssueVerse(event.payload);
        playCorrectionAudio(event);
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
  }, [playCorrectionAudio, stopCorrectionAudio, refreshInferenceToken]);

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

  useEffect(() => {
    if (!pendingStart || status !== "connected") {
      return;
    }
    const resumePos = isReconnectRef.current ? (lastFlatIndexRef.current ?? undefined) : undefined;
    isReconnectRef.current = false;
    if (resumePos === undefined) {
      setVerse(null);
      setState("listening");
      setDetectHint(null);
    }
    // On a resume, let the server's start response set the state instead of
    // flashing "listening" over a session that is actually still locked.
    setSessionNotice(null);
    sendControl("start", undefined, resumePos);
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
    (state !== "idle" && !recording);

  useEffect(() => {
    if (!preparing) {
      setPreparingLong(false);
      return;
    }
    const t = window.setTimeout(() => setPreparingLong(true), 4000);
    return () => clearTimeout(t);
  }, [preparing]);

  useEffect(() => () => stopCorrectionAudio(), [stopCorrectionAudio]);

  const handleToggle = useCallback(async () => {
    if (recording) {
      stopCorrectionAudio();
      stop();
      sendControl("stop");
      lastEpochRef.current = 0;
      lastFlatIndexRef.current = null;
      isReconnectRef.current = false;
      setVerse(null);
      setIssueVerse(null);
      setState("idle");
      setDetectHint(null);
      setSessionNotice(null);
      setInferenceToken(null);
      setPendingStart(false);
      getMe().then((me) => setEntitlement(me.entitlement)).catch(() => {});
    } else {
      unlockCorrectionAudio();
      const token = await ensureInferenceToken();
      if (!token && !inferenceToken) return;
      lastEpochRef.current = 0;
      lastFlatIndexRef.current = null;
      isReconnectRef.current = false;
      setVerse(null);
      setIssueVerse(null);
      setState("idle");
      setSessionNotice(null);
      setPendingStart(true);
    }
  }, [recording, start, stop, sendControl, inferenceToken, ensureInferenceToken, stopCorrectionAudio, unlockCorrectionAudio]);

  if (loading) {
    return (
      <div className="min-h-screen bg-cream flex items-center justify-center">
        <Loader2 size={32} className="animate-spin text-stone-500" />
      </div>
    );
  }

  if (!user) {
    if (!onboardingDone) {
      return (
        <OnboardingFlow
          onFinish={() => {
            localStorage.setItem("qha_onboarding_done", "1");
            setOnboardingDone(true);
          }}
        />
      );
    }
    return <AuthScreen />;
  }

  const hasQuota = entitlement ? entitlement.total_remaining > 0 : false;

  return (
    <div className="relative min-h-screen bg-cream flex flex-col">
      <StatusToasts
        connectionStatus={status}
        backgroundNoise={backgroundNoise}
        internetQuality={internetQuality.status}
        internetLatencyMs={internetQuality.latencyMs}
      />

      <header className="sticky top-0 z-40 w-full bg-cream/80 backdrop-blur-md border-b border-stone-700/60 px-4 py-3">
        <div className="max-w-4xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-2">
            <AppLogo size={32} />
          </div>
          <div className="flex items-center gap-1">
            <ThemeToggle />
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

      <main className="flex-1 w-full max-w-4xl mx-auto flex flex-col items-center justify-center px-4 pb-8">
        <VerseDisplay
          verse={issueVerse ?? verse}
          state={state}
          detectHint={detectHint}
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

        <button
          onClick={handleToggle}
          disabled={!hasQuota || preparing}
          className={`mt-8 flex items-center gap-3 px-8 py-4 rounded-full text-lg font-semibold shadow-lg transition-all disabled:opacity-40 disabled:cursor-not-allowed active:scale-95 ${
            recording
              ? "bg-red-500 hover:bg-red-600 text-white shadow-red-900/50"
              : "bg-emerald-600 hover:bg-emerald-700 text-white shadow-emerald-900/50"
          }`}
        >
          {recording ? <MicOff size={24} /> : <Mic size={24} />}
          {recording ? t(["app", "stop"]) : t(["app", "startReciting"])}
        </button>
      </main>
    </div>
  );
}
