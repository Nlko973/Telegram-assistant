from __future__ import annotations

import html
from pathlib import Path

from aiogram import F, Router
from aiogram.filters import BaseFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import FSInputFile, InputMediaPhoto
from aiogram.types import CallbackQuery, Message
from aiogram.types import ReplyKeyboardRemove

from app.keyboards.admin import request_actions
from app.keyboards.user import (
    BTN_CONTACTS,
    BTN_INFO,
    BTN_MUSIC,
    BTN_OPEN_DM,
    BTN_PREMIUM,
    BTN_REQUEST,
    BTN_SECTIONS,
    BTN_WRITE_OWNER,
    main_menu,
    sections_keyboard,
)
from app.permissions.definitions import Permission, Role
from app.relay.relay import relay_user_message
from app.services.permissions import resolve_permissions, user_has_permission
from app.services.requests import (
    create_request,
    get_pending_request_for_user,
    request_type_label,
)
from app.services.sections import (
    can_role_access_section,
    get_section,
    list_section_images,
    list_sections,
)
from app.services.settings import get_setting
from app.services.users import get_user
from app.states.user import UserStates
from app.utils.telegram import linked_user_name_with_id, user_tg_link


router = Router()
SECTION_CAPTION_LIMIT = 1024

async def get_updated_menu(db, user_id: int):
    user = await get_user(db, user_id)
    role = Role(user["role"])
    permissions = set(await resolve_permissions(db, user_id, role))
    return main_menu(role, permissions), role, permissions

class NonOwnerFilter(BaseFilter):
    async def __call__(self, message: Message, db_user: dict | None = None) -> bool:
        if not db_user:
            return False
        return Role(db_user["role"]) != Role.OWNER


def _pending_request_text(pending: dict) -> str:
    label = request_type_label(pending.get("request_type"))
    return (
        f"У вас уже есть активная заявка #{pending['id']} ({label}). "
        "Дождитесь рассмотрения."
    )


@router.message(F.text == BTN_INFO)
async def handle_info(message: Message, db_user: dict, db) -> None:
    reply_markup, role, permissions = await get_updated_menu(db, db_user["id"])
    if Permission.CAN_VIEW_FULL_INFO in permissions:
        text = await get_setting(db, "full_info")
        await message.answer(text or "Информация пока не заполнена.", reply_markup=reply_markup)
    elif Permission.CAN_VIEW_BASIC_INFO in permissions or role == Role.GUEST:
        text = await get_setting(db, "basic_info")
        await message.answer(text or "Базовая информация пока не заполнена.", reply_markup=reply_markup)
    else:
        await message.answer("Информация недоступна для вашей роли.", reply_markup=reply_markup)


@router.message(F.text == BTN_CONTACTS)
async def handle_contacts(message: Message, db_user: dict, db) -> None:
    reply_markup, role, permissions = await get_updated_menu(db, db_user["id"])
    if Permission.CAN_VIEW_FULL_CONTACTS in permissions:
        text = await get_setting(db, "full_contacts")
        await message.answer(text or "Контакты пока не заполнены.", reply_markup=reply_markup)
    elif Permission.CAN_VIEW_BASIC_CONTACTS in permissions:
        text = await get_setting(db, "basic_contacts")
        await message.answer(text or "Базовые контакты пока не заполнены.", reply_markup=reply_markup)
    else:
        await message.answer("Контакты недоступны для вашей роли.", reply_markup=reply_markup)


@router.message(F.text == BTN_MUSIC)
async def handle_music(message: Message, db_user: dict, db) -> None:
    reply_markup, role, permissions = await get_updated_menu(db, db_user["id"])
    if Permission.CAN_VIEW_MUSIC in permissions:
        text = await get_setting(db, "music_info")
        await message.answer(text or "Музыка пока не заполнена.", reply_markup=reply_markup)
    else:
        await message.answer("Музыка недоступна для вашей роли.", reply_markup=reply_markup)


