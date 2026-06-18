from __future__ import annotations

from app.database.db import Database
from app.utils.time import utcnow_iso

REQUEST_TYPE_LABELS = {
    "access": "заявка",
    "premium": "Premium-доступ",
    "open_dm": "открытие ЛС",
}


def request_type_label(request_type: str | None) -> str:
    return REQUEST_TYPE_LABELS.get(request_type or "", request_type or "заявка")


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


async def get_pending_request_for_user(db: Database, user_id: int) -> dict | None:
    row = await db.fetchone(
        """
        SELECT id, user_id, request_type, created_at
        FROM access_requests
        WHERE user_id = ? AND status = 'pending'
        ORDER BY created_at ASC
        LIMIT 1
        """,
        user_id,
    )
    return dict(row) if row else None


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


async def list_requests(
    db: Database, status: str | None = None, limit: int = 50
) -> list[dict]:
    if status:
        rows = await db.fetchall(
            """
            SELECT r.*, u.username, u.first_name, u.last_name
            FROM access_requests r
            JOIN users u ON u.id = r.user_id
            WHERE r.status = ?
            ORDER BY r.created_at DESC
            LIMIT ?
            """,
            status,
            limit,
        )
    else:
        rows = await db.fetchall(
            """
            SELECT r.*, u.username, u.first_name, u.last_name
            FROM access_requests r
            JOIN users u ON u.id = r.user_id
            ORDER BY r.created_at DESC
            LIMIT ?
            """,
            limit,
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
