from __future__ import annotations

from app.database.db import Database
from app.utils.time import utcnow_iso


async def record_message(
    db: Database,
    user_id: int,
    direction: str,
    message_type: str,
    telegram_message_id: int | None,
    owner_message_id: int | None,
    content: str | None,
) -> None:
    await db.execute(
        """
        INSERT INTO messages (
            user_id, direction, message_type, telegram_message_id, owner_message_id, content, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        user_id,
        direction,
        message_type,
        telegram_message_id,
        owner_message_id,
        content,
        utcnow_iso(),
    )


async def link_owner_message(
    db: Database, owner_message_id: int, user_id: int, user_message_id: int
) -> None:
    await db.execute(
        """
        INSERT INTO message_links (owner_message_id, user_id, user_message_id, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(owner_message_id) DO UPDATE SET
            user_id = excluded.user_id,
            user_message_id = excluded.user_message_id,
            created_at = excluded.created_at
        """,
        owner_message_id,
        user_id,
        user_message_id,
        utcnow_iso(),
    )


async def get_link_by_owner_message(
    db: Database, owner_message_id: int
) -> dict | None:
    row = await db.fetchone(
        "SELECT * FROM message_links WHERE owner_message_id = ?", owner_message_id
    )
    return dict(row) if row else None


async def list_user_messages(
    db: Database, user_id: int, limit: int, search: str | None = None
) -> list[dict]:
    if search:
        rows = await db.fetchall(
            """
            SELECT * FROM messages
            WHERE user_id = ? AND content LIKE ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            user_id,
            f"%{search}%",
            limit,
        )
    else:
        rows = await db.fetchall(
            """
            SELECT * FROM messages
            WHERE user_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            user_id,
            limit,
        )
    return [dict(row) for row in rows]


async def list_messages_global(
    db: Database, limit: int, search: str
) -> list[dict]:
    rows = await db.fetchall(
        """
        SELECT m.*, u.username, u.first_name, u.last_name
        FROM messages m
        JOIN users u ON u.id = m.user_id
        WHERE m.content LIKE ?
        ORDER BY m.created_at DESC
        LIMIT ?
        """,
        f"%{search}%",
        limit,
    )
    return [dict(row) for row in rows]


async def export_user_messages(db: Database, user_id: int) -> list[dict]:
    rows = await db.fetchall(
        """
        SELECT * FROM messages
        WHERE user_id = ?
        ORDER BY created_at ASC
        """,
        user_id,
    )
    return [dict(row) for row in rows]
