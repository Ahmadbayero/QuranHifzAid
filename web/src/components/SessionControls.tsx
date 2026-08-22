import { BookOpenText, Users, HelpCircle, GraduationCap, Play, Square, Loader2 } from "lucide-react";
import type { SessionMode } from "../types";
import { t, isRTL } from "../lib/i18n";

interface Props {
  mode: SessionMode;
  recording: boolean;
  preparing?: boolean;
  disabled?: boolean;
  mobileVisible?: boolean;
  onModeSelect: (mode: SessionMode) => void;
  onToggle: () => void;
}

const MODES: { id: SessionMode; icon: typeof BookOpenText; key: string }[] = [
  { id: "normal", icon: BookOpenText, key: "normal" },
  { id: "interactive", icon: Users, key: "interactive" },
  { id: "quiz", icon: HelpCircle, key: "quiz" },
  { id: "teacher", icon: GraduationCap, key: "teacher" },
];

export function SessionControls({ mode, recording, preparing, disabled, mobileVisible = true, onModeSelect, onToggle }: Props) {
  return (
    <div
      className={`mobile-reading-controls fixed inset-x-0 bottom-0 z-40 flex justify-center px-3 pb-3 sm:pb-4 pointer-events-none${mobileVisible ? "" : " mobile-chrome-hidden"}`}
      role="group"
      aria-label={t(["modes", "label"])}
    >
      <div className="session-controls-panel pointer-events-auto flex w-full max-w-2xl items-center gap-1 rounded-2xl border border-stone-700 bg-stone-900/95 backdrop-blur-md p-1.5 shadow-2xl shadow-stone-950/30">
        {MODES.map(({ id, icon: Icon, key }) => (
          <button
            key={id}
            onClick={() => onModeSelect(id)}
            disabled={preparing}
            aria-pressed={mode === id}
            title={t(["modes", key, "label"])}
            className={`session-mode-button flex flex-1 items-center justify-center gap-1.5 rounded-xl px-2 sm:px-3 py-2.5 text-sm font-semibold transition-all disabled:opacity-50 ${
              mode === id
                ? "session-mode-active bg-stone-700 text-emerald-300 shadow-inner"
                : "text-stone-400 hover:text-stone-200 hover:bg-stone-800"
            }`}
          >
            <Icon size={18} />
            <span className="hidden sm:inline">{t(["modes", key, "label"])}</span>
          </button>
        ))}

        <div className="mx-0.5 h-7 w-px bg-stone-700" aria-hidden="true" />

        <button
          onClick={onToggle}
          disabled={disabled || preparing}
          aria-label={recording ? t(["app", "stop"]) : t(["app", "startReciting"])}
          title={recording ? t(["app", "stop"]) : t(["app", "startReciting"])}
          className={`flex flex-[1.4] items-center justify-center gap-2 rounded-xl px-3 sm:px-5 py-2.5 text-sm font-bold text-white shadow-lg transition-all disabled:opacity-40 disabled:cursor-not-allowed active:scale-95 ${
            recording
              ? "bg-red-500 hover:bg-red-600 shadow-red-900/50"
              : "bg-emerald-600 hover:bg-emerald-700 shadow-emerald-900/50"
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
      </div>
    </div>
  );
}
