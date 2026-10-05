from __future__ import annotations

from app.database.db import Database
from app.utils.time import utcnow_iso


async def log_action(
    db: Database, actor_id: int, action: str, target_id: int | None, details: str | None
) -> None:
    await db.execute(
        """
        INSERT INTO audit_logs (actor_id, action, target_id, details, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        actor_id,
        action,
        target_id,
        details,
        utcnow_iso(),
    )


async def list_recent_actions(
    db: Database, limit: int = 10, search: str | None = None
) -> list[dict]:
    query = (search or "").strip()
    if query:
        like = f"%{query}%"
        rows = await db.fetchall(
            """
            SELECT * FROM audit_logs
            WHERE created_at LIKE ?
               OR CAST(actor_id AS TEXT) LIKE ?
               OR action LIKE ?
               OR CAST(target_id AS TEXT) LIKE ?
               OR details LIKE ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            like,
            like,
            like,
            like,
            like,
            limit,
        )
    else:
        rows = await db.fetchall(
            "SELECT * FROM audit_logs ORDER BY created_at DESC LIMIT ?", limit
        )
    return [dict(row) for row in rows]


async def clear_actions(db: Database) -> None:
    await db.execute("DELETE FROM audit_logs")
