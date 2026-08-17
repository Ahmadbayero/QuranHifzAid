import type { QuranMetadata, SurahAyah } from "../types";

const INFERENCE_API_BASE = import.meta.env.VITE_API_BASE ?? window.location.origin;

export async function fetchQuranMetadata(): Promise<QuranMetadata> {
  const res = await fetch(new URL("/api/quran/metadata", INFERENCE_API_BASE).toString());
  if (!res.ok) throw new Error(`Quran metadata failed: HTTP ${res.status}`);
  return res.json();
}

// Ayah text is static per surah, so cache the promise per surah: repeat picks
// are instant and concurrent callers share one in-flight request.
const ayahCache = new Map<number, Promise<SurahAyah[]>>();

export function fetchSurahAyahs(surah: number): Promise<SurahAyah[]> {
  let cached = ayahCache.get(surah);
  if (!cached) {
    cached = fetch(new URL(`/api/quran/surahs/${surah}/ayahs`, INFERENCE_API_BASE).toString())
      .then((res) => {
        if (!res.ok) throw new Error(`Surah ayahs failed: HTTP ${res.status}`);
        return res.json();
      })
      .then((data) => data.ayahs as SurahAyah[]);
    cached.catch(() => ayahCache.delete(surah)); // evict failures so retries work
    ayahCache.set(surah, cached);
  }
  return cached;
}

/** Fire-and-forget warm-up so the text is ready by the time it's needed. */
export function prefetchSurahAyahs(surah: number): void {
  fetchSurahAyahs(surah).catch(() => {});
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
