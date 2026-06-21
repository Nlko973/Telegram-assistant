from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import BaseFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from app.permissions.definitions import Role
from app.relay.relay import relay_owner_message
from app.services.messages import get_link_by_owner_message
from app.services.users import reset_guest_messages
from app.states.admin import AdminStates


router = Router()


class OwnerFilter(BaseFilter):
    async def __call__(self, message: Message, db_user: dict | None = None) -> bool:
        if not db_user:
            return False
        return Role(db_user["role"]) == Role.OWNER


@router.message(F.from_user, OwnerFilter())
async def handle_owner_replies(
    message: Message, state: FSMContext, db_user: dict, db
) -> None:
    if await state.get_state() == AdminStates.waiting_reply_message:
        data = await state.get_data()
        target_user_id = data.get("target_user_id")
        if target_user_id:
            await relay_owner_message(message.bot, db, message, target_user_id)
            await message.answer("Сообщение отправлено пользователю.")
        else:
            await message.answer("Не удалось определить адресата.")
        await state.clear()
        return

    if message.reply_to_message:
        link = await get_link_by_owner_message(
            db, message.reply_to_message.message_id
        )
        if link:
            await relay_owner_message(message.bot, db, message, link["user_id"])
            await reset_guest_messages(db, link["user_id"])
            await message.answer("Ответ отправлен пользователю.")
