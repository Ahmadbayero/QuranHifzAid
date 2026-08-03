import { useCallback, useEffect, useRef, useState } from "react";
import { Mic, MicOff, AlertCircle, Loader2 } from "lucide-react";
import { useWebSocket, useAudioCapture, useInternetQuality } from "./hooks/useWebSocket";
import { VerseDisplay } from "./components/VerseDisplay";
import { SubscriptionBar } from "./components/SubscriptionBar";
import { AuthScreen } from "./components/AuthScreen";
import { StatusToasts } from "./components/StatusToasts";
import { ThemeToggle } from "./components/ThemeToggle";
import { UserMenu } from "./components/UserMenu";
import { useAuth } from "./hooks/useAuth";
import { getMe, requestInferenceSession, decodeJwtExp, type Entitlement } from "./lib/api";
import type { ServerEvent, VersePayload } from "./types";

function recordingStateEnabled(state: string) {
  return state !== "idle";
}

const INFERENCE_API_BASE = import.meta.env.VITE_API_BASE ?? window.location.origin;

function resolveCorrectionAudioUrl(audioUrl?: string) {
  if (!audioUrl) return null;
  return new URL(audioUrl, INFERENCE_API_BASE).toString();
}


export default function App() {
  const { user, loading } = useAuth();
  const [verse, setVerse] = useState<VersePayload | null>(null);
  const [issueVerse, setIssueVerse] = useState<VersePayload | null>(null);
  const [state, setState] = useState("idle");
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);
  const [entitlement, setEntitlement] = useState<Entitlement | null>(null);
  const [inferenceToken, setInferenceToken] = useState<string | null>(null);
  const [fetchingToken, setFetchingToken] = useState(false);
  const [pendingStart, setPendingStart] = useState(false);
  const [preparingLong, setPreparingLong] = useState(false);
  const lastEpochRef = useRef(0);
  const lastFlatIndexRef = useRef<number | null>(null);
  const isReconnectRef = useRef(false);
  const refreshTimerRef = useRef<number>(0);
  const correctionAudioRef = useRef<HTMLAudioElement | null>(null);
  const sendControlRef = useRef<(action: string, ep?: number, resumePosition?: number) => void>(() => {});
  const sessionChecksEnabled = fetchingToken || pendingStart || state !== "idle";
  const internetQuality = useInternetQuality(INFERENCE_API_BASE, sessionChecksEnabled);

  const stopCorrectionAudio = useCallback(() => {
    correctionAudioRef.current?.pause();
    correctionAudioRef.current = null;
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

  const playCorrectionAudio = useCallback((event: ServerEvent) => {
    const correctionUrl = resolveCorrectionAudioUrl(event.payload.audio_url);
    if (!correctionUrl) {
      sendControlRef.current("correction_ended", event.epoch);
      return;
    }

    stopCorrectionAudio();
    const audio = new Audio(correctionUrl);
    correctionAudioRef.current = audio;
    audio.onended = () => {
      if (correctionAudioRef.current === audio) {
        correctionAudioRef.current = null;
      }
      sendControlRef.current("correction_ended", event.epoch);
    };
    audio.onerror = () => {
      console.error("Correction audio playback failed:", correctionUrl);
      if (correctionAudioRef.current === audio) {
        correctionAudioRef.current = null;
      }
      sendControlRef.current("correction_ended", event.epoch);
    };
    audio.play().catch((playbackError) => {
      console.error("Correction audio playback was blocked:", playbackError);
      if (correctionAudioRef.current === audio) {
        correctionAudioRef.current = null;
      }
      sendControlRef.current("correction_ended", event.epoch);
    });
  }, [stopCorrectionAudio]);

  const handleEvent = useCallback((event: ServerEvent) => {
    if (event.epoch < lastEpochRef.current) return;
    lastEpochRef.current = event.epoch;

    switch (event.type) {
      case "state":
        setState(event.state);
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
          setSessionNotice("للاِنتقال إلى موضع بعيد، أوقف الجلسة وابدأ جلسة جديدة.");
        } else if (event.payload.detail) {
          setSessionNotice(event.payload.detail);
        }
        break;
    }
  }, [playCorrectionAudio, stopCorrectionAudio]);

  const refreshInferenceToken = useCallback(async (): Promise<string | null> => {
    setFetchingToken(true);
    try {
      const result = await requestInferenceSession();
      if (result.allowed && result.token) {
        setInferenceToken(result.token);
        if (result.entitlement) setEntitlement(result.entitlement);
        return result.token;
      }
    } catch (err) {
      console.error("Failed to obtain inference token:", err);
    } finally {
      setFetchingToken(false);
    }
    return null;
  }, []);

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

  useEffect(() => {
    if (!pendingStart || status !== "connected") {
      return;
    }
    const resumePos = isReconnectRef.current ? (lastFlatIndexRef.current ?? undefined) : undefined;
    isReconnectRef.current = false;
    if (resumePos === undefined) {
      setVerse(null);
    }
    setState("listening");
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
  // once the mic is actually live (recording === true).
  const preparing =
    fetchingToken ||
    pendingStart ||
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
      setSessionNotice(null);
      setInferenceToken(null);
      setPendingStart(false);
      getMe().then((me) => setEntitlement(me.entitlement)).catch(() => {});
    } else {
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
  }, [recording, start, stop, sendControl, inferenceToken, ensureInferenceToken, stopCorrectionAudio]);

  if (loading) {
    return (
      <div className="min-h-screen bg-cream flex items-center justify-center">
        <Loader2 size={32} className="animate-spin text-stone-500" />
      </div>
    );
  }

  if (!user) {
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
            <div className="w-8 h-8 rounded-full bg-emerald-600 text-white flex items-center justify-center text-xs font-bold">
              قرآن
            </div>
            <h1 className="text-lg font-bold text-stone-100 tracking-tight">Quran Hifz Aid</h1>
          </div>
          <div className="flex items-center gap-1">
            <ThemeToggle />
            <UserMenu entitlement={entitlement} />
          </div>
        </div>
      </header>

      {!hasQuota && <SubscriptionBar entitlement={entitlement} />}

      <main className="flex-1 w-full max-w-4xl mx-auto flex flex-col items-center justify-center px-4 pb-8">
        <VerseDisplay
          verse={issueVerse ?? verse}
          state={state}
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
              ? "Still preparing — check your microphone permissions..."
              : fetchingToken
                ? "Preparing session..."
                : status !== "connected"
                  ? "Connecting to server..."
                  : "Enabling microphone..."}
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
          {recording ? "إيقاف" : "ابدأ التلاوة"}
        </button>
      </main>
    </div>
  );
}
