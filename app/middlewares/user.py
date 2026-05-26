from __future__ import annotations

import logging
from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from app.database.db import Database
from app.services.users import ensure_user

logger = logging.getLogger(__name__)


class UserMiddleware(BaseMiddleware):
    def __init__(self, owner_id: int) -> None:
        super().__init__()
        self._owner_id = owner_id

    async def __call__(self, handler, event: TelegramObject, data: dict) -> object:
        telegram_user = getattr(event, "from_user", None)
        logger.debug(f"UserMiddleware called. from_user: {telegram_user}, event type: {type(event).__name__}")
        
        try:
            if telegram_user is not None:
                db: Database = data.get("db")
                if db is None:
                    logger.error("DbMiddleware did not inject 'db' - db is None in data dict")
                    logger.debug(f"Data dict keys: {list(data.keys())}")
                    data["db_user"] = None
                else:
                    db_user = await ensure_user(db, telegram_user, self._owner_id)
                    logger.debug(f"ensure_user returned: {db_user}")
                    if not db_user:
                        logger.error(f"ensure_user returned empty dict for user {telegram_user.id}")
                    data["db_user"] = db_user
                    logger.debug(f"UserMiddleware: injected db_user for user {telegram_user.id}: {db_user}")
            else:
                logger.debug(f"UserMiddleware: event has no from_user attribute, event type: {type(event).__name__}")
                data["db_user"] = None
        except Exception as e:
            logger.error(f"UserMiddleware error: {e}", exc_info=True)
            data["db_user"] = None
        
        return await handler(event, data)
