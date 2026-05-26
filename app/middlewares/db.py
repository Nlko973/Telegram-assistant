from __future__ import annotations

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from app.database.db import Database


class DbMiddleware(BaseMiddleware):
    def __init__(self, db: Database) -> None:
        super().__init__()
        self._db = db

    async def __call__(self, handler, event: TelegramObject, data: dict) -> object:
        data["db"] = self._db
        return await handler(event, data)
