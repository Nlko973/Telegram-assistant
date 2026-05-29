from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

from app.permissions.definitions import Permission, Role

BTN_INFO = "Информация"
BTN_CONTACTS = "Контакты"
BTN_MUSIC = "Музыка"
BTN_SECTIONS = "Разделы"
BTN_REQUEST = "Заявка"
BTN_WRITE_OWNER = "Написать владельцу"
BTN_OPEN_DM = "Открыть ЛС"
BTN_PREMIUM = "Premium доступ"


def main_menu(role: Role, permissions: set[Permission]) -> ReplyKeyboardMarkup:
    buttons: list[list[KeyboardButton]] = [
        [KeyboardButton(text=BTN_INFO)],
        [KeyboardButton(text=BTN_CONTACTS)],
    ]
    if Permission.CAN_VIEW_MUSIC in permissions:
        buttons.append([KeyboardButton(text=BTN_MUSIC)])
    buttons.append([KeyboardButton(text=BTN_SECTIONS)])

    if role == Role.GUEST:
        buttons.append([KeyboardButton(text=BTN_REQUEST)])
        buttons.append([KeyboardButton(text=BTN_WRITE_OWNER)])
        buttons.append([KeyboardButton(text=BTN_OPEN_DM)])
        buttons.append([KeyboardButton(text=BTN_PREMIUM)])
    elif role != Role.OWNER:
        if Permission.CAN_WRITE_MESSAGES in permissions:
            buttons.append([KeyboardButton(text=BTN_WRITE_OWNER)])
        if role != Role.PREMIUM:
            buttons.append([KeyboardButton(text=BTN_PREMIUM)])

    return ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True)


def sections_keyboard(sections: list[dict]) -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton(
                text=section["title"], callback_data=f"u_section:{section['id']}"
            )
        ]
        for section in sections
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)
