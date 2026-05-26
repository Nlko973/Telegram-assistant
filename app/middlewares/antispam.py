from __future__ import annotations

import time
from collections import deque

from aiogram import BaseMiddleware
from aiogram.types import Message, TelegramObject


class RateLimitMiddleware(BaseMiddleware):
    def __init__(self, max_messages: int, per_seconds: int) -> None:
        super().__init__()
        self._max_messages = max_messages
        self._per_seconds = per_seconds
        self._buckets: dict[int, deque[float]] = {}

    async def __call__(self, handler, event: TelegramObject, data: dict) -> object:
        if not isinstance(event, Message) or event.from_user is None:
            return await handler(event, data)

        user_id = event.from_user.id
        db_user = data.get("db_user")
        if db_user and db_user.get("role") == "owner":
            return await handler(event, data)
        now = time.monotonic()
        bucket = self._buckets.setdefault(user_id, deque())
        while bucket and now - bucket[0] > self._per_seconds:
            bucket.popleft()

        if len(bucket) >= self._max_messages:
            await event.answer(
                "Слишком часто. Пожалуйста, подождите пару секунд и попробуйте снова."
            )
            return None

        bucket.append(now)
        return await handler(event, data)
