import { useEffect, useState } from "react";
import { ChevronDown, Clock, Crown, LogOut, X } from "lucide-react";
import { useAuth } from "../hooks/useAuth";
import type { Entitlement } from "../lib/api";
import { SubscriptionModal } from "./SubscriptionModal";

function formatMinutes(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  if (mins < 60) return `${mins}m`;
  const hrs = Math.floor(mins / 60);
  const rem = mins % 60;
  return rem > 0 ? `${hrs}h ${rem}m` : `${hrs}h`;
}

function avatarUrl(user: ReturnType<typeof useAuth>["user"]): string | null {
  if (!user) return null;
  return (user.user_metadata?.avatar_url as string | undefined) ??
    (user.user_metadata?.picture as string | undefined) ??
    null;
}

function userInitials(user: ReturnType<typeof useAuth>["user"]): string {
  if (!user) return "?";
  const name =
    (user.user_metadata?.name as string | undefined) ||
    (user.user_metadata?.full_name as string | undefined) ||
    user.email ||
    "";
  return name.trim().charAt(0).toUpperCase() || "?";
}

function userName(user: ReturnType<typeof useAuth>["user"]): string {
  if (!user) return "Guest";
  return (
    (user.user_metadata?.name as string | undefined) ||
    (user.user_metadata?.full_name as string | undefined) ||
    user.email ||
    "User"
  );
}

export function UserMenu({ entitlement }: { entitlement: Entitlement | null }) {
  const { user, signOut } = useAuth();
  const [open, setOpen] = useState(false);
  const [subOpen, setSubOpen] = useState(false);
  const avatar = avatarUrl(user);
  const initials = userInitials(user);
  const name = userName(user);
  const remaining = entitlement ? formatMinutes(entitlement.total_remaining) : "—";

  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [open]);

  const Avatar = ({ size = "sm" }: { size?: "sm" | "md" }) => {
    const classes =
      size === "sm"
        ? "w-8 h-8 text-sm"
        : "w-10 h-10 text-base";
    return (
      <div
        className={`${classes} rounded-full bg-emerald-900/50 text-emerald-300 flex items-center justify-center overflow-hidden shrink-0`}
      >
        {avatar ? (
          <img src={avatar} alt="" className="w-full h-full object-cover" />
        ) : (
          <span className="font-bold">{initials}</span>
        )}
      </div>
    );
  };

  return (
    <div>
      <button
        onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-2 rounded-full bg-stone-900 border border-stone-700 pl-1 pr-3 py-1 shadow-sm hover:shadow-md transition-shadow"
      >
        <Avatar size="sm" />
        <span className="text-sm font-semibold text-stone-200">{remaining}</span>
        <ChevronDown
          size={14}
          className={`text-stone-500 transition-transform ${open ? "rotate-180" : ""}`}
        />
      </button>

      {open && (
        <div className="fixed inset-0 z-50">
          <button
            onClick={() => setOpen(false)}
            className="absolute inset-0 bg-black/40 backdrop-blur-[2px]"
            aria-label="Close profile menu"
          />

          <div className="absolute inset-x-0 top-0 flex justify-end p-4 pt-20 sm:pt-24 pointer-events-none">
            <div className="pointer-events-auto w-full max-w-xs rounded-3xl border border-stone-700 bg-stone-900 p-4 shadow-2xl animate-slide-down">
              <div className="flex items-start justify-between gap-3 pb-3 border-b border-stone-700">
                <div className="flex items-center gap-3 min-w-0">
                  <Avatar size="md" />
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-stone-100 truncate">{name}</p>
                    <p className="text-xs text-stone-400 truncate">{user?.email}</p>
                  </div>
                </div>
                <button
                  onClick={() => setOpen(false)}
                  className="rounded-full p-2 text-stone-500 hover:bg-stone-800 hover:text-stone-200 transition-colors"
                  aria-label="Close profile menu"
                >
                  <X size={16} />
                </button>
              </div>

              <button
                onClick={() => {
                  setOpen(false);
                  setSubOpen(true);
                }}
                className="w-full py-3 space-y-2 rounded-2xl -mx-1 px-1 text-left hover:bg-stone-800/60 transition-colors group"
              >
                <div className="flex items-center justify-between text-sm">
                  <span className="text-stone-400 flex items-center gap-1.5">
                    <Clock size={14} />
                    Remaining
                  </span>
                  <span className="font-semibold text-stone-100">{remaining}</span>
                </div>
                <div className="flex items-center justify-between text-sm">
                  <span className="text-stone-400 flex items-center gap-1.5">
                    <Crown size={14} />
                    Plan
                  </span>
                  <span className="font-semibold text-emerald-400 flex items-center gap-1">
                    {entitlement?.has_subscription
                      ? entitlement.plan === "yearly"
                        ? "Yearly"
                        : "Monthly"
                      : "Free trial"}
                    <ChevronDown
                      size={12}
                      className="text-stone-500 -rotate-90 group-hover:text-stone-300 transition-colors"
                    />
                  </span>
                </div>
              </button>

              <button
                onClick={() => {
                  setOpen(false);
                  signOut();
                }}
                className="w-full mt-1 flex items-center justify-center gap-2 px-3 py-2.5 rounded-xl bg-stone-800 text-stone-200 text-sm font-medium hover:bg-stone-700 transition-colors"
              >
                <LogOut size={16} />
                Sign out
              </button>
            </div>
          </div>
        </div>
      )}

      {subOpen && (
        <SubscriptionModal
          entitlement={entitlement}
          onClose={() => setSubOpen(false)}
        />
      )}
    </div>
  );
}
