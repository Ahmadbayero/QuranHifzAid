import type { SessionMode, SessionSettings, QuranMetadata } from "../types";

export const PASSAGE_OPTIONS = [1, 3, 5] as const;

export function defaultSettings(mode: SessionMode): SessionSettings {
  return {
    mode,
    auto_detect: mode === "normal",
    start_surah: mode === "normal" ? null : 1,
    start_ayah: mode === "normal" ? null : 1,
    starter: "user",
    range_type: "surah",
    range_start: 114,
    range_end: 114,
    passage_ayahs: 3,
    show_verse: true,
  };
}

export function maxRangeValue(rangeType: "surah" | "juz"): number {
  return rangeType === "juz" ? 30 : 114;
}

/** Best-effort client-side validation; the server re-validates authoritatively. */
export function settingsError(settings: SessionSettings, metadata: QuranMetadata | null): string | null {
  if (settings.mode === "normal") {
    if (!settings.auto_detect && (settings.start_surah === null || settings.start_ayah === null)) {
      return "start_location_required";
    }
    if (!settings.auto_detect && metadata) {
      const surah = metadata.surahs.find((s) => s.number === settings.start_surah);
      if (!surah || !settings.start_ayah || settings.start_ayah < 1 || settings.start_ayah > surah.ayah_count) {
        return "invalid_ayah";
      }
    }
    return null;
  }
  if (settings.mode === "interactive" || settings.mode === "teacher") {
    if (settings.start_surah === null || settings.start_ayah === null) return "start_location_required";
    if (metadata) {
      const surah = metadata.surahs.find((s) => s.number === settings.start_surah);
      if (!surah || settings.start_ayah < 1 || settings.start_ayah > surah.ayah_count) return "invalid_ayah";
    }
    return null;
  }
  const limit = maxRangeValue(settings.range_type);
  if (settings.range_start < 1 || settings.range_end > limit || settings.range_start > settings.range_end) {
    return "invalid_range";
  }
  return null;
}
