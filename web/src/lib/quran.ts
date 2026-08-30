import type { QuranMetadata, SurahAyah } from "../types";
import metadataJson from "../data/quran-metadata.json";

// Surah/juz metadata is static and tiny (~13 KB) — bundled synchronously so
// the pickers render instantly with no dependency on the inference API.
export const QURAN_METADATA: QuranMetadata = metadataJson;

// Ayah text (~1.7 MB) is also static but too big for the main bundle, so it
// ships as a lazy-loaded chunk that Vite serves from the static host. Loaded
// once, then cached in memory for the rest of the session.
interface RawAyah {
  ayah: number;
  text: string;
  verse_index: number;
  start_flat_index: number;
}

let ayahDataPromise: Promise<Record<string, RawAyah[]>> | null = null;

function loadAyahData(): Promise<Record<string, RawAyah[]>> {
  if (!ayahDataPromise) {
    ayahDataPromise = import("../data/quran-ayahs.json").then(
      (mod) => mod.default as unknown as Record<string, RawAyah[]>,
    );
    ayahDataPromise.catch(() => {
      ayahDataPromise = null; // allow retry after a failed chunk load
    });
  }
  return ayahDataPromise;
}

export function fetchSurahAyahs(surah: number): Promise<SurahAyah[]> {
  return loadAyahData().then((data) => {
    const surahName = QURAN_METADATA.surahs[surah - 1]?.name ?? "";
    return (data[String(surah)] ?? []).map((a) => ({
      surah,
      surah_name: surahName,
      ...a,
    }));
  });
}

/** Fire-and-forget warm-up so the text is ready by the time it's needed. */
export function prefetchSurahAyahs(_surah: number): void {
  loadAyahData().catch(() => {});
}

/** Warm the whole ayah chunk (e.g. on app mount). */
export function warmQuranData(): void {
  loadAyahData().catch(() => {});
}

// Arabic-aware search helper: strip diacritics and normalize alef/taa variants
// so "الرحمن" matches "ٱلرَّحْمَٰنِ" and vice versa.
export function normalizeArabicSearch(value: string): string {
  return value
    .replace(/[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06edـ﻿]/g, "")
    .replace(/[أإآٱ]/g, "ا")
    .replace(/ى/g, "ي")
    .replace(/ة/g, "ه")
    .replace(/سوره\s*/g, "")
    .replace(/[٠-٩]/g, (digit) => String("٠١٢٣٤٥٦٧٨٩".indexOf(digit)))
    .replace(/[۰-۹]/g, (digit) => String("۰۱۲۳۴۵۶۷۸۹".indexOf(digit)))
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}
