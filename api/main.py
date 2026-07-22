import logging

from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from api.config import settings
from api.auth import verify_internal_bearer, verify_supabase_jwt, get_user_id
from api.entitlements import get_remaining_seconds, request_inference_session, record_usage_for_session
from api.billing import create_checkout, get_dodo
from api.supabase_client import get_supabase

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("app_api")

app = FastAPI(title="Quran Hifz Aid — App API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


class CheckoutRequest(BaseModel):
    plan: str  # "monthly" or "yearly"


class UsageReport(BaseModel):
    session_id: str
    seconds: int


class GrantMinutesRequest(BaseModel):
    user_id: str
    minutes: int


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "app-api"}


@app.get("/api/me")
async def get_me(claims: dict = Depends(verify_supabase_jwt)):
    user_id = get_user_id(claims)
    email = claims.get("email", "")
    entitlement = get_remaining_seconds(user_id, email)
    return {
        "user_id": user_id,
        "email": email,
        "entitlement": entitlement,
    }


@app.post("/api/inference/request")
async def request_inference(claims: dict = Depends(verify_supabase_jwt)):
    user_id = get_user_id(claims)
    email = claims.get("email", "")
    result = request_inference_session(user_id, email)
    if not result["allowed"]:
        raise HTTPException(status_code=403, detail=result["reason"])
    return result


@app.post("/api/inference/usage")
async def report_usage(report: UsageReport, _: None = Depends(verify_internal_bearer)):
    updated = record_usage_for_session(report.session_id, report.seconds)
    return {"ok": True, "entitlement": updated}


@app.post("/api/billing/checkout")
async def create_billing_checkout(req: CheckoutRequest, claims: dict = Depends(verify_supabase_jwt)):
    if req.plan not in ("monthly", "yearly"):
        raise HTTPException(status_code=400, detail="plan must be 'monthly' or 'yearly'")
    user_id = get_user_id(claims)
    email = claims.get("email", "")
    result = create_checkout(user_id, email, req.plan)
    return result


@app.post("/webhooks/dodo")
async def dodo_webhook(request: Request):
    client = get_dodo()
    try:
        body = await request.body()
        unwrapped = client.webhooks.unwrap(
            body,
            headers={
                "webhook-id": request.headers.get("webhook-id", ""),
                "webhook-signature": request.headers.get("webhook-signature", ""),
                "webhook-timestamp": request.headers.get("webhook-timestamp", ""),
            },
        )
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid signature")

    event_type = unwrapped.get("type", "")
    data = unwrapped.get("data", {})
    sb = get_supabase()

    if event_type in ("subscription.active", "subscription.renewed", "subscription.updated"):
        sub_id = data.get("subscription_id", "")
        customer_id = data.get("customer_id", "")
        customer_email = data.get("customer", {}).get("email", "") if isinstance(data.get("customer"), dict) else data.get("customer_email", "")
        status = data.get("status", "active")
        current_period_start = data.get("current_period_start")
        current_period_end = data.get("current_period_end")
        plan_code = "monthly"
        product_id = data.get("product_id", "")
        if product_id == settings.yearly_product_id:
            plan_code = "yearly"

        existing = sb.table("subscriptions").select("*").eq("dodo_subscription_id", sub_id).execute()
        row = {
            "dodo_subscription_id": sub_id,
            "dodo_customer_id": customer_id,
            "status": status,
            "plan_code": plan_code,
            "current_period_start": current_period_start,
            "current_period_end": current_period_end,
        }
        if existing.data:
            sb.table("subscriptions").update(row).eq("dodo_subscription_id", sub_id).execute()
        else:
            user_lookup = sb.table("profiles").select("user_id").eq("email", customer_email).execute()
            if user_lookup.data:
                row["user_id"] = user_lookup.data[0]["user_id"]
                sb.table("subscriptions").insert(row).execute()
            else:
                logger.warning("Webhook: no user found for email %s", customer_email)

    elif event_type in ("subscription.on_hold", "subscription.failed"):
        sub_id = data.get("subscription_id", "")
        sb.table("subscriptions").update({"status": "on_hold"}).eq("dodo_subscription_id", sub_id).execute()

    elif event_type == "payment.failed":
        sub_id = data.get("subscription_id", "")
        if sub_id:
            sb.table("subscriptions").update({"status": "on_hold"}).eq("dodo_subscription_id", sub_id).execute()

    return {"received": True}


@app.post("/api/admin/grant-minutes")
async def grant_minutes(req: GrantMinutesRequest, _: None = Depends(verify_internal_bearer)):
    sb = get_supabase()
    profile = sb.table("profiles").select("free_seconds_remaining").eq("user_id", req.user_id).execute()
    if not profile.data:
        raise HTTPException(status_code=404, detail="User not found")
    current = profile.data[0].get("free_seconds_remaining", 0)
    new_total = current + req.minutes * 60
    sb.table("profiles").update({"free_seconds_remaining": new_total}).eq("user_id", req.user_id).execute()
    return {"ok": True, "user_id": req.user_id, "granted_minutes": req.minutes, "free_seconds_remaining": new_total}
