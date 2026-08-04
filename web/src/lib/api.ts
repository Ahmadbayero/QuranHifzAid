import { supabase } from "./supabase";

const API_BASE = import.meta.env.VITE_APP_API_URL ?? "";
const isNgrokApi = API_BASE.includes("ngrok-free.dev") || API_BASE.includes("ngrok.app") || API_BASE.includes("ngrok.io");

export interface Entitlement {
  free_remaining: number;
  paid_remaining: number;
  topup_remaining: number;
  total_remaining: number;
  has_subscription: boolean;
  plan: string | null;
  period_end: string | null;
}

export interface InferenceSessionResponse {
  allowed: boolean;
  token?: string;
  session_id?: string;
  allowed_seconds?: number;
  entitlement?: Entitlement;
  reason?: string;
}

export interface MeResponse {
  user_id: string;
  email: string;
  entitlement: Entitlement;
}

export interface CheckoutResponse {
  checkout_url: string;
  session_id: string;
}

async function authFetch(path: string, options: RequestInit = {}) {
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session) throw new Error("Not authenticated");

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Authorization: `Bearer ${session.access_token}`,
    ...((options.headers as Record<string, string>) ?? {}),
  };

  if (isNgrokApi) {
    headers["ngrok-skip-browser-warning"] = "1";
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `HTTP ${res.status}`);
  }
  return res;
}

export async function getMe(): Promise<MeResponse> {
  const res = await authFetch("/api/me");
  return res.json();
}

export async function requestInferenceSession(): Promise<InferenceSessionResponse> {
  const res = await authFetch("/api/inference/request", { method: "POST" });
  return res.json();
}

export function decodeJwtExp(token: string): number | null {
  try {
    const payload = token.split(".")[1];
    const json = JSON.parse(
      atob(payload.replace(/-/g, "+").replace(/_/g, "/")),
    );
    return typeof json.exp === "number" ? json.exp : null;
  } catch {
    return null;
  }
}

export async function createCheckout(
  plan: "monthly" | "yearly" | "topup",
  hours?: number,
): Promise<CheckoutResponse> {
  const res = await authFetch("/api/billing/checkout", {
    method: "POST",
    body: JSON.stringify(hours ? { plan, hours } : { plan }),
  });
  return res.json();
}
