import { useCallback, useEffect, useRef, useState } from "react";
import type { ServerEvent, SessionState } from "../types";

type ConnectionStatus = "disconnected" | "connecting" | "connected" | "error";
type IndicatorStatus = "unknown" | "good" | "poor";

interface InternetQuality {
  status: IndicatorStatus;
  latencyMs: number | null;
}

type IncomingServerEvent = Partial<ServerEvent> & {
  detail?: string;
  payload?: Partial<ServerEvent["payload"]>;
};

function normalizeServerEvent(raw: IncomingServerEvent): ServerEvent {
  const payload = { ...(raw.payload ?? {}) };
  if (raw.detail !== undefined && payload.detail === undefined) {
    payload.detail = raw.detail;
  }
  return {
    type: (raw.type ?? "error") as ServerEvent["type"],
    epoch: raw.epoch ?? 0,
    sequence: raw.sequence ?? 0,
    state: (raw.state ?? "idle") as SessionState,
    payload: payload as ServerEvent["payload"],
  };
}

const QUIET_FRAME_RMS = 0.06;
const NOISY_BACKGROUND_RMS = 0.018;
const INTERNET_POOR_LATENCY_MS = 450;

export function useWebSocket(onEvent: (event: ServerEvent) => void, token: string | null) {
  const wsRef = useRef<WebSocket | null>(null);
  const [status, setStatus] = useState<ConnectionStatus>("disconnected");
  const [epoch, setEpoch] = useState(0);
  const reconnectTimer = useRef<number>(0);
  const reconnectAttemptsRef = useRef(0);
  const hasConnectedRef = useRef(false);
  const manualCloseRef = useRef(false);
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  const connect = useCallback(() => {
    if (!token) {
      setStatus("disconnected");
      return;
    }
    const baseWsUrl = import.meta.env.VITE_WS_URL
      ?? `${location.protocol === "https:" ? "wss:" : "ws:"}//${location.host}/ws`;
    const wsUrl = `${baseWsUrl}?token=${encodeURIComponent(token)}`;
    setStatus("connecting");
    manualCloseRef.current = false;
    const ws = new WebSocket(wsUrl);
    ws.binaryType = "arraybuffer";
    wsRef.current = ws;

    ws.onopen = () => {
      reconnectAttemptsRef.current = 0;
      hasConnectedRef.current = true;
      setStatus("connected");
    };
    ws.onclose = () => {
      if (manualCloseRef.current || !token) {
        setStatus("disconnected");
        return;
      }
      reconnectAttemptsRef.current += 1;
      if (!hasConnectedRef.current && reconnectAttemptsRef.current > 3) {
        setStatus("error");
        return;
      }
      setStatus("disconnected");
      reconnectTimer.current = window.setTimeout(connect, 2000);
    };
    ws.onerror = () => setStatus("error");
    ws.onmessage = async (e) => {
      const data = typeof e.data === "string"
        ? e.data
        : e.data instanceof ArrayBuffer
          ? new TextDecoder().decode(e.data)
          : e.data instanceof Blob
            ? await e.data.text()
            : String(e.data);
      try {
        const event = normalizeServerEvent(JSON.parse(data) as IncomingServerEvent);
        console.info("WebSocket server event:", event);
        if (event.epoch !== undefined) setEpoch(event.epoch);
        onEventRef.current(event);
      } catch (error) {
        console.error("Malformed WebSocket server message:", data, error);
      }
    };
  }, [token]);

  useEffect(() => {
    clearTimeout(reconnectTimer.current);
    manualCloseRef.current = true;
    reconnectAttemptsRef.current = 0;
    hasConnectedRef.current = false;
    wsRef.current?.close();
    wsRef.current = null;

    if (!token) {
      setStatus("disconnected");
      return () => {
        clearTimeout(reconnectTimer.current);
      };
    }

    connect();
    return () => {
      clearTimeout(reconnectTimer.current);
      manualCloseRef.current = true;
      wsRef.current?.close();
      wsRef.current = null;
    };
  }, [connect, token]);

  const sendControl = useCallback(
    (action: string, ep?: number, resumePosition?: number) => {
      const ws = wsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN) {
        const msg: Record<string, unknown> = { action, epoch: ep ?? epoch, sample_rate: 16000 };
        if (resumePosition !== undefined) {
          msg.resume_position = resumePosition;
        }
        ws.send(JSON.stringify(msg));
      }
    },
    [epoch],
  );

  const sendAudio = useCallback((pcm16: ArrayBuffer) => {
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(pcm16);
    }
  }, []);

  return { status, epoch, sendControl, sendAudio };
}