@router.message(F.text == BTN_SECTIONS)
async def handle_sections(message: Message, db_user: dict, db) -> None:
    reply_markup, role, permissions = await get_updated_menu(
        db,
        db_user["id"]
    )

    sections = [
        section
        for section in await list_sections(db)
        if can_role_access_section(role, section)
    ]

    if not sections:
        await message.answer(
            "Доступных разделов пока нет.",
            reply_markup=reply_markup
        )
        return

    await message.answer(
        "&gt;^&lt;",
        reply_markup=reply_markup
    )

    await message.answer(
        "Доступные разделы:",
        reply_markup=sections_keyboard(sections)
    )



@router.callback_query(F.data.startswith("u_section:"))
async def handle_section_open(callback: CallbackQuery, db_user: dict, db) -> None:
    _, section_id = callback.data.split(":")
    section = await get_section(db, int(section_id))
    if not section or not section["is_active"]:
        await callback.answer("Раздел недоступен.", show_alert=True)
        return

    reply_markup, role, permissions = await get_updated_menu(db, db_user["id"])
    if not can_role_access_section(role, section):
        await callback.answer("Раздел недоступен для вашей роли.", show_alert=True)
        return

    text = f"<b>{section['title']}</b>\n———————————————————————\n{section['content']}"
    images = await list_section_images(db, section["id"])
    existing_images = [
        image for image in images if image.get("file_path") and Path(image["file_path"]).is_file()
    ]
    if not existing_images:
        await callback.message.answer(text, reply_markup=reply_markup)
    elif len(existing_images) == 1:
        await callback.message.answer_photo(
            FSInputFile(existing_images[0]["file_path"]),
            caption=text if len(text) <= SECTION_CAPTION_LIMIT else None,
            reply_markup=reply_markup if len(text) <= SECTION_CAPTION_LIMIT else None,
        )
        if len(text) > SECTION_CAPTION_LIMIT:
            await callback.message.answer(text, reply_markup=reply_markup)
    else:
        use_caption = len(text) <= SECTION_CAPTION_LIMIT
        media = []
        for index, image in enumerate(existing_images[:10]):
            media.append(
                InputMediaPhoto(
                    media=FSInputFile(image["file_path"]),
                    caption=text if use_caption and index == 0 else None,
                )
            )
        await callback.message.answer_media_group(media)
        if not use_caption:
            await callback.message.answer(text, reply_markup=reply_markup)
    await callback.answer()


@router.message(F.text == BTN_REQUEST)
async def handle_request(message: Message, state: FSMContext, db_user: dict, db) -> None:
    reply_markup, role, permissions = await get_updated_menu(db, db_user["id"])
    pending = await get_pending_request_for_user(db, db_user["id"])
    if pending:
        await message.answer(_pending_request_text(pending), reply_markup=reply_markup)
        return
    await state.set_state(UserStates.waiting_request_text)
    await state.update_data(request_type="access")
    await message.answer("Опишите вашу заявку и цель обращения одним сообщением. Для отмены напишите: Отмена.", reply_markup=reply_markup)


@router.message(F.text == BTN_PREMIUM)
async def handle_premium_request(
    message: Message, state: FSMContext, db_user: dict, db
) -> None:
    reply_markup, role, permissions = await get_updated_menu(db, db_user["id"])
    pending = await get_pending_request_for_user(db, db_user["id"])
    if pending:
        await message.answer(_pending_request_text(pending), reply_markup=reply_markup)
        return
    await state.set_state(UserStates.waiting_request_text)
    await state.update_data(request_type="premium")
    await message.answer("Кратко опишите, зачем вам Premium-доступ. Для отмены напишите: Отмена.", reply_markup=reply_markup)


@router.message(F.text == BTN_OPEN_DM)
async def handle_open_dm_request(
    message: Message, state: FSMContext, db_user: dict, db
) -> None:
    reply_markup, role, permissions = await get_updated_menu(db, db_user["id"])
    pending = await get_pending_request_for_user(db, db_user["id"])
    if pending:
        await message.answer(_pending_request_text(pending), reply_markup=reply_markup)
        return
    await state.set_state(UserStates.waiting_request_text)
    await state.update_data(request_type="open_dm")
    await message.answer("Укажите причину запроса открытия ЛС владельца. Для отмены напишите: Отмена.", reply_markup=reply_markup)


