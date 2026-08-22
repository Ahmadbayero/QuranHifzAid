export type SessionState =
  | "idle"
  | "listening"
  | "detecting"
  | "locked"
  | "correcting"
  | "lost"
  | "app_reciting";

export type SessionMode = "normal" | "interactive" | "quiz" | "teacher";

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
  | "app_recitation"
  | "noise"
  | "error"
  | "pause_audio";

export interface SessionSettings {
  mode: SessionMode;
  auto_detect: boolean;
  start_surah: number | null;
  start_ayah: number | null;
  starter: "app" | "user";
  range_type: "surah" | "juz";
  range_start: number;
  range_end: number;
  passage_ayahs: number;
  /** Teacher mode: show the whole verse while the user recites (off = keep the blur). */
  show_verse: boolean;
}

export interface ResumeContext {
  settings: SessionSettings;
  position: number | null;
  phase: "user" | "app";
  round_progress: number;
}

export interface SurahSummary {
  number: number;
  name: string;
  ayah_count: number;
  start_flat_index: number;
}

export interface JuzSummary {
  juz: number;
  start: { surah: number; ayah: number };
  end: { surah: number; ayah: number };
}

export interface QuranMetadata {
  surahs: SurahSummary[];
  juz: JuzSummary[];
}

export interface SurahAyah {
  surah: number;
  surah_name: string;
  ayah: number;
  text: string;
  verse_index: number;
  start_flat_index: number;
}

export interface CanonicalVerse {
  surah: number;
  surah_name: string;
  ayah: number;
  text: string;
}

export interface VersePayload extends CanonicalVerse {
  word_index: number;
  tracker_words?: string[];
  flat_index: number;
  next_verse?: CanonicalVerse | null;
  detail?: string;
  expected?: string[];
  heard?: string[];
  confidence?: number;
  audio_url?: string;
  /** Whole-ayah playback: the ayah's clips in order (app-recitation turns). */
  audio_urls?: string[];
  tentative?: boolean;
  round_progress?: number;
  range?: { type: "surah" | "juz"; start: number; end: number };
}

export interface ServerEvent {
  type: MessageType;
  epoch: number;
  sequence: number;
  state: SessionState;
  payload: VersePayload & { detail?: string };
}
