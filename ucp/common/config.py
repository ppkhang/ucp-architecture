import secrets
from dataclasses import dataclass
from functools import lru_cache

from cryptography.fernet import Fernet
from pydantic import Field, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Values published in this repo (old defaults, .env.example): anyone could sign tokens or decrypt platform tokens
PUBLIC_SECRETS = {"", "change-me", "dev-only-jwt-secret-change-me-32bytes", "ZGV2LW9ubHktZmVybmV0LWtleS1jaGFuZ2UtbWUhISE="}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)  # hard rule 13

    database_url: str = "postgresql://ucp:ucp@127.0.0.1:5432/ucp"
    redis_url: str = "redis://localhost:6379/0"
    rate_limit_per_minute: int = 60  # per agent, every authenticated call (APISpecs: UCP_RATE_LIMITED)
    daily_intent_quota: int = 1000  # per agent per UTC day, `POST /v1/intent` only (free tier; the number is a starting value)
    # Secrets: dev defaults only, set real values in .env outside local dev.
    jwt_secret: str = Field(default_factory=lambda: secrets.token_urlsafe(32))  # unset = random per process (dev only)
    # unset = random per process (dev only): stored platform tokens stop decrypting after a restart
    token_key: str = Field(default_factory=lambda: Fernet.generate_key().decode())
    public_url: str = "http://localhost:8000"
    mock_base_url: str = "http://localhost:9000"
    statix_base_url: str = "http://localhost:3000"  # the STATIX store
    statix_client_id: str = "ucp"
    statix_confirm_client_id: str = "ucp-confirm"
    statix_client_secret: str = ""  # unset = linking to STATIX is off. Must equal STATIX's UCP_CLIENT_SECRET
    statix_webhook_secret: str = ""  # must equal STATIX's UCP_WEBHOOK_SECRET; unset = STATIX webhooks are refused
    medusa_base_url: str = "http://localhost:9100"  # our own Medusa (the mock shop uses 9000)
    medusa_publishable_key: str = ""  # unset = Medusa is off. Created in Medusa's admin (API keys)
    medusa_client_id: str = "ucp"
    medusa_confirm_client_id: str = "ucp-confirm"
    medusa_client_secret: str = ""  # unset = linking to Medusa is off. Must equal Medusa's UCP_CLIENT_SECRET
    medusa_webhook_secret: str = ""  # must equal Medusa's UCP_WEBHOOK_SECRET; unset = Medusa webhooks are refused
    mock_client_id: str = "ucp"
    mock_confirm_client_id: str = "ucp-confirm"  # signs the user in on the confirmation page only
    mock_client_secret: str = "ucp-mock-secret"
    mock_webhook_secret: str = "mock-webhook-secret"  # same default as the mock shop
    workers_interval_seconds: float = 0  # 0 = background workers off (tests call them directly)
    sse_poll_seconds: float = 1
    sse_max_seconds: float = 300  # an event stream closes after this and the client reconnects
    sync_min_age_seconds: int = 30  # an order is not polled or reconciled sooner than this after its last touch
    checkout_ttl_seconds: int = 1800  # 30 minutes, v1.0 BR-14 (addendum B6)
    # BR-26, per shop user and platform across all agents
    max_open_checkouts: int = 3
    checkout_cooldown_after: int = 3  # this many expiries in a row ...
    checkout_cooldown_seconds: int = 600  # ... block new checkouts this long
    # ADR-011 drop watches: starting values, measure and adjust after a trial run
    max_drop_watches: int = 20  # per agent
    drop_poll_far_seconds: int = 300
    drop_poll_near_seconds: int = 15  # the floor: UCP never asks a shop about one drop more often than this
    drop_near_window_seconds: int = 600  # how long before the opening the near rate starts
    drop_poll_open_seconds: int = 30

    @field_validator("jwt_secret", "token_key", "mock_webhook_secret")
    @classmethod
    def _secret_not_public(cls, v: str, info: ValidationInfo) -> str:
        if v.strip() in PUBLIC_SECRETS:
            raise ValueError(f"{info.field_name.upper()} is blank or a published value; generate one (see .env.example)")
        if info.field_name == "token_key":
            Fernet(v)  # not a Fernet key: refuse at startup instead of a 500 on the first link
        return v


@dataclass(frozen=True)
class PlatformAuth:
    """How to sign users in at one shop: where its login page and its API are, and UCP's two clients there."""
    auth_base: str
    api_base: str
    client_id: str
    confirm_client_id: str  # signs the user in on the confirmation page only
    client_secret: str


def platform_auth(platform_id: str) -> PlatformAuth | None:
    """None when UCP cannot sign users in at this shop (unknown, or no secret configured). Read at call time, so tests can change settings."""
    s = get_settings()
    if platform_id == "mock":
        return PlatformAuth(s.mock_base_url, s.mock_base_url, s.mock_client_id, s.mock_confirm_client_id, s.mock_client_secret)
    if platform_id == "statix" and s.statix_client_secret:
        base = s.statix_base_url.rstrip("/")
        return PlatformAuth(base, f"{base}/api/shop", s.statix_client_id, s.statix_confirm_client_id, s.statix_client_secret)
    if platform_id == "medusa" and s.medusa_client_secret:
        base = s.medusa_base_url.rstrip("/")
        return PlatformAuth(base, f"{base}/ucp", s.medusa_client_id, s.medusa_confirm_client_id, s.medusa_client_secret)
    return None


@lru_cache
def get_settings() -> Settings:
    return Settings()
