from __future__ import annotations

import html

from aiogram import Bot
from aiogram.types import Message

from app.database.db import Database
from app.services.conversations import touch_conversation
from app.services.messages import link_owner_message, record_message
from app.services.users import increment_message_count, increment_guest_messages


def _user_title(user: dict, fallback_id: int) -> str:
    full_name = " ".join(
        part for part in (user.get("first_name"), user.get("last_name")) if part
    )
    username = user.get("username")
    title = full_name or (f"@{username}" if username else f"ID {fallback_id}")
    details = [f"ID: <code>{fallback_id}</code>"]
    if username:
        details.append(f"@{html.escape(username)}")
    return f"Сообщение от <b>{html.escape(title)}</b>\n" + " · ".join(details)


async def relay_user_message(
    bot: Bot,
    db: Database,
    owner_id: int,
    message: Message,
    user_id: int,
    record_guest: bool,
) -> Message:
    user_row = await db.fetchone("SELECT username, first_name, last_name FROM users WHERE id = ?", user_id)
    await bot.send_message(
        owner_id,
        _user_title(dict(user_row) if user_row else {}, user_id),
    )
    owner_message = await bot.copy_message(
        chat_id=owner_id,
        from_chat_id=message.chat.id,
        message_id=message.message_id,
    )
    await link_owner_message(db, owner_message.message_id, user_id, message.message_id)
    await record_message(
        db=db,
        user_id=user_id,
        direction="user_to_owner",
        message_type=message.content_type,
        telegram_message_id=message.message_id,
        owner_message_id=owner_message.message_id,
        content=message.text or message.caption,
    )
    await increment_message_count(db, user_id)
    await touch_conversation(db, user_id)
    if record_guest:
        await increment_guest_messages(db, user_id)
    return owner_message


async def relay_owner_message(
    bot: Bot,
    db: Database,
    message: Message,
    user_id: int,
) -> Message:
    user_message = await bot.copy_message(
        chat_id=user_id,
        from_chat_id=message.chat.id,
        message_id=message.message_id,
    )
    await record_message(
        db=db,
        user_id=user_id,
        direction="owner_to_user",
        message_type=message.content_type,
        telegram_message_id=user_message.message_id,
        owner_message_id=message.message_id,
        content=message.text or message.caption,
    )
    await touch_conversation(db, user_id)
    return user_message
