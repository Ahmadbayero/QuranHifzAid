import { useEffect, useState } from "react";
import { WifiOff, Mic, Wifi } from "lucide-react";

type ConnectionStatus = "disconnected" | "connecting" | "connected" | "error";
type IndicatorStatus = "unknown" | "good" | "poor";

interface RedConditions {
  connection: boolean;
  noise: boolean;
  internet: boolean;
}

interface ToastState {
  visible: boolean;
  lastShownAt: number;
}

const VISIBLE_MS = 5000;
const COOLDOWN_MS = 12000;

export function StatusToasts({
  connectionStatus,
  backgroundNoise,
  internetQuality,
  internetLatencyMs,
}: {
  connectionStatus: ConnectionStatus;
  backgroundNoise: IndicatorStatus;
  internetQuality: IndicatorStatus;
  internetLatencyMs: number | null;
}) {
  const [toasts, setToasts] = useState<Record<string, ToastState>>({});
  const [isOnline, setIsOnline] = useState(navigator.onLine);

  useEffect(() => {
    const update = () => setIsOnline(navigator.onLine);
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
    };
  }, []);

  const red: RedConditions = {
    // The socket drops for benign reasons (token rotation, server session
    // windows, idle closes) and reconnects on its own — only flag it when
    // the browser reports there is genuinely no internet connectivity.
    connection: !isOnline,
    noise: backgroundNoise === "poor",
    internet: internetQuality === "poor",
  };

  useEffect(() => {
    const tick = window.setInterval(() => {
      const now = Date.now();
      setToasts((prev) => {
        const next = { ...prev };
        (Object.keys(red) as Array<keyof RedConditions>).forEach((id) => {
          const entry = next[id] ?? { visible: false, lastShownAt: 0 };
          if (red[id]) {
            if (!entry.visible && now - entry.lastShownAt > COOLDOWN_MS) {
              next[id] = { visible: true, lastShownAt: now };
              window.setTimeout(() => {
                setToasts((latest) =>
                  latest[id] ? { ...latest, [id]: { ...latest[id], visible: false } } : latest
                );
              }, VISIBLE_MS);
            }
          } else {
            next[id] = { ...entry, visible: false };
          }
        });
        return next;
      });
    }, 1000);

    return () => window.clearInterval(tick);
  }, [red.connection, red.noise, red.internet]);

  const entries: Array<{ id: string; icon: React.ReactNode; message: string }> = [];

  if (toasts.connection?.visible) {
    entries.push({
      id: "connection",
      icon: <WifiOff size={18} />,
      message: connectionStatus === "error" ? "Connection error" : "Connection lost",
    });
  }

  if (toasts.noise?.visible) {
    entries.push({
      id: "noise",
      icon: <Mic size={18} />,
      message: "Background noise is too loud",
    });
  }

  if (toasts.internet?.visible) {
    entries.push({
      id: "internet",
      icon: <Wifi size={18} />,
      message:
        internetLatencyMs !== null
          ? `Slow internet • ${Math.round(internetLatencyMs)} ms`
          : "Slow internet",
    });
  }

  if (entries.length === 0) return null;

  return (
    <div className="fixed top-20 inset-x-0 z-50 flex flex-col items-center gap-2 pointer-events-none px-4">
      {entries.map((entry) => (
        <div
          key={entry.id}
          className="pointer-events-auto flex items-center gap-3 rounded-full border border-red-900/50 bg-stone-900 px-4 py-2.5 shadow-lg text-red-400 text-sm font-medium animate-slide-down"
        >
          {entry.icon}
          {entry.message}
        </div>
      ))}
    </div>
  );
}
