export type SessionState =
  | "idle"
  | "listening"
  | "detecting"
  | "locked"
  | "correcting"
  | "lost";

export type MessageType =
  | "ready"
  | "state"
  | "position"
  | "suspected_mistake"
  | "confirmed_mistake"
  | "skip"
  | "repetition"
  | "hesitation"
  | "correction"
  | "error"
  | "pause_audio";

export interface VersePayload {
  surah: number;
  surah_name: string;
  ayah: number;
  text: string;
  word_index: number;
  flat_index: number;
  detail?: string;
  expected?: string[];
  heard?: string[];
  confidence?: number;
  audio_url?: string;
}

export interface ServerEvent {
  type: MessageType;
  epoch: number;
  sequence: number;
  state: SessionState;
  payload: VersePayload & { detail?: string };
}
