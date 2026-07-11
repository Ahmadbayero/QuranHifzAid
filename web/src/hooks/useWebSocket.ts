import { useCallback, useEffect, useRef, useState } from "react";
import type { ServerEvent, SessionState } from "../types";

type ConnectionStatus = "disconnected" | "connecting" | "connected" | "error";

export function useWebSocket(onEvent: (event: ServerEvent) => void) {
  const wsRef = useRef<WebSocket | null>(null);
  const [status, setStatus] = useState<ConnectionStatus>("disconnected");
  const [epoch, setEpoch] = useState(0);
  const reconnectTimer = useRef<number>(0);
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  const connect = useCallback(() => {
    const wsUrl = import.meta.env.VITE_WS_URL
      ?? `${location.protocol === "https:" ? "wss:" : "ws:"}//${location.host}/ws`;
    setStatus("connecting");
    const ws = new WebSocket(wsUrl);
    ws.binaryType = "arraybuffer";
    wsRef.current = ws;

    ws.onopen = () => setStatus("connected");
    ws.onclose = () => {
      setStatus("disconnected");
      reconnectTimer.current = window.setTimeout(connect, 2000);
    };
    ws.onerror = () => setStatus("error");
    ws.onmessage = (e) => {
      try {
        const event = JSON.parse(e.data) as ServerEvent;
        if (event.epoch !== undefined) setEpoch(event.epoch);
        onEventRef.current(event);
      } catch {
        // ignore malformed
      }
    };
  }, []);

  useEffect(() => {
    connect();
    return () => {
      clearTimeout(reconnectTimer.current);
      wsRef.current?.close();
    };
  }, [connect]);

  const sendControl = useCallback(
    (action: string, ep?: number) => {
      const ws = wsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ action, epoch: ep ?? epoch, sample_rate: 16000 }));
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
        audio: { channelCount: 1, sampleRate: 16000, echoCancellation: true, noiseSuppression: true },
      });
      streamRef.current = stream;
      const ctx = new AudioContext({ sampleRate: 16000 });
      ctxRef.current = ctx;
      await ctx.audioWorklet.addModule(workletURL);
      const source = ctx.createMediaStreamSource(stream);
      const node = new AudioWorkletNode(ctx, "pcm-processor");
      node.port.onmessage = (e) => {
        if (activeRef.current) {
          sendAudio(e.data as ArrayBuffer);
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
    setRecording(false);
  }, []);

  useEffect(() => () => stop(), [stop]);

  return { recording, error, start, stop };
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

export type { ConnectionStatus, SessionState };
