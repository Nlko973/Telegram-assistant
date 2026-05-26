from __future__ import annotations

import logging
from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update

from app.database.db import Database
from app.services.users import ensure_user

logger = logging.getLogger(__name__)


class UserMiddleware(BaseMiddleware):
    def __init__(self, owner_id: int) -> None:
        super().__init__()
        self._owner_id = owner_id

    async def __call__(self, handler, event: TelegramObject, data: dict) -> object:
        # Extract from_user from different event types
        telegram_user = None
        
        # Direct attribute (Message, CallbackQuery, etc.)
        if hasattr(event, "from_user"):
            telegram_user = event.from_user
        
        # Nested in Update object
        elif isinstance(event, Update):
            if event.message and event.message.from_user:
                telegram_user = event.message.from_user
            elif event.callback_query and event.callback_query.from_user:
                telegram_user = event.callback_query.from_user
            elif event.inline_query and event.inline_query.from_user:
                telegram_user = event.inline_query.from_user
            elif event.chosen_inline_result and event.chosen_inline_result.from_user:
                telegram_user = event.chosen_inline_result.from_user
        
        try:
            if telegram_user is not None:
                db: Database = data.get("db")
                if db is None:
                    logger.error("[UserMiddleware] db is None - DbMiddleware failed to inject")
                    data["db_user"] = None
                else:
                    db_user = await ensure_user(db, telegram_user, self._owner_id)
                    
                    if not db_user or not db_user.get("id"):
                        logger.error(f"[UserMiddleware] ensure_user returned invalid result: {db_user}")
                    
                    data["db_user"] = db_user
            else:
                data["db_user"] = None
        except Exception as e:
            logger.error(f"[UserMiddleware] Exception: {type(e).__name__}: {e}", exc_info=True)
            data["db_user"] = None
        
        return await handler(event, data)
