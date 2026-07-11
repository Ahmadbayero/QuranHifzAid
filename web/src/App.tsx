import { useCallback, useRef, useState } from "react";
import { Mic, MicOff, AlertCircle } from "lucide-react";
import { useWebSocket, useAudioCapture } from "./hooks/useWebSocket";
import { VerseDisplay } from "./components/VerseDisplay";
import type { ServerEvent, VersePayload } from "./types";

export default function App() {
  const [verse, setVerse] = useState<VersePayload | null>(null);
  const [state, setState] = useState("idle");
  const [confidence, setConfidence] = useState(0);
  const [expectedWords, setExpectedWords] = useState<string[]>([]);
  const [heardWords, setHeardWords] = useState<string[]>([]);
  const [correctionAudio, setCorrectionAudio] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const correctingRef = useRef(false);
  const lastEpochRef = useRef(0);

  const handleEvent = useCallback((event: ServerEvent) => {
    if (event.epoch < lastEpochRef.current) return;
    lastEpochRef.current = event.epoch;

    switch (event.type) {
      case "state":
        setState(event.state);
        break;
      case "position":
        setState(event.state);
        setVerse(event.payload);
        setConfidence(event.payload.confidence ?? 0);
        setExpectedWords([]);
        setHeardWords([]);
        break;
      case "suspected_mistake":
        setExpectedWords(event.payload.expected ?? []);
        setHeardWords(event.payload.heard ?? []);
        break;
      case "confirmed_mistake":
        setState("correcting");
        setExpectedWords(event.payload.expected ?? []);
        setHeardWords(event.payload.heard ?? []);
        setVerse(event.payload);
        break;
      case "correction": {
        const rawUrl = event.payload.audio_url ?? null;
        const url = rawUrl && rawUrl.startsWith("/")
          ? `${import.meta.env.VITE_API_BASE ?? ""}${rawUrl}`
          : rawUrl;
        setCorrectionAudio(url);
        if (url && audioRef.current) {
          correctingRef.current = true;
          audioRef.current.src = url;
          audioRef.current.play().catch(() => {});
        }
        break;
      }
      case "skip":
        setExpectedWords(event.payload.expected ?? []);
        break;
      case "repetition":
        setHeardWords(event.payload.heard ?? []);
        break;
      case "hesitation":
        setExpectedWords(event.payload.expected ?? []);
        break;
      case "pause_audio":
        break;
      case "error":
        console.error("Server error:", event.payload.detail);
        break;
    }
  }, []);

  const { status, epoch, sendControl, sendAudio } = useWebSocket(handleEvent);
  const { recording, error, start, stop } = useAudioCapture(
    sendAudio,
    status === "connected",
    epoch,
  );

  const handleToggle = useCallback(() => {
    if (recording) {
      stop();
      sendControl("stop");
    } else {
      setVerse(null);
      setState("listening");
      setExpectedWords([]);
      setHeardWords([]);
      sendControl("start");
      start();
    }
  }, [recording, start, stop, sendControl]);

  const handleCorrectionEnded = useCallback(() => {
    correctingRef.current = false;
    setCorrectionAudio(null);
    sendControl("correction_ended", epoch);
  }, [epoch, sendControl]);

  return (
    <div className="min-h-screen bg-slate-950 flex flex-col items-center">
      <header className="w-full max-w-4xl flex items-center justify-between px-6 py-4 border-b border-slate-800">
        <h1 className="text-xl font-bold text-slate-200">Quran Hifz Aid</h1>
        <div className="flex items-center gap-2 text-sm">
          <span
            className={`w-2 h-2 rounded-full ${
              status === "connected"
                ? "bg-emerald-500"
                : status === "connecting"
                  ? "bg-amber-500 animate-pulse"
                  : "bg-red-500"
            }`}
          />
          <span className="text-slate-500">{status}</span>
        </div>
      </header>

      <main className="flex-1 w-full max-w-4xl flex flex-col items-center justify-center">
        <VerseDisplay
          verse={verse}
          expectedWords={expectedWords}
          heardWords={heardWords}
          state={state}
          confidence={confidence}
        />

        {error && (
          <div className="flex items-center gap-2 text-red-400 text-sm mt-4">
            <AlertCircle size={16} />
            {error}
          </div>
        )}

        <button
          onClick={handleToggle}
          className={`mt-8 flex items-center gap-3 px-8 py-4 rounded-full text-lg font-semibold transition-colors ${
            recording
              ? "bg-red-600 hover:bg-red-700 text-white"
              : "bg-emerald-600 hover:bg-emerald-700 text-white"
          }`}
        >
          {recording ? <MicOff size={24} /> : <Mic size={24} />}
          {recording ? "إيقاف" : "ابدأ التلاوة"}
        </button>
      </main>

      <audio
        ref={audioRef}
        onEnded={handleCorrectionEnded}
        className="hidden"
      />
    </div>
  );
}
