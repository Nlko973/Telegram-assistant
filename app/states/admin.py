from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class AdminStates(StatesGroup):
    waiting_user_id = State()
    waiting_section_title = State()
    waiting_section_content = State()
    waiting_section_premium = State()
    waiting_reply_message = State()
