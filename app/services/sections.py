from __future__ import annotations

from app.database.db import Database
from app.utils.time import utcnow_iso


DEFAULT_SECTIONS = [
    ("Базовые ссылки", "Пример базового раздела.", 0),
    ("Приватный раздел", "Пример приватного раздела.", 1),
]


async def ensure_default_sections(db: Database) -> None:
    row = await db.fetchone("SELECT COUNT(1) as count FROM sections")
    if row and row["count"] > 0:
        return
    now = utcnow_iso()
    await db.executemany(
        """
        INSERT INTO sections (title, content, is_premium, is_active, created_at, updated_at)
        VALUES (?, ?, ?, 1, ?, ?)
        """,
        [(title, content, premium, now, now) for title, content, premium in DEFAULT_SECTIONS],
    )


async def list_sections(db: Database, include_inactive: bool = False) -> list[dict]:
    if include_inactive:
        rows = await db.fetchall("SELECT * FROM sections ORDER BY id ASC")
    else:
        rows = await db.fetchall(
            "SELECT * FROM sections WHERE is_active = 1 ORDER BY id ASC"
        )
    return [dict(row) for row in rows]


async def get_section(db: Database, section_id: int) -> dict | None:
    row = await db.fetchone("SELECT * FROM sections WHERE id = ?", section_id)
    return dict(row) if row else None


async def add_section(
    db: Database, title: str, content: str, is_premium: bool
) -> None:
    now = utcnow_iso()
    await db.execute(
        """
        INSERT INTO sections (title, content, is_premium, is_active, created_at, updated_at)
        VALUES (?, ?, ?, 1, ?, ?)
        """,
        title,
        content,
        1 if is_premium else 0,
        now,
        now,
    )


async def update_section(
    db: Database, section_id: int, title: str, content: str, is_premium: bool
) -> None:
    await db.execute(
        """
        UPDATE sections
        SET title = ?, content = ?, is_premium = ?, updated_at = ?
        WHERE id = ?
        """,
        title,
        content,
        1 if is_premium else 0,
        utcnow_iso(),
        section_id,
    )


async def toggle_section(db: Database, section_id: int, is_active: bool) -> None:
    await db.execute(
        """
        UPDATE sections
        SET is_active = ?, updated_at = ?
        WHERE id = ?
        """,
        1 if is_active else 0,
        utcnow_iso(),
        section_id,
    )
