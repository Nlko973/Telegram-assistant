from __future__ import annotations

from app.database.db import Database
from app.services import content


DEFAULT_SETTINGS: dict[str, str] = {
    "start_text": content.START_TEXT,
    "guest_limit_reached": content.GUEST_LIMIT_REACHED,
    "basic_info": content.BASIC_INFO,
    "full_info": content.FULL_INFO,
    "basic_contacts": content.BASIC_CONTACTS,
    "full_contacts": content.FULL_CONTACTS,
    "music_info": content.MUSIC_INFO,
}


async def get_setting(db: Database, key: str) -> str | None:
    row = await db.fetchone("SELECT value FROM settings WHERE key = ?", key)
    if row:
        return row["value"]
    return DEFAULT_SETTINGS.get(key)


async def get_settings(db: Database, keys: list[str]) -> dict[str, str | None]:
    if not keys:
        return {}
    placeholders = ", ".join("?" for _ in keys)
    rows = await db.fetchall(
        f"SELECT key, value FROM settings WHERE key IN ({placeholders})",
        *keys,
    )
    result: dict[str, str | None] = {key: DEFAULT_SETTINGS.get(key) for key in keys}
    for row in rows:
        result[row["key"]] = row["value"]
    return result


async def set_setting(db: Database, key: str, value: str) -> None:
    await db.execute(
        """
        INSERT INTO settings (key, value)
        VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        key,
        value,
    )
