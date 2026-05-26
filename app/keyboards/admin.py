from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup



def admin_menu() -> InlineKeyboardMarkup:
    keyboard = [
        [InlineKeyboardButton(text="👤 Пользователи", callback_data="admin:users")],
        [InlineKeyboardButton(text="📨 Заявки", callback_data="admin:requests")],
        [InlineKeyboardButton(text="🧾 Разделы", callback_data="admin:sections")],
        [InlineKeyboardButton(text="🧾 Логи", callback_data="admin:logs")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def user_actions(user_id: int) -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton(
                text="✅ Approved", callback_data=f"user:{user_id}:approve"
            ),
            InlineKeyboardButton(
                text="💬 Написать в ЛС", callback_data=f"user:{user_id}:premium"
            ),
        ],
        [
            InlineKeyboardButton(
                text="✉️ Написать", callback_data=f"user:{user_id}:message"
            )
        ],
        [
            InlineKeyboardButton(
                text="🚫 Забанить", callback_data=f"user:{user_id}:ban"
            ),
            InlineKeyboardButton(
                text="♻️ Разбанить", callback_data=f"user:{user_id}:unban"
            ),
        ],
        [InlineKeyboardButton(text="🔁 Сброс лимита", callback_data=f"user:{user_id}:reset")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin:back")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def request_actions(request_id: int) -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton(
                text="✅ Approved", callback_data=f"req:{request_id}:approve"
            ),
            InlineKeyboardButton(
                text="💬 Написать в ЛС", callback_data=f"req:{request_id}:premium"
            ),
        ],
        [
            InlineKeyboardButton(
                text="❌ Отклонить", callback_data=f"req:{request_id}:reject"
            ),
            InlineKeyboardButton(
                text="🚫 Забанить", callback_data=f"req:{request_id}:ban"
            ),
        ],
        [InlineKeyboardButton(text="✉️ Ответить", callback_data=f"req:{request_id}:reply")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin:back")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def sections_admin_menu(sections: list[dict]) -> InlineKeyboardMarkup:
    keyboard = [
        [InlineKeyboardButton(text="➕ Новый раздел", callback_data="section:add")],
    ]
    for section in sections:
        status = "✅" if section["is_active"] else "⛔"
        keyboard.append(
            [
                InlineKeyboardButton(
                    text=f"{status} {section['title']}",
                    callback_data=f"section:edit:{section['id']}",
                )
            ]
        )
    keyboard.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="admin:back")])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def section_edit_menu(section_id: int, is_active: bool) -> InlineKeyboardMarkup:
    toggle_text = "⛔ Отключить" if is_active else "✅ Включить"
    keyboard = [
        [InlineKeyboardButton(text="✏️ Изменить", callback_data=f"section:update:{section_id}")],
        [InlineKeyboardButton(text=toggle_text, callback_data=f"section:toggle:{section_id}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin:sections")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


