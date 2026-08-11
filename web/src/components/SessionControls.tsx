import { BookOpenText, Users, HelpCircle, Play, Square, Loader2 } from "lucide-react";
import type { SessionMode } from "../types";
import { t, isRTL } from "../lib/i18n";

interface Props {
  mode: SessionMode;
  recording: boolean;
  preparing?: boolean;
  disabled?: boolean;
  onModeSelect: (mode: SessionMode) => void;
  onToggle: () => void;
}

const MODES: { id: SessionMode; icon: typeof BookOpenText; key: string }[] = [
  { id: "normal", icon: BookOpenText, key: "normal" },
  { id: "interactive", icon: Users, key: "interactive" },
  { id: "quiz", icon: HelpCircle, key: "quiz" },
];

export function SessionControls({ mode, recording, preparing, disabled, onModeSelect, onToggle }: Props) {
  return (
    <div
      className="mt-8 flex items-center gap-1 rounded-full border border-stone-700 bg-stone-900/90 p-1.5 shadow-xl shadow-stone-950/20"
      role="group"
      aria-label={t(["modes", "label"])}
    >
      {MODES.map(({ id, icon: Icon, key }) => (
        <button
          key={id}
          onClick={() => onModeSelect(id)}
          disabled={preparing}
          aria-pressed={mode === id}
          title={t(["modes", key, "label"])}
          className={`flex items-center gap-1.5 rounded-full px-3 sm:px-4 py-2.5 text-sm font-semibold transition-all disabled:opacity-50 ${
            mode === id
              ? "bg-stone-700 text-emerald-300 shadow-inner"
              : "text-stone-400 hover:text-stone-200 hover:bg-stone-800"
          }`}
        >
          <Icon size={17} />
          <span className="hidden sm:inline">{t(["modes", key, "label"])}</span>
        </button>
      ))}

      <div className="mx-1 h-7 w-px bg-stone-700" aria-hidden="true" />

      <button
        onClick={onToggle}
        disabled={disabled || preparing}
        aria-label={recording ? t(["app", "stop"]) : t(["app", "startReciting"])}
        title={recording ? t(["app", "stop"]) : t(["app", "startReciting"])}
        className={`flex items-center gap-2 rounded-full px-4 sm:px-5 py-2.5 text-sm font-bold text-white shadow-lg transition-all disabled:opacity-40 disabled:cursor-not-allowed active:scale-95 ${
          recording
            ? "bg-red-500 hover:bg-red-600 shadow-red-900/50"
            : "bg-emerald-600 hover:bg-emerald-700 shadow-emerald-900/50"
        }`}
        dir={isRTL ? "rtl" : "ltr"}
      >
        {preparing ? (
          <Loader2 size={17} className="animate-spin" />
        ) : recording ? (
          <Square size={16} fill="currentColor" />
        ) : (
          <Play size={17} fill="currentColor" />
        )}
        <span className="hidden sm:inline">
          {recording ? t(["app", "stop"]) : t(["app", "startReciting"])}
        </span>
      </button>
    </div>
  );
}
