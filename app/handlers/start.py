from __future__ import annotations

from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from app.keyboards.user import main_menu
from app.permissions.definitions import Role
from app.services.content import START_TEXT
from app.services.permissions import resolve_permissions
from app.services.sections import ensure_default_sections


router = Router()


@router.message(CommandStart())
async def handle_start(message: Message, db_user: dict | None = None, db=None) -> None:
    if db_user is None:
        return await message.answer("❌ Error: User context not available. Please try again.")
    
    await ensure_default_sections(db)
    role = Role(db_user["role"])
    permissions = await resolve_permissions(db, db_user["id"], role)
    await message.answer(START_TEXT, reply_markup=main_menu(role, permissions))
