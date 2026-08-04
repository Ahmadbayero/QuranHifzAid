import { useState } from "react";
import { createPortal } from "react-dom";
import { Check, Clock, CreditCard, Crown, Loader2, Sparkles, Timer, X } from "lucide-react";
import { createCheckout, type Entitlement } from "../lib/api";

function formatMinutes(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  if (mins < 60) return `${mins}m`;
  const hrs = Math.floor(mins / 60);
  const rem = mins % 60;
  return rem > 0 ? `${hrs}h ${rem}m` : `${hrs}h`;
}

function formatPeriodEnd(iso: string | null): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (isNaN(d.getTime())) return null;
  return d.toLocaleDateString(undefined, {
    year: "numeric",
    month: "long",
    day: "numeric",
  });
}

interface PlanOption {
  id: "monthly" | "yearly";
  label: string;
  price: string;
  per: string;
  highlight?: boolean;
  badge?: string;
}

const PLANS: PlanOption[] = [
  { id: "monthly", label: "Monthly", price: "$9.99", per: "/month" },
  {
    id: "yearly",
    label: "Yearly",
    price: "$89.99",
    per: "/year",
    highlight: true,
    badge: "Save 25%",
  },
];

const TOPUP_HOUR_OPTIONS = [1, 2, 5, 10];

