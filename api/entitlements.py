from datetime import datetime, timedelta, timezone
from uuid import uuid4

from api.supabase_client import get_supabase
from api.config import settings
from api.tokens import mint_inference_token


def _get_or_create_profile(user_id: str, email: str | None = None):
    sb = get_supabase()
    res = sb.table("profiles").select("*").eq("user_id", user_id).execute()
    if res.data:
        if email and res.data[0].get("email") != email:
            sb.table("profiles").update({"email": email}).eq("user_id", user_id).execute()
            res = sb.table("profiles").select("*").eq("user_id", user_id).execute()
        return res.data[0]
    sb.table("profiles").insert({
        "user_id": user_id,
        "email": email or "",
        "free_seconds_remaining": settings.free_trial_seconds,
    }).execute()
    res = sb.table("profiles").select("*").eq("user_id", user_id).execute()
    return res.data[0] if res.data else None


def get_subscription(user_id: str) -> dict | None:
    sb = get_supabase()
    res = sb.table("subscriptions").select("*").eq("user_id", user_id).execute()
    if not res.data:
        return None
    sub = res.data[0]
    if sub.get("status") != "active":
        return None
    if sub.get("current_period_end"):
        end = sub["current_period_end"]
        if isinstance(end, str):
            end = datetime.fromisoformat(end.replace("Z", "+00:00"))
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        if end < datetime.now(timezone.utc):
            return None
    return sub


def _current_quota_window(sub: dict) -> tuple[str, str]:
    now = datetime.now(timezone.utc)
    start = sub.get("current_period_start")
    if isinstance(start, str) and start:
        try:
            start = datetime.fromisoformat(start.replace("Z", "+00:00"))
        except ValueError:
            start = None
    if isinstance(start, datetime):
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        if start > now:
            start = now
        while start + timedelta(days=30) <= now:
            start += timedelta(days=30)
        return start.isoformat(), (start + timedelta(days=30)).isoformat()
    return (now - timedelta(days=30)).isoformat(), now.isoformat()


def get_remaining_seconds(user_id: str, email: str | None = None) -> dict:
    sb = get_supabase()
    profile = _get_or_create_profile(user_id, email)
    free_remaining = profile.get("free_seconds_remaining", 0) if profile else 0
    topup_remaining = profile.get("purchased_seconds_remaining", 0) if profile else 0

    sub = get_subscription(user_id)
    if sub:
        period_start, period_end = _current_quota_window(sub)
        res = sb.table("usage_ledger").select("seconds,paid_seconds").eq("user_id", user_id).gte("created_at", period_start).lt("created_at", period_end).execute()
        used = sum(
            r["paid_seconds"] if r.get("paid_seconds") is not None else r["seconds"]
            for r in res.data
        ) if res.data else 0
        paid_remaining = max(0, settings.monthly_quota_seconds - used)
        return {
            "free_remaining": free_remaining,
            "paid_remaining": paid_remaining,
            "topup_remaining": topup_remaining,
            "total_remaining": free_remaining + paid_remaining + topup_remaining,
            "has_subscription": True,
            "plan": sub.get("plan_code", "monthly"),
            "period_end": sub.get("current_period_end"),
        }

    return {
        "free_remaining": free_remaining,
        "paid_remaining": 0,
        "topup_remaining": topup_remaining,
        "total_remaining": free_remaining + topup_remaining,
        "has_subscription": False,
        "plan": None,
        "period_end": None,
    }


def request_inference_session(user_id: str, email: str | None = None) -> dict:
    entitlement = get_remaining_seconds(user_id, email)
    total = entitlement["total_remaining"]
    if total <= 0:
        return {"allowed": False, "reason": "no_quota", "entitlement": entitlement}

    session_id = f"sess_{uuid4().hex}"
    allowed_seconds = min(total, 600)
    token = mint_inference_token(user_id, session_id, allowed_seconds)

    sb = get_supabase()
    sb.table("inference_sessions").insert({
        "session_id": session_id,
        "user_id": user_id,
        "allowed_seconds": allowed_seconds,
        "status": "pending",
    }).execute()

    return {
        "allowed": True,
        "token": token,
        "session_id": session_id,
        "allowed_seconds": allowed_seconds,
        "entitlement": entitlement,
    }


def record_usage(user_id: str, session_id: str, seconds: int) -> dict:
    sb = get_supabase()
    entitlement = get_remaining_seconds(user_id)
    free_remaining = entitlement["free_remaining"]
    paid_remaining = entitlement["paid_remaining"]
    topup_remaining = entitlement["topup_remaining"]

    free_used = min(seconds, free_remaining)
    after_free = seconds - free_used
    paid_used = min(after_free, paid_remaining)
    topup_used = after_free - paid_used

    if free_used > 0:
        sb.table("profiles").update({
            "free_seconds_remaining": free_remaining - free_used
        }).eq("user_id", user_id).execute()

    if topup_used > 0:
        sb.table("profiles").update({
            "purchased_seconds_remaining": max(0, topup_remaining - topup_used)
        }).eq("user_id", user_id).execute()

    sb.table("usage_ledger").insert({
        "user_id": user_id,
        "session_id": session_id,
        "seconds": seconds,
        "free_seconds": free_used,
        "paid_seconds": paid_used,
        "purchased_seconds": topup_used,
    }).execute()

    sb.table("inference_sessions").update({
        "status": "completed",
        "actual_seconds": seconds,
    }).eq("session_id", session_id).execute()

    return get_remaining_seconds(user_id)


def add_purchased_seconds(user_id: str, seconds: int) -> None:
    sb = get_supabase()
    res = sb.table("profiles").select("purchased_seconds_remaining").eq("user_id", user_id).execute()
    current = res.data[0].get("purchased_seconds_remaining", 0) if res.data else 0
    sb.table("profiles").update({
        "purchased_seconds_remaining": (current or 0) + seconds
    }).eq("user_id", user_id).execute()


def record_usage_for_session(session_id: str, seconds: int) -> dict:
    sb = get_supabase()
    session = sb.table("inference_sessions").select("user_id").eq("session_id", session_id).execute()
    if not session.data:
        raise ValueError("Unknown session_id")
    user_id = session.data[0]["user_id"]
    return record_usage(user_id, session_id, seconds)
