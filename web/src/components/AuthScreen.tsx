import { useState } from "react";
import { Mail, Lock, Loader2, CircleCheckBig, Smartphone, Sparkles } from "lucide-react";
import { useAuth } from "../hooks/useAuth";
import { ThemeToggle } from "./ThemeToggle";
import { AppLogo } from "./AppLogo";
import { SURVEY_STORAGE_KEY } from "./OnboardingFlow";
import { t, tParts, isRTL } from "../lib/i18n";

function readSurveyAnswers(): Record<string, unknown> {
  try {
    const raw = localStorage.getItem(SURVEY_STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as Record<string, string | null>;
    return {
      survey_hifz: parsed.hifz,
      survey_murajiah: parsed.murajiah,
      survey_qiyam: parsed.qiyam,
    };
  } catch {
    return {};
  }
}

function GoogleLogo({ size = 20 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
      <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.06 5.06 0 0 1-2.2 3.32v2.77h3.57c2.08-1.92 3.27-4.74 3.27-8.1Z" />
      <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84A11 11 0 0 0 12 23Z" />
      <path fill="#FBBC05" d="M5.84 14.1a6.6 6.6 0 0 1 0-4.2V7.06H2.18a11 11 0 0 0 0 9.88l3.66-2.84Z" />
      <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84C6.71 7.31 9.14 5.38 12 5.38Z" />
    </svg>
  );
}

export function AuthScreen() {
  const { signIn, signUp, signInWithGoogle } = useAuth();
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmationEmail, setConfirmationEmail] = useState<string | null>(null);
  const [waitlist, setWaitlist] = useState(true);
  const dir = isRTL ? "rtl" : "ltr";

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (mode === "signin") {
        await signIn(email, password);
      } else {
        const result = await signUp(email, password, {
          waitlist_mobile_app: waitlist,
          ...readSurveyAnswers(),
        });
        if (result.needsEmailConfirmation) {
          setConfirmationEmail(email);
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setBusy(false);
    }
  };

  const handleGoogle = async () => {
    setError(null);
    try {
      await signInWithGoogle();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Google sign-in failed");
    }
  };

  if (confirmationEmail) {
    return (
      <div className="min-h-screen bg-cream flex items-center justify-center px-4">
        <div className="w-full max-w-md bg-stone-900 rounded-2xl p-6 border border-stone-700 shadow-lg text-center" dir={dir}>
          <div className="mx-auto mb-4 w-14 h-14 rounded-full bg-emerald-900/50 flex items-center justify-center text-emerald-400">
            <CircleCheckBig size={28} />
          </div>
          <h1 className="text-2xl font-bold text-stone-100">{t(["auth", "confirmTitle"])}</h1>
          <p className="text-stone-400 text-sm mt-3 leading-6">
            {tParts(["auth", "confirmBody"], { email: confirmationEmail })
              .map((p, i) =>
                p.text === confirmationEmail ? (
                  <span key={i} className="text-stone-100 font-medium">{p.text}</span>
                ) : (
                  <span key={i}>{p.text}</span>
                ),
              )}
          </p>
          <button
            onClick={() => {
              setConfirmationEmail(null);
              setMode("signin");
              setError(null);
            }}
            className="w-full mt-6 px-4 py-3 rounded-xl bg-emerald-600 text-white font-medium hover:bg-emerald-700 transition-colors"
          >
            {t(["auth", "backToSignin"])}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="relative min-h-screen bg-cream flex items-center justify-center px-4">
      <div className="absolute top-4 right-4">
        <ThemeToggle />
      </div>
      <div className="w-full max-w-md" dir={dir}>
        <div className="text-center mb-8">
          <AppLogo size={72} className="mx-auto mb-4 shadow-emerald-900/40" />
          <p className="text-stone-400 text-sm mt-2">
            {mode === "signin" ? t(["auth", "signinSubtitle"]) : t(["auth", "signupSubtitle"])}
          </p>
        </div>

        <div className="mb-4 flex items-start gap-3 bg-emerald-600/10 border border-emerald-600/30 rounded-xl px-4 py-3" dir={dir}>
          <Sparkles size={18} className="text-emerald-600 shrink-0 mt-0.5" />
          <p className="text-stone-200 text-xs leading-5">
            {t(["auth", "waitlistInfo"])}
          </p>
        </div>

        <div className="bg-stone-900 rounded-2xl p-6 border border-stone-700 shadow-lg">
          <button
            onClick={handleGoogle}
            className="w-full flex items-center justify-center gap-3 px-4 py-3 rounded-xl bg-stone-800 border border-stone-700 text-stone-100 font-medium hover:bg-stone-700 transition-colors"
          >
            <GoogleLogo size={20} />
            {t(["auth", "googleButton"])}
          </button>

          <div className="flex items-center gap-3 my-4">
            <div className="flex-1 h-px bg-stone-700" />
            <span className="text-stone-500 text-xs font-medium">{t(["auth", "or"])}</span>
            <div className="flex-1 h-px bg-stone-700" />
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="text-sm text-stone-400 mb-1 block">{t(["auth", "email"])}</label>
              <div className="relative">
                <Mail size={18} className="absolute left-3 top-1/2 -translate-y-1/2 text-stone-500" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full pl-10 pr-4 py-3 rounded-xl bg-stone-800 text-stone-100 border border-stone-700 focus:border-emerald-500 focus:outline-none"
                  placeholder="you@example.com"
                  dir="ltr"
                />
              </div>
            </div>

            <div>
              <label className="text-sm text-stone-400 mb-1 block">{t(["auth", "password"])}</label>
              <div className="relative">
                <Lock size={18} className="absolute left-3 top-1/2 -translate-y-1/2 text-stone-500" />
                <input
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full pl-10 pr-4 py-3 rounded-xl bg-stone-800 text-stone-100 border border-stone-700 focus:border-emerald-500 focus:outline-none"
                  placeholder="••••••••"
                  dir="ltr"
                />
              </div>
            </div>

            {error && (
              <p className="text-red-400 text-sm">{error}</p>
            )}

            {mode === "signup" && (
              <button
                type="button"
                onClick={() => setWaitlist((w) => !w)}
                className={`w-full flex items-center gap-3 px-4 py-3 rounded-xl border transition-all ${isRTL ? "text-right" : "text-left"} ${
                  waitlist
                    ? "bg-emerald-600/10 border-emerald-600/40"
                    : "bg-stone-800 border-stone-700"
                }`}
              >
                <div className={`w-9 h-9 rounded-lg flex items-center justify-center shrink-0 ${
                  waitlist ? "bg-emerald-600/20 text-emerald-400" : "bg-stone-700 text-stone-400"
                }`}>
                  <Smartphone size={18} />
                </div>
                <div className="flex-1 min-w-0">
                  <p className={`text-sm font-medium ${waitlist ? "text-emerald-400" : "text-stone-300"}`}>
                    {t(["auth", "waitlistTitle"])}
                  </p>
                  <p className="text-xs text-stone-500 leading-4 mt-0.5">
                    {t(["auth", "waitlistSub"])}
                  </p>
                </div>
                <div
                  className={`relative w-11 h-6 rounded-full transition-colors shrink-0 ${
                    waitlist ? "bg-emerald-600" : "bg-stone-700"
                  }`}
                >
                  <div
                    className={`absolute top-0.5 w-5 h-5 rounded-full bg-white shadow transition-transform ${
                      waitlist
                        ? isRTL ? "translate-x-0.5" : "translate-x-[22px]"
                        : isRTL ? "translate-x-[22px]" : "translate-x-0.5"
                    }`}
                  />
                </div>
              </button>
            )}

            <button
              type="submit"
              disabled={busy}
              className="w-full flex items-center justify-center gap-2 px-4 py-3 rounded-xl bg-emerald-600 text-white font-medium hover:bg-emerald-700 transition-colors disabled:opacity-50"
            >
              {busy && <Loader2 size={18} className="animate-spin" />}
              {mode === "signin" ? t(["auth", "signin"]) : t(["auth", "signup"])}
            </button>
          </form>

          <p className="text-center text-sm text-stone-400 mt-4">
            {mode === "signin" ? t(["auth", "noAccount"]) + " " : t(["auth", "haveAccount"]) + " "}
            <button
              onClick={() => {
                setMode(mode === "signin" ? "signup" : "signin");
                setError(null);
              }}
              className="text-emerald-400 hover:text-emerald-300 font-medium"
            >
              {mode === "signin" ? t(["auth", "toggleSignup"]) : t(["auth", "toggleSignin"])}
            </button>
          </p>
        </div>

        <p className="text-center text-stone-500 text-xs mt-3">
          {t(["auth", "termsPrefix"])}{" "}
          <a
            href="/terms.html"
            target="_blank"
            rel="noopener noreferrer"
            className="text-stone-400 hover:text-emerald-400 underline"
          >
            {t(["auth", "terms"])}
          </a>{" "}
          {t(["auth", "and"])}{" "}
          <a
            href="/privacy.html"
            target="_blank"
            rel="noopener noreferrer"
            className="text-stone-400 hover:text-emerald-400 underline"
          >
            {t(["auth", "privacy"])}
          </a>
          .
        </p>
      </div>
    </div>
  );
}