export function SubscriptionModal({
  entitlement,
  onClose,
  message,
}: {
  entitlement: Entitlement | null;
  onClose: () => void;
  message?: string;
}) {
  const [busyPlan, setBusyPlan] = useState<"monthly" | "yearly" | null>(null);
  const [busyTopup, setBusyTopup] = useState(false);
  const [topupHours, setTopupHours] = useState(2);
  const [error, setError] = useState<string | null>(null);

  const isFree = !entitlement || !entitlement.has_subscription;
  const planLabel = !entitlement
    ? "—"
    : entitlement.has_subscription
      ? entitlement.plan === "yearly"
        ? "Yearly"
        : "Monthly"
      : "Free trial";
  const remaining = entitlement ? formatMinutes(entitlement.total_remaining) : "—";
  const freeRemaining = entitlement ? formatMinutes(entitlement.free_remaining) : "—";
  const paidRemaining = entitlement ? formatMinutes(entitlement.paid_remaining) : "—";
  const topupRemaining = entitlement ? formatMinutes(entitlement.topup_remaining ?? 0) : "—";
  const renewDate = formatPeriodEnd(entitlement?.period_end ?? null);

  const handleCheckout = async (plan: "monthly" | "yearly") => {
    setError(null);
    setBusyPlan(plan);
    try {
      const { checkout_url } = await createCheckout(plan);
      window.location.href = checkout_url;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Checkout failed");
      setBusyPlan(null);
    }
  };

  const handleTopup = async () => {
    setError(null);
    setBusyTopup(true);
    try {
      const { checkout_url } = await createCheckout("topup", topupHours);
      window.location.href = checkout_url;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Checkout failed");
      setBusyTopup(false);
    }
  };

  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-start sm:items-center justify-center p-4 overflow-y-auto">
      <button
        onClick={onClose}
        className="absolute inset-0 bg-black/50 backdrop-blur-[2px]"
        aria-label="Close subscription modal"
      />

      <div className="relative w-full max-w-md my-auto rounded-3xl border border-stone-700 bg-stone-900 p-5 shadow-2xl animate-slide-down">
        <div className="flex items-start justify-between gap-3 pb-4 border-b border-stone-700">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-emerald-900/60 text-emerald-300 flex items-center justify-center">
              <Crown size={18} />
            </div>
            <div>
              <h2 className="text-base font-semibold text-stone-100">Subscription</h2>
              <p className="text-xs text-stone-400">Manage your plan and minutes</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="rounded-full p-2 text-stone-500 hover:bg-stone-800 hover:text-stone-200 transition-colors"
            aria-label="Close"
          >
            <X size={16} />
          </button>
        </div>

        {message && (
          <div className="mt-4 rounded-2xl border border-amber-800/50 bg-amber-950/40 px-4 py-3 text-sm text-amber-300">
            {message}
          </div>
        )}

        <div className="py-4 space-y-3">
          <div className="flex items-center justify-between rounded-2xl bg-stone-800/60 px-4 py-3">
            <span className="text-sm text-stone-400 flex items-center gap-2">
              <Crown size={15} />
              Current plan
            </span>
            <span
              className={`text-sm font-semibold ${
                isFree ? "text-stone-200" : "text-emerald-400"
              }`}
            >
              {planLabel}
            </span>
          </div>

          <div className="flex items-center justify-between rounded-2xl bg-stone-800/60 px-4 py-3">
            <span className="text-sm text-stone-400 flex items-center gap-2">
              <Clock size={15} />
              Minutes remaining
            </span>
            <span className="text-sm font-semibold text-stone-100">{remaining}</span>
          </div>

          {entitlement && !isFree && renewDate && (
            <div className="flex items-center justify-between rounded-2xl bg-stone-800/60 px-4 py-3">
              <span className="text-sm text-stone-400">Renews on</span>
              <span className="text-sm font-semibold text-stone-100">{renewDate}</span>
            </div>
          )}

          {entitlement && (entitlement.free_remaining > 0 || entitlement.paid_remaining > 0 || (entitlement.topup_remaining ?? 0) > 0) && (
            <div className="flex flex-wrap gap-2 text-xs text-stone-500">
              {entitlement.free_remaining > 0 && (
                <span className="rounded-full bg-stone-800 px-2.5 py-1">
                  Free: {freeRemaining}
                </span>
              )}
              {entitlement.paid_remaining > 0 && (
                <span className="rounded-full bg-emerald-900/40 text-emerald-300 px-2.5 py-1">
                  Paid: {paidRemaining}
                </span>
              )}
              {(entitlement.topup_remaining ?? 0) > 0 && (
                <span className="rounded-full bg-amber-900/40 text-amber-300 px-2.5 py-1">
                  Purchased: {topupRemaining}
                </span>
              )}
            </div>
          )}
        </div>

        <div className="pt-2 border-t border-stone-700">
          <div className="flex items-center gap-1.5 mb-3 text-stone-300 text-sm">
            <Timer size={15} className="text-amber-400" />
            <span>Extra hours — $1 per hour</span>
          </div>
          <div className="flex items-center gap-2">
            <div className="flex gap-1.5">
              {TOPUP_HOUR_OPTIONS.map((h) => (
                <button
                  key={h}
                  onClick={() => setTopupHours(h)}
                  disabled={busyTopup}
                  className={`rounded-xl px-3 py-2 text-sm font-semibold transition-colors disabled:opacity-50 ${
                    topupHours === h
                      ? "bg-amber-500 text-stone-900"
                      : "bg-stone-800 text-stone-300 hover:bg-stone-700"
                  }`}
                >
                  {h}h
                </button>
              ))}
            </div>
            <button
              onClick={handleTopup}
              disabled={busyTopup || busyPlan !== null}
              className="flex-1 flex items-center justify-center gap-2 rounded-xl bg-amber-500 text-stone-900 px-4 py-2 text-sm font-semibold hover:bg-amber-400 transition-colors disabled:opacity-50"
            >
              {busyTopup ? <Loader2 size={14} className="animate-spin" /> : <CreditCard size={14} />}
              {busyTopup ? "Redirecting..." : `Buy — $${topupHours}.00`}
            </button>
          </div>
        </div>

        {isFree ? (
          <div className="pt-2 border-t border-stone-700">
            <div className="flex items-center gap-1.5 mb-3 text-stone-300 text-sm">
              <Sparkles size={15} className="text-emerald-400" />
              <span>Upgrade to keep reciting</span>
            </div>
            <div className="grid grid-cols-2 gap-3">
              {PLANS.map((plan) => (
                <button
                  key={plan.id}
                  onClick={() => handleCheckout(plan.id)}
                  disabled={busyPlan !== null}
                  className={`relative flex flex-col items-start gap-0.5 rounded-2xl p-4 text-left transition-colors disabled:opacity-50 ${
                    plan.highlight
                      ? "bg-emerald-600 text-white hover:bg-emerald-700"
                      : "bg-stone-800 text-stone-100 hover:bg-stone-700"
                  }`}
                >
                  {plan.badge && (
                    <span className="absolute top-2 right-2 rounded-full bg-white/20 text-[10px] font-semibold px-2 py-0.5">
                      {plan.badge}
                    </span>
                  )}
                  <span className="text-sm font-semibold">{plan.label}</span>
                  <span className="flex items-baseline gap-0.5">
                    <span className="text-lg font-bold">{plan.price}</span>
                    <span className="text-xs opacity-80">{plan.per}</span>
                  </span>
                  <span className="mt-1 flex items-center gap-1 text-xs opacity-90">
                    {busyPlan === plan.id ? (
                      <Loader2 size={12} className="animate-spin" />
                    ) : plan.highlight ? (
                      <Check size={12} />
                    ) : (
                      <CreditCard size={12} />
                    )}
                    {busyPlan === plan.id ? "Redirecting..." : "Subscribe"}
                  </span>
                </button>
              ))}
            </div>
            {error && <p className="text-red-400 text-sm mt-3">{error}</p>}
          </div>
        ) : (
          <div className="pt-2 border-t border-stone-700">
            <p className="text-center text-sm text-stone-400 py-2">
              You're on the <span className="text-emerald-400 font-semibold">{planLabel}</span> plan.
              {renewDate && ` Renews ${renewDate}.`}
            </p>
          </div>
        )}

        <p className="mt-4 text-right text-[11px] text-stone-500">
          Need help?{" "}
          <a
            href="mailto:ahmadbayero00@gmail.com"
            className="underline decoration-stone-600 hover:text-stone-300 hover:decoration-stone-400 transition-colors"
          >
            ahmadbayero00@gmail.com
          </a>
        </p>
      </div>
    </div>,
    document.body,
  );
}
