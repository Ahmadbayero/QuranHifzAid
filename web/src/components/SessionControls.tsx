import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { BookOpen, BookOpenText, Check, GraduationCap, HelpCircle, Layers3, Loader2, Play, Square, Users, X } from "lucide-react";
import type { SessionMode } from "../types";
import { t, isRTL } from "../lib/i18n";

interface Props {
  mode: SessionMode | null;
  recording: boolean;
  preparing?: boolean;
  disabled?: boolean;
  mobileVisible?: boolean;
  onMushafOpen: () => void;
  onGuideOpen: () => void;
  onModeSelect: (mode: SessionMode) => void;
  onToggle: () => void;
}

const MODES: { id: SessionMode; icon: typeof BookOpenText; key: string }[] = [
  { id: "normal", icon: BookOpenText, key: "normal" },
  { id: "interactive", icon: Users, key: "interactive" },
  { id: "quiz", icon: HelpCircle, key: "quiz" },
  { id: "teacher", icon: GraduationCap, key: "teacher" },
];

export function SessionControls({ mode, recording, preparing, disabled, mobileVisible = true, onMushafOpen, onGuideOpen, onModeSelect, onToggle }: Props) {
  const [modePickerOpen, setModePickerOpen] = useState(false);

  useEffect(() => {
    if (!modePickerOpen) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setModePickerOpen(false);
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [modePickerOpen]);

  return (
    <>
      <div
        className={`mobile-reading-controls fixed inset-x-0 bottom-0 z-40 flex justify-center px-3 pb-3 sm:pb-4 pointer-events-none${mobileVisible ? "" : " mobile-chrome-hidden"}`}
        role="navigation"
        aria-label={t(["navigation", "label"])}
      >
        <div className="session-controls-panel pointer-events-auto flex w-full max-w-xl items-center gap-1.5 rounded-2xl border border-stone-700 bg-stone-900/95 p-1.5 shadow-2xl shadow-stone-950/30 backdrop-blur-md">
          <button
            type="button"
            onClick={onMushafOpen}
            disabled={preparing}
            aria-pressed={mode === null}
            className={`flex flex-1 items-center justify-center gap-2 rounded-xl px-3 py-2.5 text-sm font-semibold transition-all disabled:opacity-50 ${
              mode === null
                ? "session-mode-active bg-stone-700 text-emerald-300 shadow-inner"
                : "text-stone-400 hover:bg-stone-800 hover:text-stone-200"
            }`}
          >
            <BookOpen size={19} />
            <span>{t(["navigation", "mushaf"])}</span>
          </button>

          <button
            type="button"
            onClick={() => setModePickerOpen(true)}
            disabled={preparing}
            aria-haspopup="dialog"
            className={`flex flex-1 items-center justify-center gap-2 rounded-xl px-3 py-2.5 text-sm font-semibold transition-all disabled:opacity-50 ${
              mode
                ? "bg-stone-800 text-stone-100"
                : "text-stone-400 hover:bg-stone-800 hover:text-stone-200"
            }`}
          >
            <Layers3 size={19} />
            <span>{t(["navigation", "modes"])}</span>
            {mode && <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" aria-hidden="true" />}
          </button>

          {mode && (
            <>
              <div className="mx-0.5 h-7 w-px bg-stone-700" aria-hidden="true" />
              <button
                type="button"
                onClick={onToggle}
                disabled={disabled || preparing}
                aria-label={recording ? t(["app", "stop"]) : t(["app", "startReciting"])}
                title={recording ? t(["app", "stop"]) : t(["app", "startReciting"])}
                className={`flex flex-[1.2] items-center justify-center gap-2 rounded-xl px-3 py-2.5 text-sm font-bold text-white shadow-lg transition-all disabled:cursor-not-allowed disabled:opacity-40 active:scale-95 ${
                  recording
                    ? "bg-red-500 shadow-red-900/50 hover:bg-red-600"
                    : "bg-emerald-600 shadow-emerald-900/50 hover:bg-emerald-700"
                }`}
                dir={isRTL ? "rtl" : "ltr"}
              >
                {preparing ? (
                  <Loader2 size={18} className="animate-spin" />
                ) : recording ? (
                  <Square size={16} fill="currentColor" />
                ) : (
                  <Play size={18} fill="currentColor" />
                )}
                <span className="hidden sm:inline">
                  {recording ? t(["app", "stop"]) : t(["app", "startReciting"])}
                </span>
              </button>
            </>
          )}
        </div>
      </div>

      {modePickerOpen && createPortal(
        <div className="fixed inset-0 z-[70] flex items-end justify-center p-3 sm:items-center sm:p-4" dir={isRTL ? "rtl" : "ltr"}>
          <button
            type="button"
            onClick={() => setModePickerOpen(false)}
            className="absolute inset-0 bg-black/55 backdrop-blur-[2px]"
            aria-label={t(["navigation", "closeModes"])}
          />
          <section className="relative max-h-[calc(100dvh-1.5rem)] w-full max-w-md overflow-y-auto rounded-3xl border border-stone-700 bg-stone-900 shadow-2xl animate-slide-down" role="dialog" aria-modal="true" aria-labelledby="mode-picker-title">
            <div className="flex items-start justify-between gap-3 border-b border-stone-700 px-5 py-4">
              <div>
                <h2 id="mode-picker-title" className="text-lg font-semibold text-stone-100">{t(["navigation", "chooseMode"])}</h2>
                <p className="mt-1 text-sm text-stone-400">{t(["navigation", "chooseModeHint"])}</p>
              </div>
              <button
                type="button"
                onClick={() => setModePickerOpen(false)}
                className="rounded-full p-2 text-stone-500 transition-colors hover:bg-stone-800 hover:text-stone-200"
                aria-label={t(["navigation", "closeModes"])}
              >
                <X size={17} />
              </button>
            </div>

            <div className="space-y-2 p-3">
              {MODES.map(({ id, icon: Icon, key }) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => {
                    setModePickerOpen(false);
                    onModeSelect(id);
                  }}
                  className={`flex w-full items-center gap-3 rounded-2xl border px-4 py-3 text-start transition-colors ${
                    mode === id
                      ? "border-emerald-700/70 bg-emerald-900/25"
                      : "border-transparent bg-stone-800/60 hover:border-stone-700 hover:bg-stone-800"
                  }`}
                >
                  <span className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${mode === id ? "bg-emerald-600 text-white" : "bg-stone-800 text-stone-300"}`}>
                    <Icon size={19} />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-base font-semibold text-stone-100">{t(["modes", key, "label"])}</span>
                    <span className="mt-0.5 block text-sm leading-5 text-stone-400">{t(["modes", key, "description"])}</span>
                  </span>
                  {mode === id && <Check size={18} className="shrink-0 text-emerald-400" />}
                </button>
              ))}
            </div>

            <button
              type="button"
              onClick={() => {
                setModePickerOpen(false);
                onGuideOpen();
              }}
              className="flex w-full items-center justify-center gap-2 border-t border-stone-700 px-4 py-3.5 text-sm font-semibold text-stone-400 transition-colors hover:bg-stone-800 hover:text-stone-200"
            >
              <HelpCircle size={16} />
              {t(["navigation", "modeGuide"])}
            </button>
          </section>
        </div>,
        document.body,
      )}
    </>
  );
}
