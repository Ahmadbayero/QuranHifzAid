from dodopayments import DodoPayments
from api.config import settings

_client: DodoPayments | None = None


def get_dodo() -> DodoPayments:
    global _client
    if _client is None:
        _client = DodoPayments(
            bearer_token=settings.dodo_api_key,
            environment=settings.dodo_environment,
            webhook_key=settings.dodo_webhook_key,
        )
    return _client


def create_checkout(user_id: str, email: str, plan: str, hours: int = 0) -> dict:
    client = get_dodo()
    if plan == "topup":
        product_id = settings.hourly_product_id
        quantity = max(1, hours)
        metadata = {"type": "topup", "user_id": user_id, "hours": str(quantity)}
    else:
        product_id = settings.monthly_product_id if plan == "monthly" else settings.yearly_product_id
        quantity = 1
        metadata = {"type": "subscription", "user_id": user_id}
    return_url = f"{settings.frontend_url}/?billing=success"
    session = client.checkout_sessions.create(
        product_cart=[{"product_id": product_id, "quantity": quantity}],
        customer={"email": email},
        return_url=return_url,
        metadata=metadata,
    )
    return {"checkout_url": session.checkout_url, "session_id": session.session_id}
