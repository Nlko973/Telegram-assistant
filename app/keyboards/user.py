from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

from app.permissions.definitions import Permission, Role


def main_menu(role: Role, permissions: set[Permission]) -> ReplyKeyboardMarkup:
    buttons: list[list[KeyboardButton]] = []

    buttons.append([KeyboardButton(text="ℹ️ Информация")])
    buttons.append([KeyboardButton(text="📇 Контакты")])
    if Permission.CAN_VIEW_MUSIC in permissions:
        buttons.append([KeyboardButton(text="🎵 Музыка")])
    buttons.append([KeyboardButton(text="🧾 Разделы")])

    if role == Role.OWNER:
        pass
    elif role == Role.GUEST:
        buttons.append([KeyboardButton(text="📝 Заявка")])
        buttons.append([KeyboardButton(text="✉️ Написать владельцу")])
        buttons.append([KeyboardButton(text="🔓 Открыть ЛС")])
        buttons.append([KeyboardButton(text="⭐ Premium доступ")])
    else:
        if Permission.CAN_WRITE_MESSAGES in permissions:
            buttons.append([KeyboardButton(text="✉️ Написать владельцу")])
        if role != Role.PREMIUM:
            buttons.append([KeyboardButton(text="⭐ Premium доступ")])

    return ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True)


def sections_keyboard(sections: list[dict]) -> InlineKeyboardMarkup:
    keyboard = []
    for section in sections:
        keyboard.append(
            [
                InlineKeyboardButton(
                    text=section["title"], callback_data=f"u_section:{section['id']}"
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=keyboard)
