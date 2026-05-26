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
        logger.debug(f"ensure_user: user_id={user_id}, owner_id={owner_id}, role={role}")

        # Try to fetch existing user
        row = await db.fetchone("SELECT * FROM users WHERE id = ?", user_id)
        
        if row is None:
            # New user - insert
            logger.info(f"New user {user_id}: inserting with role {role}")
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
                logger.debug(f"Inserted user {user_id}")
            except Exception as e:
                logger.error(f"Failed to insert user {user_id}: {e}", exc_info=True)
                raise
        else:
            # Existing user - update
            current_role = row["role"]
            # If this is the owner, ensure they have owner role
            if user_id == owner_id and current_role != Role.OWNER.value:
                logger.info(f"User {user_id} is owner: upgrading role from {current_role} to {Role.OWNER.value}")
                current_role = Role.OWNER.value
            
            logger.debug(f"Updating user {user_id} with role {current_role}")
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
                logger.debug(f"Updated user {user_id}")
            except Exception as e:
                logger.error(f"Failed to update user {user_id}: {e}", exc_info=True)
                raise

        # Fetch the user record (with small delay to ensure write is visible)
        await asyncio.sleep(0.01)
        row = await db.fetchone("SELECT * FROM users WHERE id = ?", user_id)
        
        if row is None:
            logger.error(f"User {user_id} not found after insert/update!")
            return {}
        
        result = dict(row)
        logger.info(f"ensure_user success for {user_id}: {result}")
        return result
        
    except Exception as e:
        logger.error(f"ensure_user failed for user {user.id}: {e}", exc_info=True)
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
