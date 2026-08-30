import { createPortal } from "react-dom";
import { BookOpenText, Users, HelpCircle, GraduationCap, Lock, RefreshCw, X, Sparkles } from "lucide-react";
import { AppLogo } from "./AppLogo";
import { t, isRTL } from "../lib/i18n";

interface Props {
  onClose: () => void;
}

export function WelcomeGuideModal({ onClose }: Props) {
  const dir = isRTL ? "rtl" : "ltr";
  const trackingLabel = t(["state", "locked"]);

  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-start sm:items-center justify-center p-4 overflow-y-auto">
      <button
        onClick={onClose}
        className="absolute inset-0 bg-black/50 backdrop-blur-[2px]"
        aria-label="Close guide"
      />

      <div
        className="relative w-full max-w-md my-auto rounded-3xl border border-stone-700 bg-stone-900 p-5 shadow-2xl animate-slide-down"
        dir={dir}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-3 pb-4 border-b border-stone-700">
          <div className="flex items-center gap-3">
            <AppLogo size={40} />
            <div>
              <h2 className="text-lg font-semibold text-stone-100">{t(["guide", "title"])}</h2>
              <p className="text-sm text-stone-400 mt-0.5">{t(["guide", "intro"])}</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="rounded-full p-2 text-stone-500 hover:bg-stone-800 hover:text-stone-200 transition-colors shrink-0"
            aria-label="Close"
          >
            <X size={16} />
          </button>
        </div>

        {/* Recap */}
        <div className="pt-4">
          <p className="text-sm font-semibold text-stone-500 uppercase tracking-wide mb-3">
            {t(["guide", "recapTitle"])}
          </p>
          <div className="space-y-2.5">
            <div className="flex items-start gap-3 rounded-2xl bg-stone-800/60 px-4 py-3">
              <div className="w-9 h-9 rounded-xl bg-emerald-600/15 border border-emerald-600/30 flex items-center justify-center text-emerald-500 shrink-0">
                <BookOpenText size={17} />
              </div>
              <div>
                <p className="text-base font-semibold text-stone-100">{t(["guide", "recap1Title"])}</p>
                <p className="text-sm text-stone-400 mt-1 leading-5">{t(["guide", "recap1Desc"])}</p>
              </div>
            </div>
            <div className="flex items-start gap-3 rounded-2xl bg-stone-800/60 px-4 py-3">
              <div className="w-9 h-9 rounded-xl bg-emerald-600/15 border border-emerald-600/30 flex items-center justify-center text-emerald-500 shrink-0">
                <Users size={17} />
              </div>
              <div>
                <p className="text-base font-semibold text-stone-100">{t(["guide", "recap2Title"])}</p>
                <p className="text-sm text-stone-400 mt-1 leading-5">{t(["guide", "recap2Desc"])}</p>
              </div>
            </div>
            <div className="flex items-start gap-3 rounded-2xl bg-stone-800/60 px-4 py-3">
              <div className="w-9 h-9 rounded-xl bg-emerald-600/15 border border-emerald-600/30 flex items-center justify-center text-emerald-500 shrink-0">
                <HelpCircle size={17} />
              </div>
              <div>
                <p className="text-base font-semibold text-stone-100">{t(["guide", "recap3Title"])}</p>
                <p className="text-sm text-stone-400 mt-1 leading-5">{t(["guide", "recap3Desc"])}</p>
              </div>
            </div>
            <div className="flex items-start gap-3 rounded-2xl bg-stone-800/60 px-4 py-3">
              <div className="w-9 h-9 rounded-xl bg-emerald-600/15 border border-emerald-600/30 flex items-center justify-center text-emerald-500 shrink-0">
                <GraduationCap size={17} />
              </div>
              <div>
                <p className="text-base font-semibold text-stone-100">{t(["guide", "recap4Title"])}</p>
                <p className="text-sm text-stone-400 mt-1 leading-5">{t(["guide", "recap4Desc"])}</p>
              </div>
            </div>
          </div>
        </div>

        {/* Tips */}
        <div className="pt-4 mt-4 border-t border-stone-700">
          <p className="text-sm font-semibold text-amber-400/80 uppercase tracking-wide mb-3 flex items-center gap-1.5">
            <Sparkles size={13} />
            {t(["guide", "tipsTitle"])}
          </p>
          <div className="space-y-2.5">
            <div className="flex items-start gap-3 rounded-2xl border border-amber-700/40 bg-amber-950/30 px-4 py-3">
              <div className="w-9 h-9 rounded-xl bg-amber-500/15 border border-amber-500/30 flex items-center justify-center text-amber-400 shrink-0">
                <Lock size={17} />
              </div>
              <div>
                <p className="text-base font-semibold text-stone-100">{t(["guide", "tip1Title"])}</p>
                <p className="text-sm text-stone-400 mt-1 leading-5">
                  {t(["guide", "tip1Desc"], { tracking: trackingLabel })}
                </p>
              </div>
            </div>
            <div className="flex items-start gap-3 rounded-2xl border border-amber-700/40 bg-amber-950/30 px-4 py-3">
              <div className="w-9 h-9 rounded-xl bg-amber-500/15 border border-amber-500/30 flex items-center justify-center text-amber-400 shrink-0">
                <RefreshCw size={17} />
              </div>
              <div>
                <p className="text-base font-semibold text-stone-100">{t(["guide", "tip2Title"])}</p>
                <p className="text-sm text-stone-400 mt-1 leading-5">{t(["guide", "tip2Desc"])}</p>
              </div>
            </div>
          </div>
        </div>

        {/* CTA */}
        <button
          onClick={onClose}
          className="w-full mt-5 flex items-center justify-center gap-2 px-4 py-3 rounded-xl bg-emerald-600 text-white font-semibold hover:bg-emerald-700 transition-colors active:scale-[0.98]"
        >
          {t(["guide", "cta"])}
        </button>
      </div>
    </div>,
    document.body,
  );
}
