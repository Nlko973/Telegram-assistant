from __future__ import annotations

from app.database.db import Database
from app.utils.time import utcnow_iso


async def create_request(
    db: Database, user_id: int, request_type: str, message: str | None
) -> int:
    await db.execute(
        """
        INSERT INTO access_requests (user_id, request_type, message, status, created_at)
        VALUES (?, ?, ?, 'pending', ?)
        """,
        user_id,
        request_type,
        message,
        utcnow_iso(),
    )
    row = await db.fetchone("SELECT last_insert_rowid() as id")
    return int(row["id"]) if row else 0


async def list_pending_requests(db: Database) -> list[dict]:
    rows = await db.fetchall(
        """
        SELECT r.*, u.username, u.first_name, u.last_name
        FROM access_requests r
        JOIN users u ON u.id = r.user_id
        WHERE r.status = 'pending'
        ORDER BY r.created_at ASC
        """
    )
    return [dict(row) for row in rows]


async def get_request(db: Database, request_id: int) -> dict | None:
    row = await db.fetchone(
        """
        SELECT r.*, u.username, u.first_name, u.last_name
        FROM access_requests r
        JOIN users u ON u.id = r.user_id
        WHERE r.id = ?
        """,
        request_id,
    )
    return dict(row) if row else None


async def resolve_request(
    db: Database, request_id: int, status: str, actor_id: int, note: str | None
) -> None:
    await db.execute(
        """
        UPDATE access_requests
        SET status = ?, resolved_at = ?, resolved_by = ?, owner_note = ?
        WHERE id = ?
        """,
        status,
        utcnow_iso(),
        actor_id,
        note,
        request_id,
    )
