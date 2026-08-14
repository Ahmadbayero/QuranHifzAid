import { useState } from "react";
import { createPortal } from "react-dom";
import { Settings2, X } from "lucide-react";
import type { QuranMetadata, SessionSettings } from "../types";
import { PASSAGE_OPTIONS, settingsError } from "../lib/session";
import { t, isRTL } from "../lib/i18n";

interface Props {
  settings: SessionSettings;
  metadata: QuranMetadata | null;
  onApply: (settings: SessionSettings) => void;
  onCancel: () => void;
}

const selectClass =
  "w-full rounded-xl border border-stone-700 bg-stone-800 px-3 py-2.5 text-sm text-stone-100 focus:outline-none focus:border-emerald-600";
const labelClass = "block text-xs font-semibold text-stone-400 mb-1.5";

export function SessionSettingsModal({ settings, metadata, onApply, onCancel }: Props) {
  const [draft, setDraft] = useState<SessionSettings>({ ...settings });
  const error = settingsError(draft, metadata);
  const dir = isRTL ? "rtl" : "ltr";

  const selectedSurah = metadata?.surahs.find((s) => s.number === draft.start_surah);
  const ayahCount = selectedSurah?.ayah_count ?? 0;
  const rangeLimit = draft.range_type === "juz" ? 30 : 114;

  const rangeOptions = (() => {
    if (!metadata) return [];
    if (draft.range_type === "juz") {
      return metadata.juz.map((j) => ({ value: j.juz, label: `${t(["settings", "juz"])} ${j.juz}` }));
    }
    return metadata.surahs.map((s) => ({ value: s.number, label: `${s.number}. ${s.name}` }));
  })();

  const surahSelect = (
    value: number | null,
    onChange: (surah: number) => void,
    id: string,
  ) => (
    <select
      id={id}
      className={selectClass}
      dir="rtl"
      value={value ?? ""}
      onChange={(e) => onChange(Number(e.target.value))}
    >
      {value === null && <option value="" disabled>{t(["settings", "chooseSurah"])}</option>}
      {(metadata?.surahs ?? []).map((s) => (
        <option key={s.number} value={s.number}>
          {s.number}. {s.name}
        </option>
      ))}
    </select>
  );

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
              <h2 className="text-base font-semibold text-stone-100">{t(["modes", draft.mode, "label"])}</h2>
              <p className="text-xs text-stone-400 mt-0.5">{t(["modes", draft.mode, "description"])}</p>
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
                <span className="text-sm text-stone-200">{t(["settings", "autoDetect"])}</span>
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
                    {surahSelect(draft.start_surah, (surah) => setDraft({ ...draft, start_surah: surah, start_ayah: 1 }), "normal-surah")}
                  </div>
                  <div>
                    <label className={labelClass} htmlFor="normal-ayah">{t(["settings", "startAyah"])}</label>
                    <select
                      id="normal-ayah"
                      className={selectClass}
                      value={draft.start_ayah ?? 1}
                      onChange={(e) => setDraft({ ...draft, start_ayah: Number(e.target.value) })}
                    >
                      {Array.from({ length: ayahCount }, (_, i) => i + 1).map((n) => (
                        <option key={n} value={n}>{n}</option>
                      ))}
                    </select>
                  </div>
                </div>
              )}
            </>
          )}

          {draft.mode === "interactive" && (
            <>
              <div>
                <label className={labelClass} htmlFor="interactive-surah">{t(["settings", "surah"])}</label>
                {surahSelect(draft.start_surah, (surah) => setDraft({ ...draft, start_surah: surah, start_ayah: 1 }), "interactive-surah")}
              </div>
              <div>
                <label className={labelClass} htmlFor="interactive-ayah">{t(["settings", "startAyah"])}</label>
                <select
                  id="interactive-ayah"
                  className={selectClass}
                  value={draft.start_ayah ?? 1}
                  onChange={(e) => setDraft({ ...draft, start_ayah: Number(e.target.value) })}
                >
                  {Array.from({ length: ayahCount }, (_, i) => i + 1).map((n) => (
                    <option key={n} value={n}>{n}</option>
                  ))}
                </select>
              </div>
              <div>
                <span className={labelClass}>{t(["settings", "whoStarts"])}</span>
                <div className="grid grid-cols-2 gap-2">
                  {(["user", "app"] as const).map((starter) => (
                    <button
                      key={starter}
                      onClick={() => setDraft({ ...draft, starter })}
                      className={`rounded-xl px-3 py-2.5 text-sm font-semibold transition-colors ${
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
                {surahSelect(draft.start_surah, (surah) => setDraft({ ...draft, start_surah: surah, start_ayah: 1 }), "teacher-surah")}
              </div>
              <div>
                <label className={labelClass} htmlFor="teacher-ayah">{t(["settings", "startAyah"])}</label>
                <select
                  id="teacher-ayah"
                  className={selectClass}
                  value={draft.start_ayah ?? 1}
                  onChange={(e) => setDraft({ ...draft, start_ayah: Number(e.target.value) })}
                >
                  {Array.from({ length: ayahCount }, (_, i) => i + 1).map((n) => (
                    <option key={n} value={n}>{n}</option>
                  ))}
                </select>
              </div>
              <label className="flex items-center justify-between rounded-2xl bg-stone-800/60 px-4 py-3 cursor-pointer">
                <span className="text-sm text-stone-200">{t(["settings", "showVerse"])}</span>
                <input
                  type="checkbox"
                  checked={draft.show_verse}
                  onChange={(e) => setDraft({ ...draft, show_verse: e.target.checked })}
                  className="h-4 w-4 accent-emerald-600"
                />
              </label>
              <p className="text-xs text-stone-500 leading-5">{t(["settings", "teacherHint"])}</p>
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
                      className={`rounded-xl px-3 py-2.5 text-sm font-semibold transition-colors ${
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
                  <select
                    id="quiz-from"
                    className={selectClass}
                    dir={draft.range_type === "surah" ? "rtl" : dir}
                    value={draft.range_start}
                    onChange={(e) => setDraft({ ...draft, range_start: Number(e.target.value) })}
                  >
                    {rangeOptions.map((o) => (
                      <option key={o.value} value={o.value}>{o.label}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className={labelClass} htmlFor="quiz-to">{t(["settings", "rangeTo"])}</label>
                  <select
                    id="quiz-to"
                    className={selectClass}
                    dir={draft.range_type === "surah" ? "rtl" : dir}
                    value={draft.range_end}
                    onChange={(e) => setDraft({ ...draft, range_end: Number(e.target.value) })}
                  >
                    {rangeOptions.map((o) => (
                      <option key={o.value} value={o.value}>{o.label}</option>
                    ))}
                  </select>
                </div>
              </div>
              <div>
                <span className={labelClass}>{t(["settings", "passageLength"])}</span>
                <div className="flex gap-2">
                  {PASSAGE_OPTIONS.map((n) => (
                    <button
                      key={n}
                      onClick={() => setDraft({ ...draft, passage_ayahs: n })}
                      className={`flex-1 rounded-xl px-3 py-2.5 text-sm font-semibold transition-colors ${
                        draft.passage_ayahs === n
                          ? "bg-emerald-600 text-white"
                          : "bg-stone-800 text-stone-300 hover:bg-stone-700"
                      }`}
                    >
                      {n} {t(["settings", n === 1 ? "ayahSingular" : "ayahPlural"])}
                    </button>
                  ))}
                </div>
                <p className="mt-2 text-xs text-stone-500 leading-5">{t(["settings", "quizHint"])}</p>
              </div>
              {rangeLimit > 0 && draft.range_start > draft.range_end && (
                <p className="text-xs text-red-400">{t(["settings", "invalidRange"])}</p>
              )}
            </>
          )}
        </div>

        {error && (
          <p className="text-sm text-red-400 mb-3">{t(["settings", "errors", error])}</p>
        )}

        <div className="flex gap-2">
          <button
            onClick={onCancel}
            className="flex-1 rounded-xl bg-stone-800 px-4 py-3 text-sm font-semibold text-stone-300 hover:bg-stone-700 transition-colors"
          >
            {t(["settings", "cancel"])}
          </button>
          <button
            onClick={() => !error && onApply(draft)}
            disabled={Boolean(error)}
            className="flex-1 rounded-xl bg-emerald-600 px-4 py-3 text-sm font-semibold text-white hover:bg-emerald-700 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
          >
            {t(["settings", "apply"])}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
