import { useState } from "react";
import { CreditCard, Loader2, Check } from "lucide-react";
import { createCheckout, type Entitlement } from "../lib/api";

export function SubscriptionBar({ entitlement }: { entitlement: Entitlement | null }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!entitlement || entitlement.total_remaining > 0) return null;

  const handleCheckout = async (plan: "monthly" | "yearly") => {
    setError(null);
    setBusy(true);
    try {
      const { checkout_url } = await createCheckout(plan);
      window.location.href = checkout_url;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Checkout failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="absolute top-20 inset-x-0 z-30 px-4 animate-slide-down">
      <div className="max-w-4xl mx-auto">
        <div className="bg-stone-900 rounded-2xl p-4 border border-stone-700 shadow-lg">
          <p className="text-stone-300 text-sm mb-3">
            You've used all your minutes. Subscribe to continue:
          </p>
          <div className="flex gap-3">
            <button
              onClick={() => handleCheckout("monthly")}
              disabled={busy}
              className="flex-1 flex items-center justify-center gap-2 px-4 py-3 rounded-xl bg-emerald-600 text-white font-medium hover:bg-emerald-700 transition-colors disabled:opacity-50"
            >
              {busy ? <Loader2 size={18} className="animate-spin" /> : <CreditCard size={18} />}
              Monthly — $9.99
            </button>
            <button
              onClick={() => handleCheckout("yearly")}
              disabled={busy}
              className="flex-1 flex items-center justify-center gap-2 px-4 py-3 rounded-xl bg-stone-800 text-stone-100 font-medium border border-stone-700 hover:bg-stone-700 transition-colors disabled:opacity-50"
            >
              {busy ? <Loader2 size={18} className="animate-spin" /> : <Check size={18} />}
              Yearly — $89.99
            </button>
          </div>
          {error && <p className="text-red-400 text-sm mt-2">{error}</p>}
        </div>
      </div>
    </div>
  );
}
