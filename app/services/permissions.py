from __future__ import annotations

from app.database.db import Database
from app.permissions.definitions import Permission, Role, ROLE_DEFAULT_PERMISSIONS
from app.utils.time import utcnow_iso


def role_has_permission(role: Role, permission: Permission) -> bool:
    return permission in ROLE_DEFAULT_PERMISSIONS.get(role, set())


async def user_has_permission(
    db: Database, user_id: int, role: Role, permission: Permission
) -> bool:
    if role == Role.BLOCKED:
        return False

    row = await db.fetchone(
        "SELECT granted FROM permissions WHERE user_id = ? AND permission = ?",
        user_id,
        permission.value,
    )
    if row is not None:
        return bool(row["granted"])

    return role_has_permission(role, permission)


async def grant_permission(db: Database, user_id: int, permission: Permission) -> None:
    await db.execute(
        """
        INSERT INTO permissions (user_id, permission, granted, granted_at)
        VALUES (?, ?, 1, ?)
        ON CONFLICT(user_id, permission) DO UPDATE SET
            granted = 1,
            granted_at = excluded.granted_at
        """,
        user_id,
        permission.value,
        utcnow_iso(),
    )


async def revoke_permission(db: Database, user_id: int, permission: Permission) -> None:
    await db.execute(
        """
        INSERT INTO permissions (user_id, permission, granted, granted_at)
        VALUES (?, ?, 0, ?)
        ON CONFLICT(user_id, permission) DO UPDATE SET
            granted = 0,
            granted_at = excluded.granted_at
        """,
        user_id,
        permission.value,
        utcnow_iso(),
    )


async def resolve_permissions(db: Database, user_id: int, role: Role) -> set[Permission]:
    result: set[Permission] = set()
    for permission in Permission:
        if await user_has_permission(db, user_id, role, permission):
            result.add(permission)
    return result
