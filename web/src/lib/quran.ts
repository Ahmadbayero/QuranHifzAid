import type { QuranMetadata, SurahAyah } from "../types";

const INFERENCE_API_BASE = import.meta.env.VITE_API_BASE ?? window.location.origin;

export async function fetchQuranMetadata(): Promise<QuranMetadata> {
  const res = await fetch(new URL("/api/quran/metadata", INFERENCE_API_BASE).toString());
  if (!res.ok) throw new Error(`Quran metadata failed: HTTP ${res.status}`);
  return res.json();
}

export async function fetchSurahAyahs(surah: number): Promise<SurahAyah[]> {
  const res = await fetch(new URL(`/api/quran/surahs/${surah}/ayahs`, INFERENCE_API_BASE).toString());
  if (!res.ok) throw new Error(`Surah ayahs failed: HTTP ${res.status}`);
  const data = await res.json();
  return data.ayahs as SurahAyah[];
}

// Arabic-aware search helper: strip diacritics and normalize alef/taa variants
// so "الرحمن" matches "ٱلرَّحْمَٰنِ" and vice versa.
export function normalizeArabicSearch(value: string): string {
  return value
    .replace(/[ً-ٰٟـ﻿]/g, "")
    .replace(/[أإآٱ]/g, "ا")
    .replace(/ى/g, "ي")
    .replace(/ة/g, "ه")
    .replace(/سُورَةُ/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}
