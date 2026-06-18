from __future__ import annotations

import html

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from app.keyboards.admin import (
    admin_menu,
    request_actions,
    section_edit_menu,
    sections_admin_menu,
    user_actions,
)
from app.permissions.definitions import Role
from app.services.audit import list_recent_actions, log_action
from app.services.conversations import list_conversations, set_status
from app.services.messages import export_user_messages, list_messages_global, list_user_messages
from app.services.requests import (
    get_request,
    list_pending_requests,
    request_type_label,
    resolve_request,
)
from app.services.sections import (
    add_section,
    ensure_default_sections,
    get_section,
    list_sections,
    toggle_section,
    update_section,
)
from app.services.users import (
    ban_user,
    get_user,
    reset_guest_messages,
    set_role,
    unban_user,
)
from app.states.admin import AdminStates
from app.utils.telegram import linked_user_name_with_id, user_tg_link


router = Router()


def _is_owner(db_user: dict | None) -> bool:
    if not db_user:
        return False
    role = db_user.get("role")
    if not role:
        return False
    try:
        return Role(role) == Role.OWNER
    except ValueError:
        return False


@router.message(F.text.in_({"отмена", "Отмена"}))
async def handle_admin_cancel(message: Message, state: FSMContext) -> None:
    if await state.get_state():
        await state.clear()
        await message.answer("Действие отменено.")
    else:
        await message.answer("Нет активного действия для отмены.")


@router.message(Command("admin"))
async def handle_admin(message: Message, db_user: dict) -> None:
    if not _is_owner(db_user):
        await message.answer("Доступ запрещен.")
        return
    await message.answer("Панель владельца:", reply_markup=admin_menu())


@router.message(Command("history"))
async def handle_history(message: Message, db_user: dict, db) -> None:
    if not _is_owner(db_user):
        await message.answer("Доступ запрещен.")
        return

    parts = (message.text or "").split()
    if len(parts) < 2:
        await message.answer("Использование: /history <user_id> [limit]")
        return
    try:
        user_id = int(parts[1])
        limit = int(parts[2]) if len(parts) > 2 else 10
    except ValueError:
        await message.answer("Нужен числовой user_id и limit.")
        return

    messages = await list_user_messages(db, user_id, limit)
    if not messages:
        await message.answer("История пуста.")
        return

    lines = []
    for item in messages:
        direction = "→" if item["direction"] == "user_to_owner" else "←"
        snippet = (item["content"] or "").strip()
        lines.append(f"{item['created_at']} {direction} {snippet[:80]}")
    await message.answer("<b>История сообщений</b>\n" + "\n".join(lines))


@router.message(Command("search"))
async def handle_search(message: Message, db_user: dict, db) -> None:
    if not _is_owner(db_user):
        await message.answer("Доступ запрещен.")
        return

    query = (message.text or "").replace("/search", "", 1).strip()
    if not query:
        await message.answer("Использование: /search <текст>")
        return

    messages = await list_messages_global(db, 20, query)
    if not messages:
        await message.answer("Совпадений не найдено.")
        return

    lines = []
    for item in messages:
        snippet = (item["content"] or "").strip()
        lines.append(f"{item['created_at']} | {item['user_id']} | {snippet[:60]}")
    await message.answer("<b>Результаты поиска</b>\n" + "\n".join(lines))


@router.message(Command("dialogs"))
async def handle_dialogs(message: Message, db_user: dict, db) -> None:
    if not _is_owner(db_user):
        await message.answer("Доступ запрещен.")
        return

    parts = (message.text or "").split()
    status = parts[1] if len(parts) > 1 else None
    dialogs = await list_conversations(db, status, 10)
    if not dialogs:
        await message.answer("Диалоги не найдены.")
        return

    lines = []
    for dialog in dialogs:
        username = dialog["username"] or "-"
        lines.append(
            f"{dialog['user_id']} (@{username}) | {dialog['status']} | {dialog['last_message_at']}"
        )
    await message.answer("<b>Диалоги</b>\n" + "\n".join(lines))


@router.message(Command("archive"))
async def handle_archive(message: Message, db_user: dict, db) -> None:
    if not _is_owner(db_user):
        await message.answer("Доступ запрещен.")
        return
    parts = (message.text or "").split()
    if len(parts) < 2:
        await message.answer("Использование: /archive <user_id>")
        return
    try:
        user_id = int(parts[1])
    except ValueError:
        await message.answer("Нужен числовой user_id.")
        return
    await set_status(db, user_id, "archived")
    await log_action(db, db_user["id"], "archive_dialog", user_id, None)
    await message.answer("Диалог архивирован.")


