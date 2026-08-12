import { useCallback, useEffect, useRef, useState } from "react";
import type { ResumeContext, ServerEvent, SessionSettings, SessionState } from "../types";
import { decodeJwtExp } from "../lib/api";

type ConnectionStatus = "disconnected" | "connecting" | "connected" | "error";
type IndicatorStatus = "unknown" | "good" | "poor";

export interface ControlExtra {
  resumePosition?: number;
  settings?: SessionSettings;
  resume?: ResumeContext;
}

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

const VAD_SPEECH_ONSET = 0.5;          // frames at/above this are speech, not background
const NOISY_BACKGROUND_PROB = 0.2;     // noise floor (EMA of sub-onset probs) above this = poor
const INTERNET_POOR_LATENCY_MS = 450;

export function useWebSocket(
  onEvent: (event: ServerEvent) => void,
  token: string | null,
  onAuthFailure?: () => void,
) {
  const wsRef = useRef<WebSocket | null>(null);
  const [status, setStatus] = useState<ConnectionStatus>("disconnected");
  const [epoch, setEpoch] = useState(0);
  const [backgroundNoise, setBackgroundNoise] = useState<IndicatorStatus>("unknown");
  const noiseFloorRef = useRef<number | null>(null);
  const reconnectTimer = useRef<number>(0);
  const reconnectAttemptsRef = useRef(0);
  const hasConnectedRef = useRef(false);
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;
  const onAuthFailureRef = useRef(onAuthFailure);
  onAuthFailureRef.current = onAuthFailure;
  // Latest token for (re)connects. A proactive token refresh mid-session must
  // NOT tear down the live socket — it is only verified at connect time.
  const tokenRef = useRef(token);
  tokenRef.current = token;

  const connect = useCallback(() => {
    const activeToken = tokenRef.current;
    if (!activeToken) {
      setStatus("disconnected");
      return;
    }
    const existing = wsRef.current;
    if (
      existing &&
      (existing.readyState === WebSocket.OPEN || existing.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }
    const baseWsUrl = import.meta.env.VITE_WS_URL
      ?? `${location.protocol === "https:" ? "wss:" : "ws:"}//${location.host}/ws`;
    const wsUrl = `${baseWsUrl}?token=${encodeURIComponent(activeToken)}`;
    setStatus("connecting");
    const ws = new WebSocket(wsUrl);
    ws.binaryType = "arraybuffer";
    wsRef.current = ws;

    ws.onopen = () => {
      if (wsRef.current !== ws) {
        ws.close();
        return;
      }
      reconnectAttemptsRef.current = 0;
      hasConnectedRef.current = true;
      setStatus("connected");
    };
    ws.onclose = () => {
      if (wsRef.current !== ws) return;
      wsRef.current = null;
      noiseFloorRef.current = null;
      setBackgroundNoise("unknown");
      if (!tokenRef.current) {
        setStatus("disconnected");
        return;
      }
      // If the token has expired, don't retry with the stale token —
      // signal the parent to mint a fresh one instead of looping forever.
      const latestToken = tokenRef.current;
      const exp = latestToken ? decodeJwtExp(latestToken) : null;
      if (exp && Date.now() >= exp * 1000) {
        setStatus("error");
        onAuthFailureRef.current?.();
        return;
      }
      reconnectAttemptsRef.current += 1;
      if (!hasConnectedRef.current && reconnectAttemptsRef.current > 3) {
        setStatus("error");
        onAuthFailureRef.current?.();
        return;
      }
      setStatus("connecting");
      clearTimeout(reconnectTimer.current);
      reconnectTimer.current = window.setTimeout(connect, 2000);
    };
    ws.onerror = () => {
      if (wsRef.current === ws) setStatus(hasConnectedRef.current ? "connecting" : "error");
    };
    ws.onmessage = async (e) => {
      if (wsRef.current !== ws) return;
      const data = typeof e.data === "string"
        ? e.data
        : e.data instanceof ArrayBuffer
          ? new TextDecoder().decode(e.data)
          : e.data instanceof Blob
            ? await e.data.text()
            : String(e.data);
      if (wsRef.current !== ws) return;
      try {
        const raw = JSON.parse(data) as IncomingServerEvent & { speech_probability?: number };
        if (raw.type === "noise") {
          // Server VAD: sample the speech probability while the user is NOT
          // speaking (sub-onset frames) to estimate the background noise floor.
          const prob = raw.speech_probability;
          if (typeof prob === "number" && prob < VAD_SPEECH_ONSET) {
            noiseFloorRef.current = noiseFloorRef.current === null
              ? prob
              : noiseFloorRef.current * 0.85 + prob * 0.15;
            setBackgroundNoise(noiseFloorRef.current < NOISY_BACKGROUND_PROB ? "good" : "poor");
          }
          return;
        }
        const event = normalizeServerEvent(raw);
        console.info("WebSocket server event:", event);
        if (event.epoch !== undefined) setEpoch(event.epoch);
        onEventRef.current(event);
      } catch (error) {
        console.error("Malformed WebSocket server message:", data, error);
      }
    };
  }, []);

  // Reconnect only when the token appears/disappears (login/logout) — not when
  // its value rotates, so a mid-session refresh keeps the socket alive.
  const hasToken = token !== null;
  useEffect(() => {
    clearTimeout(reconnectTimer.current);
    reconnectAttemptsRef.current = 0;
    hasConnectedRef.current = false;
    const existing = wsRef.current;
    wsRef.current = null;
    existing?.close();

    if (!hasToken) {
      setStatus("disconnected");
      return () => {
        clearTimeout(reconnectTimer.current);
      };
    }

    connect();
    return () => {
      clearTimeout(reconnectTimer.current);
      const current = wsRef.current;
      wsRef.current = null;
      current?.close();
    };
  }, [connect, hasToken]);

  // A freshly minted token after a server-side close (e.g. the 10-minute
  // quota window) re-establishes the connection. A live socket is left alone.
  useEffect(() => {
    const ws = wsRef.current;
    if (hasToken && (!ws || ws.readyState === WebSocket.CLOSED)) {
      connect();
    }
  }, [token, hasToken, connect]);

  const sendControl = useCallback(
    (action: string, ep?: number, extra?: ControlExtra) => {
      const ws = wsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN) {
        const msg: Record<string, unknown> = { action, epoch: ep ?? epoch, sample_rate: 16000 };
        if (extra?.resumePosition !== undefined) {
          msg.resume_position = extra.resumePosition;
        }
        if (extra?.settings) {
          msg.settings = extra.settings;
        }
        if (extra?.resume) {
          msg.resume = extra.resume;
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

  return { status, epoch, sendControl, sendAudio, backgroundNoise };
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
  const activeRef = useRef(active);
  activeRef.current = active;
  const epochRef = useRef(epoch);
  epochRef.current = epoch;

  const start = useCallback(async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          sampleRate: 16000,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      streamRef.current = stream;
      const ctx = new AudioContext({ sampleRate: 16000 });
      ctxRef.current = ctx;
      await ctx.audioWorklet.addModule(workletURL);
      const source = ctx.createMediaStreamSource(stream);
      const preamp = ctx.createGain();
      preamp.gain.value = MIC_PREAMPLIFIER_GAIN;
      const compressor = ctx.createDynamicsCompressor();
      compressor.threshold.value = -24;
      compressor.knee.value = 12;
      compressor.ratio.value = 8;
      compressor.attack.value = 0.003;
      compressor.release.value = 0.25;
      const node = new AudioWorkletNode(ctx, "pcm-processor");
      node.port.onmessage = (e) => {
        const pcm16 = e.data as ArrayBuffer;
        if (activeRef.current) {
          sendAudio(pcm16);
        }
      };
      const sink = ctx.createGain();
      sink.gain.value = 0;
      source.connect(preamp);
      preamp.connect(compressor);
      compressor.connect(node);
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
    setRecording(false);
  }, []);

  useEffect(() => () => stop(), [stop]);

  return { recording, error, start, stop };
}

// Software preamp applied before the compressor so recitation is picked up
// at a usable level even when the phone is lying on a table. The compressor
// acts as a limiter so louder/close-mic speech does not clip.
const MIC_PREAMPLIFIER_GAIN = 4;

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
