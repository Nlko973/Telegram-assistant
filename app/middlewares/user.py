from __future__ import annotations

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from app.database.db import Database
from app.services.users import ensure_user


class UserMiddleware(BaseMiddleware):
    def __init__(self, owner_id: int) -> None:
        super().__init__()
        self._owner_id = owner_id

    async def __call__(self, handler, event: TelegramObject, data: dict) -> object:
        telegram_user = getattr(event, "from_user", None)
        
        if telegram_user is not None:
            db: Database = data["db"]
            db_user = await ensure_user(db, telegram_user, self._owner_id)
            data["db_user"] = db_user
        else:
            data["db_user"] = None
        
        return await handler(event, data)
