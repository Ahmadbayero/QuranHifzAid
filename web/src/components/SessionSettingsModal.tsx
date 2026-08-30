import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { ChevronDown, Settings2, X } from "lucide-react";
import type { QuranMetadata, SessionSettings } from "../types";
import { PASSAGE_OPTIONS, settingsError } from "../lib/session";
import { t, isRTL } from "../lib/i18n";
import { EntityPicker, type EntityPickerItem } from "./EntityPicker";
import { fetchSurahAyahs, prefetchSurahAyahs } from "../lib/quran";

interface Props {
  settings: SessionSettings;
  metadata: QuranMetadata | null;
  onApply: (settings: SessionSettings) => void;
  onCancel: () => void;
}

const labelClass = "block text-sm font-semibold text-stone-400 mb-1.5";
const pickerTriggerClass =
  "w-full flex items-center justify-between gap-2 rounded-xl border border-stone-700 bg-stone-800 px-3 py-2.5 text-base text-stone-100 focus:outline-none focus:border-emerald-600 transition-colors hover:border-stone-600";

export function SessionSettingsModal({ settings, metadata, onApply, onCancel }: Props) {
  const [draft, setDraft] = useState<SessionSettings>({ ...settings });
  const error = settingsError(draft, metadata);
  const dir = isRTL ? "rtl" : "ltr";

  // Which picker overlay is open
  const [openPicker, setOpenPicker] = useState<"surah" | "surah-from" | "surah-to" | "juz-from" | "juz-to" | "ayah" | null>(null);

  const selectedSurah = metadata?.surahs.find((s) => s.number === draft.start_surah);
  const ayahCount = selectedSurah?.ayah_count ?? 0;

  const surahItems: EntityPickerItem[] = useMemo(
    () =>
      (metadata?.surahs ?? []).map((s) => ({
        value: s.number,
        primaryLabel: s.name,
        secondaryLabel: String(s.ayah_count),
        numericLabel: String(s.number),
        arabic: true,
      })),
    [metadata],
  );

  const juzItems: EntityPickerItem[] = useMemo(
    () =>
      (metadata?.juz ?? []).map((j) => ({
        value: j.juz,
        primaryLabel: `${t(["settings", "juz"])} ${j.juz}`,
        numericLabel: String(j.juz),
      })),
    [metadata],
  );

  const [ayahItems, setAyahItems] = useState<EntityPickerItem[]>([]);

  useEffect(() => {
    const surah = selectedSurah?.number;
    if (!surah) {
      setAyahItems([]);
      return;
    }

    let cancelled = false;
    setAyahItems(
      Array.from({ length: ayahCount }, (_, i) => i + 1).map((ayah) => ({
        value: ayah,
        primaryLabel: String(ayah),
        numericLabel: String(ayah),
      })),
    );
    fetchSurahAyahs(surah)
      .then((ayahs) => {
        if (cancelled) return;
        setAyahItems(
          ayahs.map((ayah) => ({
            value: ayah.ayah,
            primaryLabel: ayah.text,
            numericLabel: String(ayah.ayah),
            arabic: true,
          })),
        );
      })
      .catch(() => {});

    return () => {
      cancelled = true;
    };
  }, [ayahCount, selectedSurah?.number]);

  const surahTrigger = (value: number | null, id: string, pickerKey: "surah" | "surah-from" | "surah-to") => {
    const surah = metadata?.surahs.find((s) => s.number === value);
    return (
      <button
        id={id}
        type="button"
        onClick={() => setOpenPicker(pickerKey)}
        className={pickerTriggerClass}
        dir="rtl"
      >
        <span className={surah ? "text-stone-100" : "text-stone-500"} style={surah ? { fontFamily: "'Amiri', serif" } : undefined}>
          {surah ? `${surah.number}. ${surah.name}` : t(["settings", "chooseSurah"])}
        </span>
        <ChevronDown size={16} className="text-stone-500 shrink-0" />
      </button>
    );
  };

  const juzTrigger = (value: number, id: string, pickerKey: "juz-from" | "juz-to") => (
    <button
      id={id}
      type="button"
      onClick={() => setOpenPicker(pickerKey)}
      className={pickerTriggerClass}
      dir={dir}
    >
      <span className="text-stone-100">
        {t(["settings", "juz"])} {value}
      </span>
      <ChevronDown size={16} className="text-stone-500 shrink-0" />
    </button>
  );

  const ayahTrigger = (value: number, id: string) => (
    <button
      id={id}
      type="button"
      onClick={() => setOpenPicker("ayah")}
      className={pickerTriggerClass}
      dir={dir}
    >
      <span className="text-stone-100">{value}</span>
      <ChevronDown size={16} className="text-stone-500 shrink-0" />
    </button>
  );

  // Handle picker selection based on which picker is open
  const handlePickerSelect = (value: number) => {
    // Warm the ayah-text cache as soon as a surah is picked so the verse
    // preview is ready by the time the user applies the settings.
    if (openPicker === "surah" || openPicker === "surah-from" || openPicker === "surah-to") {
      prefetchSurahAyahs(value);
    }
    if (openPicker === "surah") {
      setDraft((d) => ({ ...d, start_surah: value, start_ayah: 1 }));
    } else if (openPicker === "ayah") {
      setDraft((d) => ({ ...d, start_ayah: value }));
    } else if (openPicker === "surah-from") {
      setDraft((d) => ({ ...d, range_start: value }));
    } else if (openPicker === "surah-to") {
      setDraft((d) => ({ ...d, range_end: value }));
    } else if (openPicker === "juz-from") {
      setDraft((d) => ({ ...d, range_start: value }));
    } else if (openPicker === "juz-to") {
      setDraft((d) => ({ ...d, range_end: value }));
    }
  };

  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-start sm:items-center justify-center p-4 overflow-y-auto">
      <button onClick={onCancel} className="absolute inset-0 bg-black/50 backdrop-blur-[2px]" aria-label="Close settings" />
      <div
        className="relative w-full max-w-md my-auto rounded-3xl border border-stone-700 bg-stone-900 p-5 shadow-2xl animate-slide-down"
        dir={dir}
        role="dialog"
        aria-label={t(["settings", "title"])}
      >
        <div className="flex items-start justify-between gap-3 pb-4 border-b border-stone-700">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-emerald-900/60 text-emerald-300 flex items-center justify-center">
              <Settings2 size={18} />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-stone-100">{t(["modes", draft.mode, "label"])}</h2>
              <p className="text-sm text-stone-400 mt-0.5">{t(["modes", draft.mode, "description"])}</p>
            </div>
          </div>
          <button
            onClick={onCancel}
            className="rounded-full p-2 text-stone-500 hover:bg-stone-800 hover:text-stone-200 transition-colors"
            aria-label="Close"
          >
            <X size={16} />
          </button>
        </div>

        <div className="py-4 space-y-4">
          {draft.mode === "normal" && (
            <>
              <label className="flex items-center justify-between rounded-2xl bg-stone-800/60 px-4 py-3 cursor-pointer">
                <span className="text-base text-stone-200">{t(["settings", "autoDetect"])}</span>
                <input
                  type="checkbox"
                  checked={draft.auto_detect}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      auto_detect: e.target.checked,
                      start_surah: e.target.checked ? null : (draft.start_surah ?? 1),
                      start_ayah: e.target.checked ? null : (draft.start_ayah ?? 1),
                    })
                  }
                  className="h-4 w-4 accent-emerald-600"
                />
              </label>
              {!draft.auto_detect && (
                <div className="space-y-3">
                  <div>
                    <label className={labelClass} htmlFor="normal-surah">{t(["settings", "surah"])}</label>
                    {surahTrigger(draft.start_surah, "normal-surah", "surah")}
                  </div>
                  <div>
                    <label className={labelClass} htmlFor="normal-ayah">{t(["settings", "startAyah"])}</label>
                    {ayahTrigger(draft.start_ayah ?? 1, "normal-ayah")}
                  </div>
                </div>
              )}
            </>
          )}

          {draft.mode === "interactive" && (
            <>
              <div>
                <label className={labelClass} htmlFor="interactive-surah">{t(["settings", "surah"])}</label>
                {surahTrigger(draft.start_surah, "interactive-surah", "surah")}
              </div>
              <div>
                <label className={labelClass} htmlFor="interactive-ayah">{t(["settings", "startAyah"])}</label>
                {ayahTrigger(draft.start_ayah ?? 1, "interactive-ayah")}
              </div>
              <div>
                <span className={labelClass}>{t(["settings", "whoStarts"])}</span>
                <div className="grid grid-cols-2 gap-2">
                  {(["user", "app"] as const).map((starter) => (
                    <button
                      key={starter}
                      onClick={() => setDraft({ ...draft, starter })}
                      className={`rounded-xl px-3 py-2.5 text-base font-semibold transition-colors ${
                        draft.starter === starter
                          ? "bg-emerald-600 text-white"
                          : "bg-stone-800 text-stone-300 hover:bg-stone-700"
                      }`}
                    >
                      {t(["settings", starter === "user" ? "userStarts" : "appStarts"])}
                    </button>
                  ))}
                </div>
              </div>
            </>
          )}

          {draft.mode === "teacher" && (
            <>
              <div>
                <label className={labelClass} htmlFor="teacher-surah">{t(["settings", "surah"])}</label>
                {surahTrigger(draft.start_surah, "teacher-surah", "surah")}
              </div>
              <div>
                <label className={labelClass} htmlFor="teacher-ayah">{t(["settings", "startAyah"])}</label>
                {ayahTrigger(draft.start_ayah ?? 1, "teacher-ayah")}
              </div>
              <label className="flex items-center justify-between rounded-2xl bg-stone-800/60 px-4 py-3 cursor-pointer">
                <span className="text-base text-stone-200">{t(["settings", "showVerse"])}</span>
                <input
                  type="checkbox"
                  checked={draft.show_verse}
                  onChange={(e) => setDraft({ ...draft, show_verse: e.target.checked })}
                  className="h-4 w-4 accent-emerald-600"
                />
              </label>
              <p className="text-sm text-stone-500 leading-5">{t(["settings", "teacherHint"])}</p>
            </>
          )}

          {draft.mode === "quiz" && (
            <>
              <div>
                <span className={labelClass}>{t(["settings", "rangeType"])}</span>
                <div className="grid grid-cols-2 gap-2">
                  {(["surah", "juz"] as const).map((rangeType) => (
                    <button
                      key={rangeType}
                      onClick={() =>
                        setDraft({
                          ...draft,
                          range_type: rangeType,
                          range_start: rangeType === "juz" ? 30 : 114,
                          range_end: rangeType === "juz" ? 30 : 114,
                        })
                      }
                      className={`rounded-xl px-3 py-2.5 text-base font-semibold transition-colors ${
                        draft.range_type === rangeType
                          ? "bg-emerald-600 text-white"
                          : "bg-stone-800 text-stone-300 hover:bg-stone-700"
                      }`}
                    >
                      {t(["settings", rangeType === "surah" ? "surahRange" : "juzRange"])}
                    </button>
                  ))}
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className={labelClass} htmlFor="quiz-from">{t(["settings", "rangeFrom"])}</label>
                  {draft.range_type === "juz"
                    ? juzTrigger(draft.range_start, "quiz-from", "juz-from")
                    : surahTrigger(draft.range_start, "quiz-from", "surah-from")}
                </div>
                <div>
                  <label className={labelClass} htmlFor="quiz-to">{t(["settings", "rangeTo"])}</label>
                  {draft.range_type === "juz"
                    ? juzTrigger(draft.range_end, "quiz-to", "juz-to")
                    : surahTrigger(draft.range_end, "quiz-to", "surah-to")}
                </div>
              </div>
              <div>
                <span className={labelClass}>{t(["settings", "passageLength"])}</span>
                <div className="flex gap-2">
                  {PASSAGE_OPTIONS.map((n) => (
                    <button
                      key={n}
                      onClick={() => setDraft({ ...draft, passage_ayahs: n })}
                      className={`flex-1 rounded-xl px-3 py-2.5 text-base font-semibold transition-colors ${
                        draft.passage_ayahs === n
                          ? "bg-emerald-600 text-white"
                          : "bg-stone-800 text-stone-300 hover:bg-stone-700"
                      }`}
                    >
                      {n} {t(["settings", n === 1 ? "ayahSingular" : "ayahPlural"])}
                    </button>
                  ))}
                </div>
                <p className="mt-2 text-sm text-stone-500 leading-5">{t(["settings", "quizHint"])}</p>
              </div>
              {draft.range_start > draft.range_end && (
                <p className="text-sm text-red-400">{t(["settings", "invalidRange"])}</p>
              )}
            </>
          )}
        </div>

        {error && (
          <p className="text-base text-red-400 mb-3">{t(["settings", "errors", error])}</p>
        )}

        <div className="flex gap-2">
          <button
            onClick={onCancel}
            className="flex-1 rounded-xl bg-stone-800 px-4 py-3 text-base font-semibold text-stone-300 hover:bg-stone-700 transition-colors"
          >
            {t(["settings", "cancel"])}
          </button>
          <button
            onClick={() => !error && onApply(draft)}
            disabled={Boolean(error)}
            className="flex-1 rounded-xl bg-emerald-600 px-4 py-3 text-base font-semibold text-white hover:bg-emerald-700 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
          >
            {t(["settings", "apply"])}
          </button>
        </div>
      </div>

      {openPicker && (
        <EntityPicker
          items={
            openPicker === "surah" || openPicker === "surah-from" || openPicker === "surah-to"
              ? surahItems
              : openPicker === "ayah"
                ? ayahItems
                : juzItems
          }
          selectedValue={
            openPicker === "surah"
              ? draft.start_surah
              : openPicker === "ayah"
                ? draft.start_ayah ?? 1
                : openPicker === "surah-from" || openPicker === "juz-from"
                  ? draft.range_start
                  : draft.range_end
          }
          onSelect={handlePickerSelect}
          onClose={() => setOpenPicker(null)}
          title={
            openPicker === "surah" || openPicker === "surah-from" || openPicker === "surah-to"
              ? t(["navigator", "title"])
              : openPicker === "ayah"
                ? t(["navigator", "ayahTitle"])
                : t(["navigator", "juzTitle"])
          }
          searchPlaceholder={
            openPicker === "surah" || openPicker === "surah-from" || openPicker === "surah-to"
              ? t(["navigator", "searchPlaceholder"])
              : openPicker === "ayah"
                ? t(["navigator", "ayahSearchPlaceholder"])
                : t(["navigator", "juzSearchPlaceholder"])
          }
          emptyText={
            openPicker === "surah" || openPicker === "surah-from" || openPicker === "surah-to"
              ? t(["navigator", "empty"])
              : openPicker === "ayah"
                ? t(["navigator", "ayahEmpty"])
                : t(["navigator", "juzEmpty"])
          }
        />
      )}
    </div>,
    document.body,
  );
}
