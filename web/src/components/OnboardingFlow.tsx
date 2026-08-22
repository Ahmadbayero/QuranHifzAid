import { ArrowRight, AudioLines, BookOpenCheck, Check, Mic, Sparkles } from "lucide-react";
import { AppLogo } from "./AppLogo";
import { ThemeToggle } from "./ThemeToggle";
import { isRTL, t } from "../lib/i18n";

interface OnboardingFlowProps {
  onSignUp: () => void;
  onSignIn: () => void;
}

export function OnboardingFlow({ onSignUp, onSignIn }: OnboardingFlowProps) {
  const dir = isRTL ? "rtl" : "ltr";
  const benefits = [
    { icon: Mic, key: "listen" },
    { icon: AudioLines, key: "correct" },
    { icon: BookOpenCheck, key: "practice" },
  ] as const;

  return (
    <div className="relative min-h-screen overflow-hidden bg-cream" dir={dir}>
      <div className="pointer-events-none absolute -top-24 left-1/2 h-80 w-80 -translate-x-1/2 rounded-full bg-emerald-500/15 blur-3xl sm:h-[30rem] sm:w-[30rem]" />
      <div className="pointer-events-none absolute -bottom-40 -right-32 h-96 w-96 rounded-full bg-emerald-600/10 blur-3xl" />

      <header className="relative z-10 mx-auto flex w-full max-w-6xl items-center justify-between px-5 py-5 sm:px-8">
        <div className="flex items-center gap-3">
          <AppLogo size={42} />
          <span className="text-base font-bold tracking-tight text-stone-100">getMurajaah</span>
        </div>
        <div className="flex items-center gap-2 sm:gap-3">
          <button
            onClick={onSignIn}
            className="rounded-xl px-3 py-2 text-sm font-semibold text-stone-300 transition-colors hover:bg-stone-900 hover:text-stone-100 sm:px-4"
          >
            {t(["onboarding", "signIn"])}
          </button>
          <ThemeToggle />
        </div>
      </header>

      <main className="relative z-10 mx-auto grid w-full max-w-6xl items-center gap-10 px-5 pb-12 pt-6 sm:px-8 sm:pt-12 lg:grid-cols-[1.08fr_0.92fr] lg:gap-16 lg:pb-20 lg:pt-20">
        <section className="animate-fade-up text-center lg:text-start">
          <div className="mb-5 inline-flex items-center gap-2 rounded-full border border-emerald-600/30 bg-emerald-600/10 px-3 py-1.5 text-xs font-semibold text-emerald-600">
            <Sparkles size={14} />
            {t(["onboarding", "eyebrow"])}
          </div>
          <h1 className="mx-auto max-w-2xl text-4xl font-bold leading-[1.1] tracking-tight text-stone-100 sm:text-5xl lg:mx-0 lg:text-6xl">
            {t(["onboarding", "title"])}
          </h1>
          <p className="mx-auto mt-5 max-w-xl text-base leading-7 text-stone-400 sm:text-lg sm:leading-8 lg:mx-0">
            {t(["onboarding", "subtitle"])}
          </p>

          <div className="mt-7 flex flex-col items-center gap-3 lg:items-start">
            <button
              onClick={onSignUp}
              className="group flex w-full max-w-sm items-center justify-center gap-2 rounded-2xl bg-emerald-600 px-6 py-4 text-lg font-semibold text-white shadow-lg shadow-emerald-900/25 transition-all hover:bg-emerald-700 active:scale-[0.98] sm:w-auto sm:min-w-64"
            >
              {t(["onboarding", "cta"])}
              <ArrowRight size={20} className={`transition-transform group-hover:translate-x-0.5 ${isRTL ? "rotate-180" : ""}`} />
            </button>
            <p className="flex items-center gap-1.5 text-xs text-stone-500">
              <Check size={14} className="text-emerald-600" />
              {t(["onboarding", "ctaNote"])}
            </p>
          </div>

          <div className="mt-9 grid gap-3 text-start sm:grid-cols-3 lg:max-w-2xl">
            {benefits.map(({ icon: Icon, key }) => (
              <div key={key} className="rounded-2xl border border-stone-700 bg-stone-900/80 p-4 shadow-sm backdrop-blur-sm">
                <div className="mb-3 flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-600/12 text-emerald-600">
                  <Icon size={18} />
                </div>
                <p className="text-sm font-semibold text-stone-100">{t(["onboarding", "benefits", key, "title"])}</p>
                <p className="mt-1 text-xs leading-5 text-stone-500">{t(["onboarding", "benefits", key, "description"])}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="animate-fade-up [animation-delay:120ms]" aria-label={t(["onboarding", "preview", "label"])}>
          <div className="relative mx-auto max-w-md rounded-[2rem] border border-stone-700 bg-stone-900 p-3 shadow-2xl shadow-stone-950/20">
            <div className="rounded-[1.45rem] border border-stone-700 bg-cream-light p-5 sm:p-7">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                  <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-600 text-white">
                    <Mic size={17} />
                  </div>
                  <div>
                    <p className="text-sm font-semibold text-stone-100">{t(["onboarding", "preview", "listening"])}</p>
                    <p className="text-xs text-stone-500">{t(["onboarding", "preview", "tracking"])}</p>
                  </div>
                </div>
                <span className="flex items-center gap-1.5 rounded-full bg-emerald-600/10 px-2.5 py-1 text-xs font-medium text-emerald-600">
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-500" />
                  {t(["onboarding", "preview", "live"])}
                </span>
              </div>

              <div className="my-6 h-px bg-stone-700" />
              <p className="text-center text-xs font-medium text-stone-500">{t(["onboarding", "preview", "surah"])}</p>
              <p className="mt-4 text-center font-serif text-[1.7rem] leading-[2.1] text-stone-100 sm:text-3xl" dir="rtl" lang="ar">
                الرَّحْمَٰنُ عَلَّمَ الْقُرْآنَ خَلَقَ الْإِنسَانَ
              </p>
              <div className="mt-6 flex items-center gap-3 rounded-2xl border border-emerald-600/25 bg-emerald-600/10 p-4">
                <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-emerald-600 text-white">
                  <Check size={18} />
                </div>
                <div>
                  <p className="text-sm font-semibold text-stone-100">{t(["onboarding", "preview", "onTrack"])}</p>
                  <p className="mt-0.5 text-xs text-stone-500">{t(["onboarding", "preview", "onTrackDescription"])}</p>
                </div>
              </div>
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}
