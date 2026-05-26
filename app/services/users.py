from __future__ import annotations

import logging
import asyncio
from aiogram.types import User

from app.database.db import Database
from app.permissions.definitions import Role
from app.utils.time import utcnow_iso

logger = logging.getLogger(__name__)


async def ensure_user(db: Database, user: User, owner_id: int) -> dict:
    """Ensure user exists in database, creating if needed."""
    try:
        now = utcnow_iso()
        user_id = user.id
        
        # Determine role
        role = Role.OWNER.value if user_id == owner_id else Role.GUEST.value
        logger.warning(f"[ensure_user] START: user_id={user_id}, owner_id={owner_id}, role={role}")

        # Try to fetch existing user
        row = await db.fetchone("SELECT * FROM users WHERE id = ?", user_id)
        logger.warning(f"[ensure_user] Initial SELECT returned: {row}")
        
        if row is None:
            # New user - insert
            logger.warning(f"[ensure_user] NEW USER: inserting {user_id} with role {role}")
            try:
                await db.execute(
                    """
                    INSERT INTO users (id, username, first_name, last_name, role, created_at, last_active_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    user_id,
                    user.username,
                    user.first_name,
                    user.last_name,
                    role,
                    now,
                    now,
                )
                logger.warning(f"[ensure_user] INSERT completed for {user_id}")
            except Exception as e:
                logger.error(f"[ensure_user] INSERT FAILED for {user_id}: {e}", exc_info=True)
                raise
        else:
            # Existing user - update
            current_role = row["role"]
            logger.warning(f"[ensure_user] EXISTING USER {user_id}: current_role={current_role}")
            # If this is the owner, ensure they have owner role
            if user_id == owner_id and current_role != Role.OWNER.value:
                logger.warning(f"[ensure_user] OWNER UPGRADE: {user_id} from {current_role} to {Role.OWNER.value}")
                current_role = Role.OWNER.value
            
            try:
                await db.execute(
                    """
                    UPDATE users
                    SET username = ?, first_name = ?, last_name = ?, role = ?, last_active_at = ?
                    WHERE id = ?
                    """,
                    user.username,
                    user.first_name,
                    user.last_name,
                    current_role,
                    now,
                    user_id,
                )
                logger.warning(f"[ensure_user] UPDATE completed for {user_id}")
            except Exception as e:
                logger.error(f"[ensure_user] UPDATE FAILED for {user_id}: {e}", exc_info=True)
                raise

        # Fetch the user record (with small delay to ensure write is visible)
        await asyncio.sleep(0.01)
        row = await db.fetchone("SELECT * FROM users WHERE id = ?", user_id)
        logger.warning(f"[ensure_user] Final SELECT result: {row}")
        
        if row is None:
            logger.error(f"[ensure_user] CRITICAL: User {user_id} not found after insert/update!")
            return {}
        
        result = dict(row)
        logger.warning(f"[ensure_user] SUCCESS: returning {result}")
        return result
        
    except Exception as e:
        logger.error(f"[ensure_user] EXCEPTION for user {user.id}: {type(e).__name__}: {e}", exc_info=True)
        return {}


async def get_user(db: Database, user_id: int) -> dict | None:
    row = await db.fetchone("SELECT * FROM users WHERE id = ?", user_id)
    return dict(row) if row else None


async def set_role(db: Database, user_id: int, role: Role) -> None:
    await db.execute(
        "UPDATE users SET role = ? WHERE id = ?", role.value, user_id
    )


async def increment_message_count(db: Database, user_id: int) -> None:
    await db.execute(
        "UPDATE users SET message_count = message_count + 1 WHERE id = ?", user_id
    )


async def increment_guest_messages(db: Database, user_id: int) -> None:
    await db.execute(
        """
        UPDATE users
        SET guest_messages_sent = guest_messages_sent + 1
        WHERE id = ?
        """,
        user_id,
    )


async def reset_guest_messages(db: Database, user_id: int) -> None:
    await db.execute(
        "UPDATE users SET guest_messages_sent = 0 WHERE id = ?", user_id
    )


async def is_banned(db: Database, user_id: int) -> bool:
    row = await db.fetchone("SELECT 1 FROM bans WHERE user_id = ?", user_id)
    return row is not None


async def ban_user(db: Database, user_id: int, actor_id: int, reason: str | None) -> None:
    await db.execute(
        """
        INSERT INTO bans (user_id, reason, banned_at, banned_by)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            reason = excluded.reason,
            banned_at = excluded.banned_at,
            banned_by = excluded.banned_by
        """,
        user_id,
        reason,
        utcnow_iso(),
        actor_id,
    )
    await set_role(db, user_id, Role.BLOCKED)


async def unban_user(db: Database, user_id: int) -> None:
    await db.execute("DELETE FROM bans WHERE user_id = ?", user_id)


async def update_last_active(db: Database, user_id: int) -> None:
    await db.execute(
        "UPDATE users SET last_active_at = ? WHERE id = ?",
        utcnow_iso(),
        user_id,
    )
