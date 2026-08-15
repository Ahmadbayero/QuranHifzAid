import { useMemo, useState, type ReactNode } from "react";
import {
  BookOpen,
  BookOpenText,
  Users,
  HelpCircle,
  GraduationCap,
  MoonStar,
  Repeat2,
  ChevronRight,
  Check,
  Copy,
  Chrome,
  Sparkles,
  ShieldAlert,
  Quote,
  Mic,
  AudioLines,
  ArrowLeft,
  Smartphone,
} from "lucide-react";
import { ThemeToggle } from "./ThemeToggle";
import { AppLogo } from "./AppLogo";
import { t, tParts, isRTL, type InterpolatedPart } from "../lib/i18n";

export interface SurveyAnswers {
  hifz: string | null;
  murajiah: string | null;
  qiyam: string | null;
}

export const SURVEY_STORAGE_KEY = "qha_survey_answers";

type SurveyKey = keyof SurveyAnswers;

interface SurveyStep {
  type: "survey";
  key: SurveyKey;
  icon: "hifz" | "murajiah" | "qiyam";
  arabicHint: string; // Quran snippet — always Arabic
  i18nKey: "hifz" | "murajaah" | "qiyam";
  options: { value: string; emoji: string }[];
}

interface ContentStep {
  type: "welcome" | "hadith" | "pitch" | "chrome";
}

type Step = SurveyStep | ContentStep;

const SURVEYS: SurveyStep[] = [
  {
    type: "survey",
    key: "hifz",
    icon: "hifz",
    i18nKey: "hifz",
    arabicHint: "وَقُلْ جَاءَ الْحَقُّ",
    options: [
      { value: "all", emoji: "🌟" },
      { value: "part", emoji: "📖" },
      { value: "none", emoji: "🌱" },
    ],
  },
  {
    type: "survey",
    key: "murajiah",
    icon: "murajiah",
    i18nKey: "murajaah",
    arabicHint: "تَعَاهَدُوا هَذَا الْقُرْآنَ",
    options: [
      { value: "struggle", emoji: "😔" },
      { value: "sometimes", emoji: "🔄" },
      { value: "steady", emoji: "💪" },
    ],
  },
  {
    type: "survey",
    key: "qiyam",
    icon: "qiyam",
    i18nKey: "qiyam",
    arabicHint: "وَمِنَ اللَّيْلِ فَتَهَجَّدْ",
    options: [
      { value: "regular", emoji: "🌙" },
      { value: "sometimes", emoji: "🕯️" },
      { value: "not_yet", emoji: "✨" },
    ],
  },
];

const STEPS: Step[] = [
  { type: "welcome" },
  ...SURVEYS,
  { type: "hadith" },
  { type: "pitch" },
  { type: "chrome" },
];

function isInAppBrowser() {
  const ua = navigator.userAgent;
  return /Instagram|FBAN|FBAV|FB_IAB|TikTok|Snapchat/.test(ua);
}

function StepIcon({ icon }: { icon: SurveyStep["icon"] }) {
  const map = {
    hifz: BookOpen,
    murajiah: Repeat2,
    qiyam: MoonStar,
  } as const;
  const Icon = map[icon];
  return (
    <div className="mx-auto mb-5 w-14 h-14 rounded-2xl bg-emerald-600/15 border border-emerald-600/30 flex items-center justify-center text-emerald-500">
      <Icon size={26} />
    </div>
  );
}

// Renders a template string that may contain {strong}...{/strong} emphasis spans.
function RichText({
  parts,
  emphasisClass = "text-stone-100 font-medium",
}: {
  parts: InterpolatedPart[];
  emphasisClass?: string;
}) {
  return (
    <>
      {parts.map((p, i) =>
        p.emphasis ? (
          <span key={i} className={emphasisClass}>
            {p.text}
          </span>
        ) : (
          <span key={i}>{p.text}</span>
        ),
      )}
    </>
  );
}

