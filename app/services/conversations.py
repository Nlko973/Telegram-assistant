from __future__ import annotations

from app.database.db import Database
from app.utils.time import utcnow_iso


async def touch_conversation(db: Database, user_id: int) -> None:
    await db.execute(
        """
        INSERT INTO conversations (user_id, status, last_message_at)
        VALUES (?, 'active', ?)
        ON CONFLICT(user_id) DO UPDATE SET last_message_at = excluded.last_message_at
        """,
        user_id,
        utcnow_iso(),
    )


async def set_status(db: Database, user_id: int, status: str) -> None:
    await db.execute(
        """
        INSERT INTO conversations (user_id, status, last_message_at)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET status = excluded.status
        """,
        user_id,
        status,
        utcnow_iso(),
    )


async def list_conversations(db: Database, status: str | None, limit: int) -> list[dict]:
    if status:
        rows = await db.fetchall(
            """
            SELECT c.*, u.username, u.first_name, u.last_name
            FROM conversations c
            JOIN users u ON u.id = c.user_id
            WHERE c.status = ?
            ORDER BY c.last_message_at DESC
            LIMIT ?
            """,
            status,
            limit,
        )
    else:
        rows = await db.fetchall(
            """
            SELECT c.*, u.username, u.first_name, u.last_name
            FROM conversations c
            JOIN users u ON u.id = c.user_id
            ORDER BY c.last_message_at DESC
            LIMIT ?
            """,
            limit,
        )
    return [dict(row) for row in rows]