@router.message(Command("unarchive"))
async def handle_unarchive(message: Message, db_user: dict, db) -> None:
    if not _is_owner(db_user):
        await message.answer("Доступ запрещен.")
        return
        return
    parts = (message.text or "").split()
    if len(parts) < 2:
        await message.answer("Использование: /unarchive <user_id>")
        return
    try:
        user_id = int(parts[1])
    except ValueError:
        await message.answer("Нужен числовой user_id.")
        return
    await set_status(db, user_id, "active")
    await log_action(db, db_user["id"], "unarchive_dialog", user_id, None)
    await message.answer("Диалог восстановлен.")


@router.message(Command("export"))
async def handle_export(message: Message, db_user: dict, db, bot) -> None:
    if not _is_owner(db_user):
        await message.answer("Доступ запрещен.")
        return
    parts = (message.text or "").split()
    if len(parts) < 2:
        await message.answer("Использование: /export <user_id>")
        return
    try:
        user_id = int(parts[1])
    except ValueError:
        await message.answer("Нужен числовой user_id.")
        return
    messages = await export_user_messages(db, user_id)
    if not messages:
        await message.answer("История пуста.")
        return

    lines = [
        f"{item['created_at']} | {item['direction']} | {item['content'] or ''}"
        for item in messages
    ]
    content = "\n".join(lines).encode("utf-8")
    file = BufferedInputFile(content, filename=f"dialog_{user_id}.txt")
    await bot.send_document(message.chat.id, file)


@router.callback_query(F.data == "admin:back")
async def handle_admin_back(callback: CallbackQuery, db_user: dict) -> None:
    if not _is_owner(db_user):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return
    await callback.message.answer("Панель владельца:", reply_markup=admin_menu())
    await callback.answer()


@router.callback_query(F.data == "admin:users")
async def handle_admin_users(callback: CallbackQuery, state: FSMContext, db_user: dict) -> None:
    if not _is_owner(db_user):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_user_id)
    await callback.message.answer("Введите Telegram ID пользователя. Для отмены напишите: Отмена.")
    await callback.answer()


@router.message(AdminStates.waiting_user_id)
async def handle_admin_user_id(message: Message, state: FSMContext, db_user: dict, db) -> None:
    if not _is_owner(db_user):
        await message.answer("Доступ запрещен.")
        return

    try:
        if not message.text:
            raise ValueError
        user_id = int(message.text.strip())
    except (ValueError, AttributeError):
        await message.answer("Нужен числовой Telegram ID.")
        return

    user = await get_user(db, user_id)
    if not user:
        await message.answer("Пользователь не найден.")
        await state.clear()
        return

    await state.clear()
    await message.answer(
        f"<b>Пользователь</b> {user['id']}\n"
        f"Username: @{user['username'] or '-'}\n"
        f"Роль: {user['role']}\n"
        f"Сообщений: {user['message_count']}\n"
        f"Guest лимит: {user['guest_messages_sent']}\n"
        f"Последняя активность: {user['last_active_at']}",
        reply_markup=user_actions(user_id),
    )


@router.callback_query(F.data.startswith("user:"))
async def handle_user_action(
    callback: CallbackQuery, state: FSMContext, db_user: dict, db, bot
) -> None:
    if not _is_owner(db_user):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    _, user_id_raw, action = callback.data.split(":")
    user_id = int(user_id_raw)

    if action == "approve":
        await set_role(db, user_id, Role.APPROVED)
        await reset_guest_messages(db, user_id)
        await log_action(db, db_user["id"], "approve_user", user_id, None)
        await callback.message.answer("Пользователь переведен в Approved.")
        await bot.send_message(user_id, "Ваша роль обновлена: Approved.")
    elif action == "premium":
        await set_role(db, user_id, Role.PREMIUM)
        await reset_guest_messages(db, user_id)
        await log_action(db, db_user["id"], "premium_user", user_id, None)
        await callback.message.answer("Пользователь переведен в Premium.")
        await bot.send_message(user_id, "Ваша роль обновлена: Premium.")
    elif action == "ban":
        await ban_user(db, user_id, db_user["id"], "manual")
        await log_action(db, db_user["id"], "ban_user", user_id, None)
        await callback.message.answer("Пользователь забанен.")
        await bot.send_message(user_id, "Ваш доступ заблокирован.")
    elif action == "unban":
        await unban_user(db, user_id)
        await set_role(db, user_id, Role.GUEST)
        await log_action(db, db_user["id"], "unban_user", user_id, None)
        await callback.message.answer("Пользователь разбанен.")
        await bot.send_message(user_id, "Ваш доступ восстановлен. Роль: Guest.")
    elif action == "reset":
        await reset_guest_messages(db, user_id)
        await log_action(db, db_user["id"], "reset_guest_limit", user_id, None)
        await callback.message.answer("Лимит гостя сброшен.")
    elif action == "message":
        await state.set_state(AdminStates.waiting_reply_message)
        await state.update_data(target_user_id=user_id)
        await callback.message.answer("Напишите сообщение пользователю следующим сообщением. Для отмены напишите: Отмена.")

    await callback.answer()


