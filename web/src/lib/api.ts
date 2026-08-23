import { supabase } from "./supabase";

const API_BASE = import.meta.env.VITE_APP_API_URL ?? "";
const isNgrokApi = API_BASE.includes("ngrok-free.dev") || API_BASE.includes("ngrok.app") || API_BASE.includes("ngrok.io");

export interface Entitlement {
  free_remaining: number;
  paid_remaining: number;
  topup_remaining: number;
  total_remaining: number;
  has_subscription: boolean;
  plan: string | null;
  period_end: string | null;
}

export interface InferenceSessionResponse {
  allowed: boolean;
  token?: string;
  session_id?: string;
  allowed_seconds?: number;
  entitlement?: Entitlement;
  reason?: string;
}

export interface MeResponse {
  user_id: string;
  email: string;
  entitlement: Entitlement;
}

export interface CheckoutResponse {
  checkout_url: string;
  session_id: string;
}

export interface MushafWord {
  position: number;
  line_number: number;
  char_type_name: string;
  code_v2: string;
  text_qpc_hafs: string;
  text_uthmani_simple: string;
}

export interface MushafVerse {
  verse_key: string;
  chapter_id: number;
  verse_number: number;
  juz_number: number;
  hizb_number: number;
  words: MushafWord[];
}

export interface MushafPage {
  page_number: number;
  total_pages: number;
  mushaf_id: number;
  font_url: string;
  verses: MushafVerse[];
}

const MUSHAF_CACHE_MS = 6 * 60 * 60 * 1000;
const mushafPageCache = new Map<string, { expiresAt: number; request: Promise<MushafPage> }>();

async function authFetch(path: string, options: RequestInit = {}) {
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session) throw new Error("Not authenticated");

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Authorization: `Bearer ${session.access_token}`,
    ...((options.headers as Record<string, string>) ?? {}),
  };

  if (isNgrokApi) {
    headers["ngrok-skip-browser-warning"] = "1";
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `HTTP ${res.status}`);
  }
  return res;
}

export async function getMe(): Promise<MeResponse> {
  const res = await authFetch("/api/me");
  return res.json();
}

export async function requestInferenceSession(): Promise<InferenceSessionResponse> {
  const res = await authFetch("/api/inference/request", { method: "POST" });
  return res.json();
}

function fetchMushafPage(path: string): Promise<MushafPage> {
  const cached = mushafPageCache.get(path);
  if (cached && cached.expiresAt > Date.now()) return cached.request;
  if (cached) mushafPageCache.delete(path);
  const request = authFetch(path)
    .then((res) => res.json() as Promise<MushafPage>)
    .then((page) => {
      const pagePath = `/api/quran/pages/${page.page_number}`;
      if (pagePath !== path) {
        mushafPageCache.set(pagePath, { expiresAt: Date.now() + MUSHAF_CACHE_MS, request: Promise.resolve(page) });
      }
      return page;
    })
    .catch((error) => {
      mushafPageCache.delete(path);
      throw error;
    });
  mushafPageCache.set(path, { expiresAt: Date.now() + MUSHAF_CACHE_MS, request });
  return request;
}

export function getMushafPage(pageNumber: number): Promise<MushafPage> {
  return fetchMushafPage(`/api/quran/pages/${pageNumber}`);
}

export function getMushafPageForVerse(surah: number, ayah: number): Promise<MushafPage> {
  return fetchMushafPage(`/api/quran/verse/${surah}/${ayah}/page`);
}

export const QURAN_RECITERS = [
  { id: 1, name: "AbdulBaset AbdulSamad", style: "Mujawwad" },
  { id: 2, name: "AbdulBaset AbdulSamad", style: "Murattal" },
  { id: 3, name: "Abdur-Rahman as-Sudais" },
  { id: 4, name: "Abu Bakr al-Shatri" },
  { id: 5, name: "Hani ar-Rifai" },
  { id: 6, name: "Mahmoud Khalil Al-Husary" },
  { id: 7, name: "Yasser Al-Dossary" },
  { id: 9, name: "Mohamed Siddiq al-Minshawi", style: "Murattal" },
  { id: 10, name: "Sa'ud ash-Shuraym" },
  { id: 11, name: "Mohamed al-Tablawi" },
] as const;

export type QuranReciterId = typeof QURAN_RECITERS[number]["id"];

const RECITER_AUDIO_PATHS: Record<QuranReciterId, string> = {
  1: "https://verses.quran.foundation/AbdulBaset/Mujawwad/mp3",
  2: "https://verses.quran.foundation/AbdulBaset/Murattal/mp3",
  3: "https://verses.quran.foundation/Sudais/mp3",
  4: "https://verses.quran.foundation/Shatri/mp3",
  5: "https://verses.quran.foundation/Rifai/mp3",
  6: "https://mirrors.quranicaudio.com/everyayah/Husary_64kbps",
  7: "https://everyayah.com/data/Yasser_Ad-Dussary_128kbps",
  9: "https://verses.quran.foundation/Minshawi/Murattal/mp3",
  10: "https://verses.quran.foundation/Shuraym/mp3",
  11: "https://mirrors.quranicaudio.com/everyayah/Mohammad_al_Tablaway_128kbps",
};

export function getVerseAudioUrl(reciterId: QuranReciterId, surah: number, ayah: number): string {
  const fileName = `${String(surah).padStart(3, "0")}${String(ayah).padStart(3, "0")}.mp3`;
  return `${RECITER_AUDIO_PATHS[reciterId]}/${fileName}`;
}

export function decodeJwtExp(token: string): number | null {
  try {
    const payload = token.split(".")[1];
    const json = JSON.parse(
      atob(payload.replace(/-/g, "+").replace(/_/g, "/")),
    );
    return typeof json.exp === "number" ? json.exp : null;
  } catch {
    return null;
  }
}

export async function createCheckout(
  plan: "monthly" | "yearly" | "topup",
  hours?: number,
): Promise<CheckoutResponse> {
  const res = await authFetch("/api/billing/checkout", {
    method: "POST",
    body: JSON.stringify(hours ? { plan, hours } : { plan }),
  });
  return res.json();
}
