from __future__ import annotations

from aiogram import BaseMiddleware
from aiogram.types import Message, TelegramObject

from app.services.users import is_banned


class BanMiddleware(BaseMiddleware):
    async def __call__(self, handler, event: TelegramObject, data: dict) -> object:
        if isinstance(event, Message):
            db = data.get("db")
            user = data.get("db_user")
            if user and user.get("role") == "blocked":
                return None
            if db and user and await is_banned(db, user["id"]):
                return None
        return await handler(event, data)
