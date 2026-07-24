export type SessionState =
  | "idle"
  | "listening"
  | "detecting"
  | "locked"
  | "correcting"
  | "verifying"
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
  | "correction_verified"
  | "error"
  | "pause_audio";

export interface CanonicalVerse {
  surah: number;
  surah_name: string;
  ayah: number;
  text: string;
}

export interface VersePayload extends CanonicalVerse {
  word_index: number;
  flat_index: number;
  next_verse?: CanonicalVerse | null;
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