@router.callback_query(F.data == "admin:requests")
async def handle_admin_requests(callback: CallbackQuery, db_user: dict, db) -> None:
    if not _is_owner(db_user):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    requests = await list_pending_requests(db)
    if not requests:
        await callback.message.answer("Нет ожидающих заявок.")
        await callback.answer()
        return

    request = requests[0]
    await callback.message.answer(
        f"<b>Заявка #{request['id']}</b>\n"
        f"Пользователь: {linked_user_name_with_id(request, request['user_id'])}\n"
        f"Ссылка: {html.escape(user_tg_link(request, request['user_id']))}\n"
        f"Тип: {html.escape(request_type_label(request['request_type']))}\n"
        f"Сообщение: {html.escape(request['message'] or '—')}",
        reply_markup=request_actions(request["id"]),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("req:"))
async def handle_request_action(
    callback: CallbackQuery, state: FSMContext, db_user: dict, db, bot
) -> None:
    if not _is_owner(db_user):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    _, request_id_raw, action = callback.data.split(":")
    request_id = int(request_id_raw)
    request = await get_request(db, request_id)
    if not request:
        await callback.answer("Заявка не найдена.", show_alert=True)
        return

    user_id = request["user_id"]

    if action == "approve":
        await set_role(db, user_id, Role.APPROVED)
        await reset_guest_messages(db, user_id)
        await resolve_request(db, request_id, "approved", db_user["id"], None)
        await log_action(db, db_user["id"], "approve_request", user_id, f"{request_id}")
        await callback.message.answer("Заявка одобрена, роль Approved.")
        await bot.send_message(user_id, "Заявка одобрена. Роль: Approved.")
    elif action == "premium":
        await set_role(db, user_id, Role.PREMIUM)
        await reset_guest_messages(db, user_id)
        await resolve_request(db, request_id, "approved", db_user["id"], "premium")
        await log_action(db, db_user["id"], "premium_request", user_id, f"{request_id}")
        await callback.message.answer("Заявка одобрена, роль Premium.")
        await bot.send_message(user_id, "Заявка одобрена. Роль: Premium.")
    elif action == "reject":
        await resolve_request(db, request_id, "rejected", db_user["id"], None)
        await log_action(db, db_user["id"], "reject_request", user_id, f"{request_id}")
        await callback.message.answer("Заявка отклонена.")
        await bot.send_message(user_id, "Заявка отклонена.")
    elif action == "ban":
        await ban_user(db, user_id, db_user["id"], "request")
        await resolve_request(db, request_id, "rejected", db_user["id"], "banned")
        await log_action(db, db_user["id"], "ban_request_user", user_id, f"{request_id}")
        await callback.message.answer("Пользователь забанен.")
        await bot.send_message(user_id, "Ваш доступ заблокирован.")
    elif action == "reply":
        await state.set_state(AdminStates.waiting_reply_message)
        await state.update_data(target_user_id=user_id)
        await callback.message.answer("Напишите сообщение пользователю следующим сообщением. Для отмены напишите: Отмена.")

    await callback.answer()


@router.callback_query(F.data == "admin:sections")
async def handle_admin_sections(callback: CallbackQuery, db_user: dict, db) -> None:
    if not _is_owner(db_user):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    await ensure_default_sections(db)
    sections = await list_sections(db, include_inactive=True)
    await callback.message.answer(
        "Управление разделами:", reply_markup=sections_admin_menu(sections)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("section:add"))
async def handle_section_add(callback: CallbackQuery, state: FSMContext, db_user: dict) -> None:
    if not _is_owner(db_user):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_section_title)
    await state.update_data(section_action="add")
    await callback.message.answer("Введите название нового раздела. Для отмены напишите: Отмена.")
    await callback.answer()


