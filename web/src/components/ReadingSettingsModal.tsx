import { useEffect } from "react";
import { createPortal } from "react-dom";
import { Check, Eye, EyeOff, Moon, Settings, Sun, X } from "lucide-react";
import { QURAN_RECITERS, type QuranReciterId } from "../lib/api";
import { isRTL, t } from "../lib/i18n";
import { useTheme } from "../hooks/useTheme";

interface Props {
  pageBlurred: boolean;
  blurDisabled?: boolean;
  reciterId: QuranReciterId;
  onBlurChange: (blurred: boolean) => void;
  onReciterChange: (reciterId: QuranReciterId) => void;
  onClose: () => void;
}

export function ReadingSettingsModal({ pageBlurred, blurDisabled, reciterId, onBlurChange, onReciterChange, onClose }: Props) {
  const { theme, toggleTheme } = useTheme();

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  return createPortal(
    <div className="fixed inset-0 z-[80] flex items-center justify-center p-4" dir={isRTL ? "rtl" : "ltr"}>
      <button
        type="button"
        className="absolute inset-0 bg-black/55 backdrop-blur-[2px]"
        onClick={onClose}
        aria-label={t(["readingSettings", "close"])}
      />
      <section className="relative w-full max-w-md overflow-hidden rounded-3xl border border-stone-700 bg-stone-900 shadow-2xl" role="dialog" aria-modal="true" aria-labelledby="reading-settings-title">
        <div className="flex items-center justify-between border-b border-stone-700 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <Settings size={18} className="text-emerald-500" />
            <h2 id="reading-settings-title" className="text-lg font-semibold text-stone-100">{t(["readingSettings", "title"])}</h2>
          </div>
          <button type="button" onClick={onClose} className="rounded-full p-2 text-stone-500 transition-colors hover:bg-stone-800 hover:text-stone-200" aria-label={t(["readingSettings", "close"])}>
            <X size={17} />
          </button>
        </div>

        <div className="space-y-5 p-5">
          <div>
            <p className="mb-2 text-sm font-semibold uppercase tracking-wide text-stone-500">{t(["readingSettings", "appearance"])}</p>
            <div className="overflow-hidden rounded-2xl border border-stone-700 bg-stone-800/60">
              <button type="button" onClick={toggleTheme} className="flex w-full items-center justify-between gap-3 px-4 py-3 text-base text-stone-200 transition-colors hover:bg-stone-800">
                <span className="flex items-center gap-2.5">
                  {theme === "dark" ? <Moon size={17} /> : <Sun size={17} />}
                  {t(["readingSettings", "theme"])}
                </span>
                <span className="text-sm font-medium text-stone-400">{t(["readingSettings", theme])}</span>
              </button>
              <div className="h-px bg-stone-700" />
              <button
                type="button"
                onClick={() => onBlurChange(!pageBlurred)}
                disabled={blurDisabled}
                className="flex w-full items-center justify-between gap-3 px-4 py-3 text-base text-stone-200 transition-colors hover:bg-stone-800 disabled:cursor-not-allowed disabled:opacity-40"
              >
                <span className="flex items-center gap-2.5">
                  {pageBlurred ? <EyeOff size={17} /> : <Eye size={17} />}
                  {t(["readingSettings", "blur"])}
                </span>
                <span className={`flex h-5 w-9 items-center rounded-full p-0.5 transition-colors ${pageBlurred ? "bg-emerald-600" : "bg-stone-700"}`}>
                  <span className={`h-4 w-4 rounded-full bg-white transition-transform ${pageBlurred ? isRTL ? "-translate-x-4" : "translate-x-4" : ""}`} />
                </span>
              </button>
            </div>
          </div>

          <div>
            <p className="mb-2 text-sm font-semibold uppercase tracking-wide text-stone-500">{t(["readingSettings", "reciter"])}</p>
            <div className="max-h-64 overflow-y-auto rounded-2xl border border-stone-700 bg-stone-800/60 p-1">
              {QURAN_RECITERS.map((reciter) => (
                <button
                  key={reciter.id}
                  type="button"
                  onClick={() => onReciterChange(reciter.id)}
                  className={`flex w-full items-center justify-between gap-3 rounded-xl px-3 py-2.5 text-start text-base transition-colors ${reciterId === reciter.id ? "bg-emerald-900/35 text-emerald-300" : "text-stone-200 hover:bg-stone-800"}`}
                >
                  <span className="min-w-0">
                    <span className="block truncate font-medium">{reciter.name}</span>
                    {"style" in reciter && <span className="block text-sm text-stone-500">{reciter.style}</span>}
                  </span>
                  {reciterId === reciter.id && <Check size={16} className="shrink-0" />}
                </button>
              ))}
            </div>
          </div>
        </div>
      </section>
    </div>,
    document.body,
  );
}
