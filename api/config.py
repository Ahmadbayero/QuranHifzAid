import json
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


ENV_FILE = Path(__file__).resolve().with_name(".env")


class Settings(BaseSettings):
    supabase_url: str = ""
    supabase_service_key: str = ""
    supabase_anon_key: str = ""
    supabase_jwt_secret: str = ""
    app_api_auth_token: str = ""

    dodo_api_key: str = Field(default="", validation_alias=AliasChoices("dodo_api_key", "dodo_payments_api_key"))
    dodo_webhook_key: str = Field(default="", validation_alias=AliasChoices("dodo_webhook_key", "dodo_payments_webhook_key"))
    dodo_environment: str = Field(default="test_mode", validation_alias=AliasChoices("dodo_environment", "dodo_payments_environment"))

    monthly_product_id: str = Field(default="", validation_alias=AliasChoices("monthly_product_id", "dodo_monthly_product_id"))
    yearly_product_id: str = Field(default="", validation_alias=AliasChoices("yearly_product_id", "dodo_yearly_product_id"))
    hourly_product_id: str = Field(default="", validation_alias=AliasChoices("hourly_product_id", "dodo_hourly_product_id"))

    inference_token_secret: str = "change-me-in-production"
    inference_token_ttl_seconds: int = 60

    qf_client_id: str = ""
    qf_client_secret: str = ""
    qf_environment: str = Field(default="prelive", validation_alias=AliasChoices("qf_environment", "qf_env"))

    app_api_url: str = "http://localhost:8001"
    frontend_url: str = "http://localhost:5173"

    free_trial_seconds: int = 600
    monthly_quota_seconds: int = 86400

    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "https://quranhifzaid.netlify.app",
        "https://mahfuzquran.netlify.app",
    ]

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value):
        if not value:
            return [
                "http://localhost:5173",
                "http://127.0.0.1:5173",
                "https://quranhifzaid.netlify.app",
                "https://mahfuzquran.netlify.app",
            ]
        if isinstance(value, str):
            value = value.strip()
            if not value:
                return [
                    "http://localhost:5173",
                    "http://127.0.0.1:5173",
                    "https://quranhifzaid.netlify.app",
                    "https://mahfuzquran.netlify.app",
                ]
            if value.startswith("["):
                return json.loads(value)
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore")


settings = Settings()
