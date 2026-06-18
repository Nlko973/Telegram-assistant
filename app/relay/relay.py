from __future__ import annotations

import html

from aiogram import Bot
from aiogram.types import Message

from app.database.db import Database
from app.services.conversations import touch_conversation
from app.services.messages import link_owner_message, record_message
from app.services.users import increment_message_count, increment_guest_messages
from app.utils.telegram import linked_user_name_with_id, user_tg_link

TEXT_SEPARATOR = "———————————————————————"


def _user_title(user: dict, fallback_id: int) -> str:
    return (
        "Сообщение от\n"
        f"Пользователь: {linked_user_name_with_id(user, fallback_id)}\n"
        f"Ссылка: {html.escape(user_tg_link(user, fallback_id))}"
    )


def _owner_text(user: dict, fallback_id: int, text: str | None) -> str:
    return f"{_user_title(user, fallback_id)}\n{TEXT_SEPARATOR}\n{html.escape(text or '')}"


async def relay_user_message(
    bot: Bot,
    db: Database,
    owner_id: int,
    message: Message,
    user_id: int,
    record_guest: bool,
) -> Message:
    user_row = await db.fetchone(
        "SELECT id, username, first_name, last_name FROM users WHERE id = ?", user_id
    )
    user = dict(user_row) if user_row else {}
    if message.text:
        owner_message = await bot.send_message(
            owner_id,
            _owner_text(user, user_id, message.text),
        )
    else:
        owner_message = await bot.copy_message(
            chat_id=owner_id,
            from_chat_id=message.chat.id,
            message_id=message.message_id,
            caption=_owner_text(user, user_id, message.caption)
            if message.caption
            else None,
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
