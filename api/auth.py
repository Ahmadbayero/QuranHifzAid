import httpx
from jose import JWTError, jwt

from fastapi import Header, HTTPException
from api.config import settings


def verify_supabase_jwt(authorization: str | None = Header(None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
    token = authorization.split(" ", 1)[1]
    if settings.supabase_jwt_secret:
        try:
            claims = jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                options={"verify_aud": False},
            )
            return {
                "sub": claims.get("sub", ""),
                "email": claims.get("email", ""),
                "role": claims.get("role", "authenticated"),
            }
        except JWTError:
            pass
    try:
        response = httpx.get(
            f"{settings.supabase_url}/auth/v1/user",
            headers={
                "Authorization": f"Bearer {token}",
                "apikey": settings.supabase_anon_key or settings.supabase_service_key,
            },
            timeout=10.0,
        )
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="Failed to verify token with Supabase")
    if response.status_code != 200:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user = response.json()
    return {
        "sub": user.get("id", ""),
        "email": user.get("email", ""),
        "role": user.get("role", "authenticated"),
    }


def verify_internal_bearer(authorization: str | None = Header(None)) -> None:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
    token = authorization.split(" ", 1)[1]
    if not settings.app_api_auth_token or token != settings.app_api_auth_token:
        raise HTTPException(status_code=401, detail="Invalid internal auth token")


def get_user_id(claims: dict) -> str:
    return claims.get("sub") or claims.get("id", "")
