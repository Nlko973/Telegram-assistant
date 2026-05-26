from __future__ import annotations

from dataclasses import dataclass
import os

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    bot_token: str
    owner_id: int
    database_path: str
    log_level: str
    webhook_url: str | None
    webhook_path: str
    webhook_host: str
    webhook_port: int
    web_admin_host: str
    web_admin_port: int
    web_admin_user: str
    web_admin_pass: str
    web_admin_max_attempts: int
    web_admin_block_seconds: int
    web_admin_session_ttl: int
    rate_limit: int
    rate_period: int


def load_config() -> Config:
    load_dotenv()

    bot_token = os.getenv("BOT_TOKEN", "").strip()
    owner_id_raw = os.getenv("OWNER_ID", "").strip()
    if not bot_token or not owner_id_raw:
        raise RuntimeError("BOT_TOKEN and OWNER_ID must be set in environment.")

    try:
        owner_id = int(owner_id_raw)
    except ValueError as exc:
        raise RuntimeError("OWNER_ID must be a valid integer.") from exc

    database_path = os.getenv("DATABASE_PATH", "data/bot.db")
    log_level = os.getenv("LOG_LEVEL", "INFO")
    webhook_url = os.getenv("WEBHOOK_URL") or None
    webhook_path = os.getenv("WEBHOOK_PATH", "/webhook")
    webhook_host = os.getenv("WEBHOOK_HOST", "0.0.0.0")
    webhook_port = int(os.getenv("WEBHOOK_PORT", "8080"))
    web_admin_host = os.getenv("WEB_ADMIN_HOST", "0.0.0.0")
    web_admin_port = int(os.getenv("WEB_ADMIN_PORT", "8081"))
    web_admin_user = os.getenv("WEB_ADMIN_USER", "").strip()
    web_admin_pass = os.getenv("WEB_ADMIN_PASS", "").strip()
    web_admin_max_attempts = int(os.getenv("WEB_ADMIN_MAX_ATTEMPTS", "5"))
    web_admin_block_seconds = int(os.getenv("WEB_ADMIN_BLOCK_SECONDS", "900"))
    web_admin_session_ttl = int(os.getenv("WEB_ADMIN_SESSION_TTL", "43200"))
    rate_limit = int(os.getenv("RATE_LIMIT", "5"))
    rate_period = int(os.getenv("RATE_PERIOD", "10"))

    if not web_admin_user or not web_admin_pass:
        raise RuntimeError("WEB_ADMIN_USER and WEB_ADMIN_PASS must be set.")

    return Config(
        bot_token=bot_token,
        owner_id=owner_id,
        database_path=database_path,
        log_level=log_level,
        webhook_url=webhook_url,
        webhook_path=webhook_path,
        webhook_host=webhook_host,
        webhook_port=webhook_port,
        web_admin_host=web_admin_host,
        web_admin_port=web_admin_port,
        web_admin_user=web_admin_user,
        web_admin_pass=web_admin_pass,
        web_admin_max_attempts=web_admin_max_attempts,
        web_admin_block_seconds=web_admin_block_seconds,
        web_admin_session_ttl=web_admin_session_ttl,
        rate_limit=rate_limit,
        rate_period=rate_period,
    )
