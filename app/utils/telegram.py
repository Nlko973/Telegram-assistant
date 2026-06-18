from __future__ import annotations

import html
from typing import Any


def linked_user_name(
    user: dict[str, Any] | None, fallback_id: int | None = None
) -> str:
    user = user or {}
    user_id = int(user.get("user_id") or user.get("id") or fallback_id or 0)
    full_name = " ".join(
        part for part in (user.get("first_name"), user.get("last_name")) if part
    )
    username = user.get("username")
    title = full_name or (f"@{username}" if username else f"ID {user_id}")
    return f'<a href="tg://user?id={user_id}">{html.escape(title)}</a>'


def linked_user_name_with_id(
    user: dict[str, Any] | None, fallback_id: int | None = None
) -> str:
    user = user or {}
    user_id = int(user.get("user_id") or user.get("id") or fallback_id or 0)
    return f"{linked_user_name(user, user_id)} (<code>{user_id}</code>)"


def user_tg_link(user: dict[str, Any] | None = None, fallback_id: int | None = None) -> str:
    user = user or {}
    user_id = int(user.get("user_id") or user.get("id") or fallback_id or 0)
    return f"tg://user?id={user_id}"