export function useInternetQuality(apiBase: string, enabled: boolean) {
  const [quality, setQuality] = useState<InternetQuality>({ status: "unknown", latencyMs: null });

  useEffect(() => {
    if (!enabled) {
      setQuality({ status: "unknown", latencyMs: null });
      return;
    }

    let active = true;
    let timer = 0;

    const measure = async () => {
      if (!navigator.onLine) {
        if (active) {
          setQuality({ status: "poor", latencyMs: null });
          timer = window.setTimeout(measure, 15000);
        }
        return;
      }

      const startedAt = performance.now();
      const controller = new AbortController();
      const timeout = window.setTimeout(() => controller.abort(), 4000);
      try {
        await fetch(new URL("/api/health", apiBase).toString(), {
          cache: "no-store",
          signal: controller.signal,
        });
        if (!active) {
          return;
        }
        const latencyMs = performance.now() - startedAt;
        setQuality({
          status: latencyMs <= INTERNET_POOR_LATENCY_MS ? "good" : "poor",
          latencyMs,
        });
      } catch {
        if (active) {
          setQuality({ status: "poor", latencyMs: null });
        }
      } finally {
        clearTimeout(timeout);
        if (active) {
          timer = window.setTimeout(measure, 15000);
        }
      }
    };

    const handleOnline = () => {
      clearTimeout(timer);
      if (active) {
        setQuality((current) => ({ ...current, status: "unknown" }));
      }
      void measure();
    };

    const handleOffline = () => {
      clearTimeout(timer);
      if (active) {
        setQuality({ status: "poor", latencyMs: null });
      }
    };

    void measure();
    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);

    return () => {
      active = false;
      clearTimeout(timer);
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
  }, [apiBase, enabled]);

  return quality;
}

export function useAudioCapture(
  sendAudio: (pcm16: ArrayBuffer) => void,
  active: boolean,
  epoch: number,
) {
  const ctxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const workletRef = useRef<AudioWorkletNode | null>(null);
  const [recording, setRecording] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [backgroundNoise, setBackgroundNoise] = useState<IndicatorStatus>("unknown");
  const quietRmsRef = useRef<number | null>(null);
  const lastMetricsUpdateRef = useRef(0);
  const activeRef = useRef(active);
  activeRef.current = active;
  const epochRef = useRef(epoch);
  epochRef.current = epoch;

  const start = useCallback(async () => {
    try {
      quietRmsRef.current = null;
      lastMetricsUpdateRef.current = 0;
      setBackgroundNoise("unknown");
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, sampleRate: 16000, echoCancellation: true, noiseSuppression: true },
      });
      streamRef.current = stream;
      const ctx = new AudioContext({ sampleRate: 16000 });
      ctxRef.current = ctx;
      await ctx.audioWorklet.addModule(workletURL);
      const source = ctx.createMediaStreamSource(stream);
      const node = new AudioWorkletNode(ctx, "pcm-processor");
      node.port.onmessage = (e) => {
        const pcm16 = e.data as ArrayBuffer;
        const samples = new Int16Array(pcm16);
        if (samples.length) {
          let sumSquares = 0;
          for (let i = 0; i < samples.length; i++) {
            const normalized = samples[i] / 32768;
            sumSquares += normalized * normalized;
          }
          const rms = Math.sqrt(sumSquares / samples.length);
          if (rms < QUIET_FRAME_RMS) {
            quietRmsRef.current = quietRmsRef.current === null
              ? rms
              : quietRmsRef.current * 0.85 + rms * 0.15;
            const now = performance.now();
            if (now - lastMetricsUpdateRef.current >= 250 && quietRmsRef.current !== null) {
              lastMetricsUpdateRef.current = now;
              setBackgroundNoise(quietRmsRef.current < NOISY_BACKGROUND_RMS ? "good" : "poor");
            }
          }
        }
        if (activeRef.current) {
          sendAudio(pcm16);
        }
      };
      const sink = ctx.createGain();
      sink.gain.value = 0;
      source.connect(node);
      node.connect(sink);
      sink.connect(ctx.destination);
      workletRef.current = node;
      setRecording(true);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Microphone access failed");
    }
  }, [sendAudio]);

  const stop = useCallback(() => {
    workletRef.current?.disconnect();
    workletRef.current = null;
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    ctxRef.current?.close();
    ctxRef.current = null;
    quietRmsRef.current = null;
    lastMetricsUpdateRef.current = 0;
    setBackgroundNoise("unknown");
    setRecording(false);
  }, []);

  useEffect(() => () => stop(), [stop]);

  return { recording, error, start, stop, backgroundNoise };
}

const workletCode = `
class PCMProcessor extends AudioWorkletProcessor {
  process(inputs) {
    const input = inputs[0];
    if (input && input[0]) {
      const channel = input[0];
      const pcm16 = new Int16Array(channel.length);
      for (let i = 0; i < channel.length; i++) {
        let s = Math.max(-1, Math.min(1, channel[i]));
        pcm16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
      }
      this.port.postMessage(pcm16.buffer, [pcm16.buffer]);
    }
    return true;
  }
}
registerProcessor("pcm-processor", PCMProcessor);
`;

const workletURL = URL.createObjectURL(
  new Blob([workletCode], { type: "application/javascript" }),
);

export type { ConnectionStatus, IndicatorStatus, InternetQuality, SessionState };
