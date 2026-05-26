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
    rate_limit = int(os.getenv("RATE_LIMIT", "5"))
    rate_period = int(os.getenv("RATE_PERIOD", "10"))

    return Config(
        bot_token=bot_token,
        owner_id=owner_id,
        database_path=database_path,
        log_level=log_level,
        webhook_url=webhook_url,
        webhook_path=webhook_path,
        webhook_host=webhook_host,
        webhook_port=webhook_port,
        rate_limit=rate_limit,
        rate_period=rate_period,
    )