@router.callback_query(F.data.startswith("section:edit:"))
async def handle_section_edit(callback: CallbackQuery, db_user: dict, db) -> None:
    if not _is_owner(db_user):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return
    _, _, section_id_raw = callback.data.split(":")
    section = await get_section(db, int(section_id_raw))
    if not section:
        await callback.answer("Раздел не найден.", show_alert=True)
        return
    await callback.message.answer(
        f"<b>{section['title']}</b>\n{section['content']}",
        reply_markup=section_edit_menu(section["id"], bool(section["is_active"])),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("section:update:"))
async def handle_section_update(callback: CallbackQuery, state: FSMContext, db_user: dict) -> None:
    if not _is_owner(db_user):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return
    _, _, section_id_raw = callback.data.split(":")
    await state.set_state(AdminStates.waiting_section_title)
    await state.update_data(section_action="update", section_id=int(section_id_raw))
    await callback.message.answer("Введите новое название раздела. Для отмены напишите: Отмена.")
    await callback.answer()


@router.callback_query(F.data.startswith("section:toggle:"))
async def handle_section_toggle(callback: CallbackQuery, db_user: dict, db) -> None:
    if not _is_owner(db_user):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return
    _, _, section_id_raw = callback.data.split(":")
    section = await get_section(db, int(section_id_raw))
    if not section:
        await callback.answer("Раздел не найден.", show_alert=True)
        return
    new_active = not bool(section["is_active"])
    await toggle_section(db, section["id"], new_active)
    await log_action(
        db, db_user["id"], "toggle_section", section["id"], str(new_active)
    )
    await callback.message.answer("Статус раздела обновлен.")
    await callback.answer()


@router.message(AdminStates.waiting_section_title)
async def handle_section_title(
    message: Message, state: FSMContext, db_user: dict
) -> None:
    if not _is_owner(db_user):
        await message.answer("Доступ запрещен.")
        return
    if not message.text:
        await message.answer("Нужно текстовое название.")
        return
    await state.update_data(section_title=message.text.strip())
    await state.set_state(AdminStates.waiting_section_content)
    await message.answer("Введите текст раздела. Для отмены напишите: Отмена.")


@router.message(AdminStates.waiting_section_content)
async def handle_section_content(
    message: Message, state: FSMContext, db_user: dict
) -> None:
    if not _is_owner(db_user):
        await message.answer("Доступ запрещен.")
        return
    if not message.text:
        await message.answer("Нужно текстовое описание.")
        return
    await state.update_data(section_content=message.text.strip())
    await state.set_state(AdminStates.waiting_section_premium)
    await message.answer("Premium-раздел? Ответьте 'да' или 'нет'. Для отмены напишите: Отмена.")


@router.message(AdminStates.waiting_section_premium)
async def handle_section_premium(
    message: Message, state: FSMContext, db_user: dict, db
) -> None:
    if not _is_owner(db_user):
        await message.answer("Доступ запрещен.")
        return

    if not message.text:
        await message.answer("Нужен ответ 'да' или 'нет'. Для отмены напишите: Отмена.")
        return
    answer = message.text.strip().lower()
    if answer not in {"да", "нет", "yes", "no", "y", "n"}:
        await message.answer("Ответьте 'да' или 'нет'. Для отмены напишите: Отмена.")
        return
    access_role = "premium" if answer in {"да", "yes", "y"} else "guest"
    data = await state.get_data()
    title = data.get("section_title", "Без названия")
    content_text = data.get("section_content", "")
    action = data.get("section_action", "add")
    section_id = data.get("section_id")

    if action == "update" and section_id:
        await update_section(db, section_id, title, content_text, access_role)
        await log_action(db, db_user["id"], "update_section", section_id, title)
        await message.answer("Раздел обновлен.")
    else:
        await add_section(db, title, content_text, access_role)
        await log_action(db, db_user["id"], "add_section", None, title)
        await message.answer("Раздел добавлен.")

    await state.clear()


@router.callback_query(F.data == "admin:logs")
async def handle_admin_logs(callback: CallbackQuery, db_user: dict, db) -> None:
    if not _is_owner(db_user):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return
    logs = await list_recent_actions(db, 5)
    if not logs:
        await callback.message.answer("Логи пока пусты.")
    else:
        lines = [
            f"{log['created_at']} | {log['action']} | {log['target_id'] or '-'}"
            for log in logs
        ]
        await callback.message.answer("<b>Последние события</b>\n" + "\n".join(lines))
    await callback.answer()
