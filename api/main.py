import logging

from fastapi import FastAPI, Request, Response, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from api.config import settings
from api.auth import verify_internal_bearer, verify_supabase_jwt, get_user_id
from api.entitlements import get_remaining_seconds, request_inference_session, record_usage_for_session, add_purchased_seconds
from api.billing import create_checkout, get_dodo
from api.quran_foundation import QuranFoundationError, quran_foundation
from dodopayments import AuthenticationError as DodoAuthError, APIConnectionError as DodoConnError, APIStatusError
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
    plan: str  # "monthly", "yearly" or "topup"
    hours: int = 0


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


@app.get("/api/quran/verse/{surah}/{ayah}/page")
async def get_mushaf_page_for_verse(
    surah: int,
    ayah: int,
    response: Response,
    _: dict = Depends(verify_supabase_jwt),
):
    if not 1 <= surah <= 114 or ayah < 1:
        raise HTTPException(status_code=400, detail="Invalid Quran verse")
    try:
        page = await quran_foundation.get_page_for_verse(surah, ayah)
    except QuranFoundationError as exc:
        logger.warning("Mushaf page request failed: %s", exc)
        raise HTTPException(status_code=503, detail=str(exc))
    response.headers["Cache-Control"] = "private, max-age=21600"
    return page


@app.get("/api/quran/pages/{page_number}")
async def get_mushaf_page(
    page_number: int,
    response: Response,
    _: dict = Depends(verify_supabase_jwt),
):
    try:
        page = await quran_foundation.get_page(page_number)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except QuranFoundationError as exc:
        logger.warning("Mushaf page request failed: %s", exc)
        raise HTTPException(status_code=503, detail=str(exc))
    response.headers["Cache-Control"] = "private, max-age=21600"
    return page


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
    if req.plan not in ("monthly", "yearly", "topup"):
        raise HTTPException(status_code=400, detail="plan must be 'monthly', 'yearly' or 'topup'")
    if req.plan == "topup" and not 1 <= req.hours <= 100:
        raise HTTPException(status_code=400, detail="hours must be between 1 and 100")
    user_id = get_user_id(claims)
    email = claims.get("email", "")
    try:
        result = create_checkout(user_id, email, req.plan, req.hours)
    except DodoAuthError:
        raise HTTPException(status_code=502, detail="Payment provider rejected credentials. Check Dodo API key.")
    except DodoConnError:
        raise HTTPException(status_code=502, detail="Could not connect to payment provider.")
    except APIStatusError as e:
        raise HTTPException(status_code=502, detail=f"Payment provider error: {e}")
    return result


@app.post("/webhooks/dodo")
async def dodo_webhook(request: Request):
    client = get_dodo()
    try:
        body = await request.body()
        unwrapped = client.webhooks.unwrap(
            body.decode("utf-8") if isinstance(body, bytes) else body,
            headers={
                "webhook-id": request.headers.get("webhook-id", ""),
                "webhook-signature": request.headers.get("webhook-signature", ""),
                "webhook-timestamp": request.headers.get("webhook-timestamp", ""),
            },
        )
    except Exception as e:
        logger.error("Webhook signature verification failed: %s: %s", type(e).__name__, e)
        raise HTTPException(status_code=401, detail="Invalid signature")

    event_type = unwrapped.type
    data = unwrapped.data
    sub_id = getattr(data, "subscription_id", "")
    logger.info("Webhook received: type=%s, sub=%s", event_type, sub_id)
    sb = get_supabase()

    try:
        if event_type in ("subscription.active", "subscription.renewed", "subscription.updated"):
            customer = getattr(data, "customer", None)
            customer_id = getattr(customer, "customer_id", "") if customer else ""
            customer_email = getattr(customer, "email", "") if customer else ""
            status = str(getattr(data, "status", "active"))
            current_period_start = str(getattr(data, "previous_billing_date", "") or getattr(data, "created_at", ""))
            current_period_end = str(getattr(data, "next_billing_date", "") or getattr(data, "expires_at", ""))
            plan_code = "monthly"
            product_id = getattr(data, "product_id", "")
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
                logger.info("Webhook: updated subscription %s", sub_id)
            else:
                user_lookup = sb.table("profiles").select("user_id").eq("email", customer_email).execute()
                if user_lookup.data:
                    row["user_id"] = user_lookup.data[0]["user_id"]
                    sb.table("subscriptions").insert(row).execute()
                    logger.info("Webhook: inserted subscription %s for user %s", sub_id, row["user_id"])
                else:
                    logger.warning("Webhook: no user found for email %s", customer_email)

        elif event_type in ("subscription.on_hold", "subscription.failed"):
            sb.table("subscriptions").update({"status": "on_hold"}).eq("dodo_subscription_id", sub_id).execute()
            logger.info("Webhook: set subscription %s to on_hold", sub_id)

        elif event_type == "payment.failed":
            if sub_id:
                sb.table("subscriptions").update({"status": "on_hold"}).eq("dodo_subscription_id", sub_id).execute()
                logger.info("Webhook: payment.failed for %s", sub_id)

        elif event_type == "payment.succeeded":
            metadata = getattr(data, "metadata", None) or {}
            if isinstance(metadata, dict) and metadata.get("type") == "topup":
                payment_id = getattr(data, "payment_id", "") or getattr(data, "id", "")
                try:
                    hours = int(metadata.get("hours", 0) or 0)
                except (TypeError, ValueError):
                    hours = 0
                uid = metadata.get("user_id", "")
                if not payment_id or hours <= 0:
                    logger.warning("Webhook: malformed topup payment (payment_id=%s hours=%s)", payment_id, hours)
                else:
                    existing = sb.table("topups").select("payment_id").eq("payment_id", payment_id).execute()
                    if existing.data:
                        logger.info("Webhook: topup %s already processed", payment_id)
                    else:
                        if not uid:
                            customer = getattr(data, "customer", None)
                            customer_email = getattr(customer, "email", "") if customer else ""
                            user_lookup = sb.table("profiles").select("user_id").eq("email", customer_email).execute()
                            uid = user_lookup.data[0]["user_id"] if user_lookup.data else ""
                        if uid:
                            sb.table("topups").insert({"payment_id": payment_id, "user_id": uid, "hours": hours}).execute()
                            add_purchased_seconds(uid, hours * 3600)
                            logger.info("Webhook: credited %d hours to user %s (payment %s)", hours, uid, payment_id)
                        else:
                            logger.warning("Webhook: no user found for topup payment %s", payment_id)
            else:
                logger.info("Webhook: payment.succeeded (not a topup)")

        else:
            logger.info("Webhook: unhandled event type %s", event_type)

    except Exception as e:
        logger.error("Webhook processing failed: %s: %s", type(e).__name__, e)
        raise HTTPException(status_code=500, detail=f"Webhook processing error: {e}")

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