@router.message(UserStates.waiting_request_text)
async def handle_request_text(
    message: Message, state: FSMContext, db_user: dict, db, bot, config
) -> None:
    reply_markup, role, permissions = await get_updated_menu(db, db_user["id"])
    data = await state.get_data()
    request_type = data.get("request_type", "access")
    if not message.text:
        await message.answer("Нужен текст заявки.", reply_markup=reply_markup)
        return
    pending = await get_pending_request_for_user(db, db_user["id"])
    if pending:
        await state.clear()
        await message.answer(_pending_request_text(pending), reply_markup=reply_markup)
        return
    request_id = await create_request(db, db_user["id"], request_type, message.text)
    await state.clear()
    await message.answer("Заявка отправлена. Ожидайте ответа владельца.", reply_markup=reply_markup)
    await bot.send_message(
        config.owner_id,
        f"Новая заявка #{request_id}\n"
        f"Пользователь: {linked_user_name_with_id(db_user)}\n"
        f"Ссылка: {html.escape(user_tg_link(db_user))}\n"
        f"Тип: {html.escape(request_type_label(request_type))}\n"
        f"Сообщение: {html.escape(message.text)}",
        reply_markup=request_actions(request_id),
    )


@router.message(F.text == BTN_WRITE_OWNER)
async def handle_write_owner(message: Message, state: FSMContext, db_user: dict, db) -> None:
    reply_markup, role, permissions = await get_updated_menu(db, db_user["id"])
    can_write = await user_has_permission(
        db, db_user["id"], role, Permission.CAN_WRITE_MESSAGES
    )
    if not can_write:
        await message.answer("Для вашей роли отправка сообщений недоступна.", reply_markup=reply_markup)
        return

    await state.set_state(UserStates.waiting_message)
    await message.answer("Напишите сообщение владельцу следующим сообщением. Для отмены напишите: Отмена.", reply_markup=reply_markup)


@router.message(UserStates.waiting_message)
async def handle_user_message(
    message: Message,
    state: FSMContext,
    bot,
    db_user: dict,
    db,
    config,
) -> None:
    user = await get_user(db, db_user["id"])
    reply_markup, role, permissions = await get_updated_menu(db, db_user["id"])
    if not user:
        await message.answer("Не удалось определить пользователя.", reply_markup=reply_markup)
        await state.clear()
        return

    can_write = await user_has_permission(
        db, user["id"], role, Permission.CAN_WRITE_MESSAGES
    )
    if not can_write:
        await message.answer("Отправка сообщений недоступна.", reply_markup=reply_markup)
        await state.clear()
        return

    if role == Role.GUEST and user["guest_messages_sent"] >= 3:
        text = await get_setting(db, "guest_limit_reached")
        await message.answer(text or "Лимит сообщений гостя исчерпан.", reply_markup=reply_markup)
        await state.clear()
        return

    if message.content_type != "text" and Permission.CAN_SEND_MEDIA not in permissions:
        await message.answer("Для вашей роли доступна только отправка текста.", reply_markup=reply_markup)
        await state.clear()
        return

    await relay_user_message(
        bot=bot,
        db=db,
        owner_id=config.owner_id,
        message=message,
        user_id=user["id"],
        record_guest=role == Role.GUEST,
    )
    await state.clear()
    await message.answer("Сообщение доставлено владельцу.", reply_markup=reply_markup)


@router.message(NonOwnerFilter())
async def handle_fallback(message: Message, db_user: dict, db) -> None:
    reply_markup, role, permissions = await get_updated_menu(db, db_user["id"])
    await message.answer(
        "Выберите действие в меню ниже.",
        reply_markup=reply_markup,
    )
