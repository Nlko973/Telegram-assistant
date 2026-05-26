from __future__ import annotations

import logging
from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from app.keyboards.user import main_menu
from app.permissions.definitions import Role
from app.services.permissions import resolve_permissions
from app.services.sections import ensure_default_sections
from app.services.settings import get_setting


logger = logging.getLogger(__name__)
router = Router()


@router.message(CommandStart())
async def handle_start(message: Message, db_user: dict, db) -> None:
    # Defensive check for middleware injection issues
    if not db_user:
        logger = logging.getLogger(__name__)
        logger.error(f"handle_start: db_user is {db_user}, unable to process")
        await message.answer("❌ Ошибка: Не удалось определить пользователя. Попробуйте позже.")
        return
    
    try:
        await ensure_default_sections(db)
        role = Role(db_user["role"])
        permissions = await resolve_permissions(db, db_user["id"], role)
        start_text = await get_setting(db, "start_text")
        await message.answer(start_text or "", reply_markup=main_menu(role, permissions))
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"handle_start error: {e}", exc_info=True)
        await message.answer("❌ Ошибка при обработке команды. Попробуйте позже.")