export function OnboardingFlow({ onFinish }: { onFinish: () => void }) {
  const [stepIndex, setStepIndex] = useState(0);
  const [answers, setAnswers] = useState<SurveyAnswers>({ hifz: null, murajiah: null, qiyam: null });
  const [copied, setCopied] = useState(false);
  const inApp = useMemo(isInAppBrowser, []);
  const steps = useMemo(
    () => (inApp ? STEPS : STEPS.filter((s) => s.type !== "chrome")),
    [inApp],
  );

  const step = steps[stepIndex];
  const isLast = stepIndex === steps.length - 1;
  const progress = ((stepIndex + 1) / steps.length) * 100;
  const dir = isRTL ? "rtl" : "ltr";

  const next = () => {
    if (isLast) {
      onFinish();
    } else {
      setStepIndex((i) => i + 1);
      window.scrollTo({ top: 0 });
    }
  };

  const back = () => {
    if (stepIndex > 0) {
      setStepIndex((i) => i - 1);
      window.scrollTo({ top: 0 });
    }
  };

  const pick = (key: SurveyKey, value: string) => {
    const updated = { ...answers, [key]: value };
    setAnswers(updated);
    localStorage.setItem(SURVEY_STORAGE_KEY, JSON.stringify(updated));
  };

  const copyLink = async () => {
    const url = window.location.origin;
    try {
      await navigator.clipboard.writeText(url);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = url;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 2500);
  };

  const welcomeSubtitle = tParts(
    ["onboarding", "welcome", "subtitle"],
    {
      hifz: t(["onboarding", "welcome", "hifz"]),
      murajaah: t(["onboarding", "welcome", "murajaah"]),
    },
  );

  const renderWelcome = (): ReactNode => (
    <div className="text-center">
      <p className="text-emerald-500 text-sm font-semibold tracking-widest uppercase mb-4 animate-fade-in">
        بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ
      </p>
      <AppLogo size={96} className="mx-auto mb-6 shadow-emerald-900/40" />
      <p className="text-stone-400 mt-3 leading-7 max-w-sm mx-auto" dir={dir}>
        <RichText
          parts={welcomeSubtitle}
          emphasisClass="text-stone-200 font-medium"
        />
      </p>
      <div className="mt-8 flex items-center justify-center gap-6 text-stone-500 text-xs" dir={dir}>
        <span className="flex items-center gap-1.5">
          <Mic size={14} className="text-emerald-500" /> {t(["onboarding", "welcome", "liveListening"])}
        </span>
        <span className="flex items-center gap-1.5">
          <AudioLines size={14} className="text-emerald-500" /> {t(["onboarding", "welcome", "mistakeDetection"])}
        </span>
        <span className="flex items-center gap-1.5">
          <Sparkles size={14} className="text-emerald-500" /> {t(["onboarding", "welcome", "aiReciter"])}
        </span>
      </div>
    </div>
  );

  const renderSurvey = (s: SurveyStep): ReactNode => (
    <div>
      <StepIcon icon={s.icon} />
      <p className="text-center text-emerald-600/80 text-lg mb-2" dir="rtl">
        {s.arabicHint}
      </p>
      <h2 className="text-2xl font-bold text-stone-100 text-center leading-snug" dir={dir}>
        {t(["onboarding", "survey", s.i18nKey, "question"])}
      </h2>
      <div className="mt-7 space-y-3">
        {s.options.map((opt) => {
          const selected = answers[s.key] === opt.value;
          const label = t(["onboarding", "survey", s.i18nKey, "options", opt.value, "label"]);
          const sub = t(["onboarding", "survey", s.i18nKey, "options", opt.value, "sub"]);
          return (
            <button
              key={opt.value}
              onClick={() => pick(s.key, opt.value)}
              className={`w-full ${isRTL ? "text-right" : "text-left"} flex items-start gap-3 px-4 py-4 rounded-2xl border transition-all active:scale-[0.98] ${
                selected
                  ? "bg-emerald-600/15 border-emerald-500 shadow-lg shadow-emerald-900/20"
                  : "bg-stone-900 border-stone-700 hover:border-stone-600"
              }`}
              dir={dir}
            >
              <span className="text-xl leading-6">{opt.emoji}</span>
              <span className="flex-1">
                <span className={`block font-semibold ${selected ? "text-emerald-400" : "text-stone-100"}`}>
                  {label}
                </span>
                <span className="block text-xs text-stone-500 mt-0.5 leading-5">{sub}</span>
              </span>
              {selected && <Check size={20} className="text-emerald-500 shrink-0 mt-0.5" />}
            </button>
          );
        })}
      </div>
      <p className="mt-6 text-xs text-stone-500 leading-6 text-center italic max-w-md mx-auto" dir={dir}>
        {t(["onboarding", "survey", s.i18nKey, "note"])}
      </p>
    </div>
  );

  const renderHadith = (): ReactNode => (
    <div>
      <div className="mx-auto mb-5 w-14 h-14 rounded-2xl bg-amber-500/15 border border-amber-500/30 flex items-center justify-center text-amber-500">
        <ShieldAlert size={26} />
      </div>
      <h2 className="text-xl font-bold text-stone-100 text-center leading-snug" dir={dir}>
        {t(["onboarding", "hadith", "title"])}
      </h2>
      <div className="mt-4 space-y-4">
        <div className="bg-stone-900 border border-stone-700 rounded-2xl p-5" dir={dir}>
          <Quote size={18} className="text-emerald-500 mb-3" />
          <p className="text-stone-200 leading-7 text-[15px]">
            <RichText parts={tParts(["onboarding", "hadith", "camel", "text"])} />
          </p>
          <p className="text-xs text-stone-500 mt-3 font-medium">
            {t(["onboarding", "hadith", "camel", "source"])}
          </p>
        </div>
        <div className="bg-stone-900 border border-stone-700 rounded-2xl p-5" dir={dir}>
          <Quote size={18} className="text-amber-500 mb-3" />
          <p className="text-stone-200 leading-7 text-[15px]">
            <RichText
              parts={tParts(["onboarding", "hadith", "forgetting", "text"])}
              emphasisClass="text-amber-400 font-medium"
            />
          </p>
          <p className="text-xs text-stone-500 mt-3 font-medium">
            {t(["onboarding", "hadith", "forgetting", "source"])}
          </p>
        </div>
        <div className="bg-emerald-600/10 border border-emerald-600/30 rounded-2xl pb-2 text-center" dir={dir}>
          <p className="text-stone-200 text-sm leading-6">
            <RichText
              parts={tParts(["onboarding", "hadith", "conclusion"])}
              emphasisClass="text-emerald-400 font-semibold"
            />
          </p>
        </div>
      </div>
    </div>
  );

  const renderPitch = (): ReactNode => {
    const features: { icon: typeof Mic; key: "murajaah" | "interactive" | "quiz" | "teacher" | "night" }[] = [
      { icon: BookOpenText, key: "murajaah" },
      { icon: Users, key: "interactive" },
      { icon: HelpCircle, key: "quiz" },
      { icon: GraduationCap, key: "teacher" },
      { icon: MoonStar, key: "night" },
    ];
    return (
      <div>
        <div className="mx-auto mb-5 w-14 h-14 rounded-2xl bg-emerald-600/15 border border-emerald-600/30 flex items-center justify-center text-emerald-500">
          <Sparkles size={26} />
        </div>
        <h2 className="text-2xl font-bold text-stone-100 text-center leading-snug" dir={dir}>
          {t(["onboarding", "pitch", "title"])}
        </h2>
        <p className="text-stone-400 text-sm text-center mt-3 leading-6 max-w-sm mx-auto" dir={dir}>
          {t(["onboarding", "pitch", "subtitle"])}
        </p>
        <div className="mt-7 space-y-3">
          {features.map((f) => (
            <div
              key={f.key}
              className="flex items-start gap-4 bg-stone-900 border border-stone-700 rounded-2xl px-4 py-4"
              dir={dir}
            >
              <div className="w-10 h-10 rounded-xl bg-emerald-600/15 border border-emerald-600/30 flex items-center justify-center text-emerald-500 shrink-0">
                <f.icon size={18} />
              </div>
              <div>
                <p className="font-semibold text-stone-100 text-sm">
                  {t(["onboarding", "pitch", "features", f.key, "title"])}
                </p>
                <p className="text-xs text-stone-500 mt-1 leading-5">
                  {t(["onboarding", "pitch", "features", f.key, "desc"])}
                </p>
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  };

  const renderChrome = (): ReactNode => (
    <div>
      <div className="mx-auto mb-5 w-14 h-14 rounded-2xl bg-emerald-600/15 border border-emerald-600/30 flex items-center justify-center text-emerald-500">
        <Chrome size={26} />
      </div>
      <h2 className="text-2xl font-bold text-stone-100 text-center leading-snug" dir={dir}>
        {t(["onboarding", "chrome", "title"])}
      </h2>
      {inApp ? (
        <div className="mt-4 bg-amber-500/10 border border-amber-500/40 rounded-2xl px-4 py-3 text-center" dir={dir}>
          <p className="text-amber-400 text-sm font-medium leading-6">
            {t(["onboarding", "chrome", "inAppWarning"])}
          </p>
        </div>
      ) : (
        <p className="text-stone-400 text-sm text-center mt-3 leading-6 max-w-sm mx-auto" dir={dir}>
          <RichText
            parts={tParts(
              ["onboarding", "chrome", "normalHint"],
              { chrome: "Chrome" },
            )}
            emphasisClass="text-stone-200 font-medium"
          />
        </p>
      )}
      <div className="mt-6 bg-stone-900 border border-stone-700 rounded-2xl p-5 space-y-4" dir={dir}>
        <ol className="space-y-3 text-sm text-stone-300">
          <li className="flex gap-3">
            <span className="w-6 h-6 rounded-full bg-emerald-600/20 text-emerald-400 text-xs font-bold flex items-center justify-center shrink-0">1</span>
            <span>{t(["onboarding", "chrome", "step1"])}</span>
          </li>
          <li className="flex gap-3">
            <span className="w-6 h-6 rounded-full bg-emerald-600/20 text-emerald-400 text-xs font-bold flex items-center justify-center shrink-0">2</span>
            <span>
              <RichText
                parts={tParts(["onboarding", "chrome", "step2"], { menu: "⋮" })}
                emphasisClass="text-stone-100 font-medium"
              />
            </span>
          </li>
          <li className="flex gap-3">
            <span className="w-6 h-6 rounded-full bg-emerald-600/20 text-emerald-400 text-xs font-bold flex items-center justify-center shrink-0">3</span>
            <span>{t(["onboarding", "chrome", "step3"])}</span>
          </li>
          <li className="flex gap-3">
            <span className="w-6 h-6 rounded-full bg-emerald-600/20 text-emerald-400 text-xs font-bold flex items-center justify-center shrink-0">4</span>
            <span>
              <RichText
                parts={tParts(
                  ["onboarding", "chrome", "step4"],
                  { share: isRTL ? "مشاركة" : "Share", menu: "⋮" },
                )}
                emphasisClass="text-stone-100 font-medium"
              />
            </span>
          </li>
        </ol>
        <button
          onClick={copyLink}
          className={`w-full flex items-center justify-center gap-2 px-4 py-3 rounded-xl font-medium transition-all active:scale-[0.98] ${
            copied
              ? "bg-emerald-600 text-white"
              : "bg-stone-800 border border-stone-700 text-stone-100 hover:bg-stone-700"
          }`}
        >
          {copied ? <Check size={18} /> : <Copy size={18} />}
          {copied ? t(["onboarding", "chrome", "copied"]) : t(["onboarding", "chrome", "copyLink"])}
        </button>
      </div>
    </div>
  );

  return (
    <div className="relative min-h-screen bg-cream flex flex-col overflow-hidden">
      {/* Ambient decorative glows */}
      <div className="pointer-events-none absolute -top-32 -right-32 w-96 h-96 rounded-full bg-emerald-500/10 blur-3xl" />
      <div className="pointer-events-none absolute -bottom-40 -left-32 w-[28rem] h-[28rem] rounded-full bg-emerald-600/10 blur-3xl" />

      {/* Top bar */}
      <div className="relative z-10 px-5 pt-5 pb-3 max-w-lg w-full mx-auto">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2">
            {stepIndex > 0 ? (
              <button
                onClick={back}
                className="w-8 h-8 rounded-full bg-stone-800 border border-stone-700 flex items-center justify-center text-stone-400 hover:text-stone-100 transition-colors"
                aria-label="Back"
              >
                {isRTL ? <ChevronRight size={16} /> : <ArrowLeft size={16} />}
              </button>
            ) : (
              <div className="w-8" />
            )}
            <span className="text-xs font-medium text-stone-500 tracking-wide">
              {stepIndex + 1} / {steps.length}
            </span>
          </div>
          <ThemeToggle />
        </div>
        <div className="h-1.5 rounded-full bg-stone-800 overflow-hidden">
          <div
            className="h-full rounded-full bg-gradient-to-r from-emerald-600 to-emerald-400 transition-all duration-500"
            style={{ width: `${progress}%` }}
          />
        </div>
      </div>

      {/* Step content */}
      <main className="relative z-10 flex-1 w-full max-w-lg mx-auto px-5 pb-10 flex flex-col justify-center">
        <div key={stepIndex} className="animate-fade-up">
          {step.type === "welcome" && renderWelcome()}
          {step.type === "survey" && renderSurvey(step)}
          {step.type === "hadith" && renderHadith()}
          {step.type === "pitch" && renderPitch()}
          {step.type === "chrome" && renderChrome()}

          {/* CTA */}
          <div className="mt-8">
            {step.type === "survey" ? (
              <button
                onClick={next}
                disabled={!answers[step.key]}
                className="w-full flex items-center justify-center gap-2 px-6 py-4 rounded-2xl bg-emerald-600 text-white font-semibold text-lg hover:bg-emerald-700 transition-all disabled:opacity-40 disabled:cursor-not-allowed active:scale-[0.98] shadow-lg shadow-emerald-900/30"
                dir={dir}
              >
                {t(["onboarding", "continue"])}
                {isRTL ? <ArrowLeft size={20} /> : <ChevronRight size={20} />}
              </button>
            ) : (
              <button
                onClick={next}
                className="w-full flex items-center justify-center gap-2 px-6 py-4 rounded-2xl bg-emerald-600 text-white font-semibold text-lg hover:bg-emerald-700 transition-all active:scale-[0.98] shadow-lg shadow-emerald-900/30"
                dir={dir}
              >
                {step.type === "welcome" && t(["onboarding", "welcome", "beginJourney"])}
                {step.type === "hadith" && t(["onboarding", "hadith", "cta"])}
                {step.type === "pitch" && t(["onboarding", "pitch", "cta"])}
                {step.type === "chrome" &&
                  (inApp
                    ? t(["onboarding", "chrome", "ctaInApp"])
                    : t(["onboarding", "chrome", "ctaNormal"]))}
                {isRTL ? <ArrowLeft size={20} /> : <ChevronRight size={20} />}
              </button>
            )}
            {step.type === "welcome" && (
              <button
                onClick={onFinish}
                className="w-full mt-3 px-6 py-3 text-sm text-stone-500 hover:text-stone-300 transition-colors"
                dir={dir}
              >
                {t(["onboarding", "welcome", "haveAccount"])}
              </button>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
