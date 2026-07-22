import time
from jose import jwt, JWTError
from api.config import settings


def mint_inference_token(user_id: str, session_id: str, allowed_seconds: int) -> str:
    now = int(time.time())
    payload = {
        "sub": user_id,
        "sid": session_id,
        "sec": allowed_seconds,
        "iat": now,
        "exp": now + max(allowed_seconds, settings.inference_token_ttl_seconds),
    }
    return jwt.encode(payload, settings.inference_token_secret, algorithm="HS256")


def verify_inference_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, settings.inference_token_secret, algorithms=["HS256"])
    except JWTError:
        return None
