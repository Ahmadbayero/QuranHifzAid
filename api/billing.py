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


def create_checkout(user_id: str, email: str, plan: str) -> dict:
    client = get_dodo()
    product_id = settings.monthly_product_id if plan == "monthly" else settings.yearly_product_id
    return_url = f"{settings.frontend_url}/?billing=success"
    session = client.checkout_sessions.create(
        product_cart=[{"product_id": product_id, "quantity": 1}],
        customer={"email": email},
        return_url=return_url,
    )
    return {"checkout_url": session.checkout_url, "session_id": session.session_id}
