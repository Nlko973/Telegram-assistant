from __future__ import annotations

import html
import logging
import secrets
import time
from typing import Iterable

from aiohttp import web

from app.config import Config
from app.database.db import Database
from app.permissions.definitions import Role
from app.services.audit import list_recent_actions, log_action
from app.services.conversations import list_conversations, set_status
from app.services.messages import list_messages_global
from app.services.requests import get_request, list_requests, resolve_request
from app.services.sections import (
    add_section,
    ensure_default_sections,
    get_section,
    list_sections,
    toggle_section,
    update_section,
)
from app.services.settings import get_settings, set_setting
from app.services.users import (
    ban_user,
    list_bans,
    list_users,
    reset_guest_messages,
    set_role,
    unban_user,
)

logger = logging.getLogger(__name__)

BASE_PATH = "/admin"
LOGIN_PATH = f"{BASE_PATH}/login"
LOGOUT_PATH = f"{BASE_PATH}/logout"


def _client_ip(request: web.Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.remote or "unknown"


def _auth_state(request: web.Request) -> dict:
    return request.app["auth_state"]


def _cleanup_sessions(state: dict) -> None:
    now = time.time()
    expired = [token for token, entry in state["sessions"].items() if entry["expires_at"] <= now]
    for token in expired:
        state["sessions"].pop(token, None)


def _is_blocked(state: dict, ip: str) -> tuple[bool, int]:
    entry = state["failures"].get(ip)
    if not entry:
        return False, 0
    blocked_until = entry.get("blocked_until", 0)
    now = time.time()
    if blocked_until and blocked_until > now:
        return True, int(blocked_until - now)
    if blocked_until and blocked_until <= now:
        state["failures"].pop(ip, None)
    return False, 0


def _register_failure(state: dict, ip: str, max_attempts: int, block_seconds: int) -> None:
    entry = state["failures"].setdefault(ip, {"count": 0, "blocked_until": 0})
    entry["count"] += 1
    if entry["count"] >= max_attempts:
        entry["blocked_until"] = time.time() + block_seconds
        entry["count"] = 0


def _set_session(state: dict, token: str, ip: str, ttl: int) -> None:
    state["sessions"][token] = {"ip": ip, "expires_at": time.time() + ttl}


def _session_valid(state: dict, token: str | None, ip: str) -> bool:
    if not token:
        return False
    _cleanup_sessions(state)
    entry = state["sessions"].get(token)
    if not entry:
        return False
    if entry["expires_at"] <= time.time():
        state["sessions"].pop(token, None)
        return False
    if entry.get("ip") != ip:
        return False
    return True


def _escape(value: object) -> str:
    return html.escape(str(value)) if value is not None else ""


def _page(title: str, body: str) -> web.Response:
    return web.Response(
        text=(
            "<!doctype html>"
            "<html lang='ru'>"
            "<head>"
            "<meta charset='utf-8'/>"
            f"<title>{_escape(title)}</title>"
            "<style>"
            "body{font-family:Arial, sans-serif; margin:24px;}"
            "nav a{margin-right:12px;}"
            "table{border-collapse:collapse; width:100%; margin-top:12px;}"
            "th,td{border:1px solid #ddd; padding:8px; text-align:left;}"
            "th{background:#f5f5f5;}"
            "form{margin:0;}"
            ".actions form{display:inline-block; margin-right:6px;}"
            ".muted{color:#777; font-size:12px;}"
            "textarea{width:100%; min-height:120px;}"
            "</style>"
            "</head>"
            "<body>"
            f"{body}"
            "</body></html>"
        ),
        content_type="text/html",
    )


def _nav() -> str:
    return (
        "<nav>"
        f"<a href='{BASE_PATH}/'>Главная</a>"
        f"<a href='{BASE_PATH}/users'>Пользователи</a>"
        f"<a href='{BASE_PATH}/requests'>Заявки</a>"
        f"<a href='{BASE_PATH}/sections'>Разделы</a>"
        f"<a href='{BASE_PATH}/content'>Контент</a>"
        f"<a href='{BASE_PATH}/logs'>Логи</a>"
        f"<a href='{BASE_PATH}/dialogs'>Диалоги</a>"
        f"<a href='{BASE_PATH}/search'>Поиск</a>"
        f"<a href='{LOGOUT_PATH}'>Выход</a>"
        "</nav><hr/>"
    )


async def _get_db(request: web.Request) -> Database:
    return request.app["db"]


async def _get_config(request: web.Request) -> Config:
    return request.app["config"]


def _table(headers: Iterable[str], rows: Iterable[Iterable[str]]) -> str:
    head = "".join(f"<th>{_escape(h)}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


@web.middleware
async def auth_middleware(request: web.Request, handler) -> web.StreamResponse:
    if not request.path.startswith(BASE_PATH):
        return await handler(request)
    if request.path in {LOGIN_PATH, LOGOUT_PATH}:
        return await handler(request)

    state = _auth_state(request)
    ip = _client_ip(request)
    token = request.cookies.get("admin_session")
    if _session_valid(state, token, ip):
        return await handler(request)
    raise web.HTTPFound(LOGIN_PATH)


async def login_page(request: web.Request, message: str | None = None) -> web.Response:
    state = _auth_state(request)
    ip = _client_ip(request)
    blocked, remaining = _is_blocked(state, ip)
    notice = ""
    if blocked:
        notice = (
            f"<p style='color:#b00020'>Слишком много попыток. "
            f"Подождите {remaining} сек.</p>"
        )
    elif message:
        notice = f"<p style='color:#b00020'>{_escape(message)}</p>"

    body = (
        "<h2>Вход в админ-панель</h2>"
        f"{notice}"
        f"<form method='post' action='{LOGIN_PATH}'>"
        "<div><input name='username' placeholder='Логин' required/></div>"
        "<div><input name='password' type='password' placeholder='Пароль' required/></div>"
        "<button>Войти</button>"
        "</form>"
    )
    return _page("Вход", body)


async def login_submit(request: web.Request) -> web.Response:
    state = _auth_state(request)
    config = await _get_config(request)
    ip = _client_ip(request)
    blocked, remaining = _is_blocked(state, ip)
    if blocked:
        return await login_page(request, f"Блокировка {remaining} сек.")

    data = await request.post()
    username = (data.get("username") or "").strip()
    password = (data.get("password") or "").strip()
    if secrets.compare_digest(username, config.web_admin_user) and secrets.compare_digest(
        password, config.web_admin_pass
    ):
        token = secrets.token_urlsafe(32)
        _set_session(state, token, ip, config.web_admin_session_ttl)
        state["failures"].pop(ip, None)
        response = web.HTTPFound(f"{BASE_PATH}/")
        response.set_cookie(
            "admin_session",
            token,
            max_age=config.web_admin_session_ttl,
            httponly=True,
            samesite="Strict",
            path=BASE_PATH,
        )
        return response

    _register_failure(
        state, ip, config.web_admin_max_attempts, config.web_admin_block_seconds
    )
    return await login_page(request, "Неверный логин или пароль.")


async def logout(request: web.Request) -> web.Response:
    state = _auth_state(request)
    token = request.cookies.get("admin_session")
    if token:
        state["sessions"].pop(token, None)
    response = web.HTTPFound(LOGIN_PATH)
    response.del_cookie("admin_session", path=BASE_PATH)
    return response


async def home(request: web.Request) -> web.Response:
    body = _nav() + (
        "<h2>Админ-панель</h2>"
        "<p class='muted'>Доступ к настройкам бота через веб-интерфейс.</p>"
    )
    return _page("Админ-панель", body)


async def users_page(request: web.Request) -> web.Response:
    db = await _get_db(request)
    query = request.query.get("search") or ""
    users = await list_users(db, limit=100, search=query if query else None)
    bans = await list_bans(db, limit=200)
    banned_ids = {item["user_id"] for item in bans}

    rows = []
    for user in users:
        user_id = user["id"]
        actions = (
            "<div class='actions'>"
            f"<form method='post' action='{BASE_PATH}/users/action'>"
            f"<input type='hidden' name='user_id' value='{user_id}'/>"
            "<input type='hidden' name='action' value='set_role:guest'/>"
            "<button>Guest</button></form>"
            f"<form method='post' action='{BASE_PATH}/users/action'>"
            f"<input type='hidden' name='user_id' value='{user_id}'/>"
            "<input type='hidden' name='action' value='set_role:approved'/>"
            "<button>Approved</button></form>"
            f"<form method='post' action='{BASE_PATH}/users/action'>"
            f"<input type='hidden' name='user_id' value='{user_id}'/>"
            "<input type='hidden' name='action' value='set_role:premium'/>"
            "<button>Premium</button></form>"
            f"<form method='post' action='{BASE_PATH}/users/action'>"
            f"<input type='hidden' name='user_id' value='{user_id}'/>"
            "<input type='hidden' name='action' value='reset'/>"
            "<button>Сброс лимита</button></form>"
            f"<form method='post' action='{BASE_PATH}/users/action'>"
            f"<input type='hidden' name='user_id' value='{user_id}'/>"
            "<input type='hidden' name='action' value='ban'/>"
            "<button>Бан</button></form>"
            f"<form method='post' action='{BASE_PATH}/users/action'>"
            f"<input type='hidden' name='user_id' value='{user_id}'/>"
            "<input type='hidden' name='action' value='unban'/>"
            "<button>Разбан</button></form>"
            "</div>"
        )
        rows.append(
            (
                _escape(user_id),
                _escape(user.get("username") or "-"),
                _escape(user.get("first_name") or "-"),
                _escape(user.get("role")),
                _escape(user.get("guest_messages_sent")),
                _escape("yes" if user_id in banned_ids else "no"),
                actions,
            )
        )

    body = _nav() + (
        "<h2>Пользователи</h2>"
        "<form method='get'>"
        "<input name='search' placeholder='Поиск по ID/username/имени'/>"
        "<button>Найти</button>"
        "</form>"
        + _table(
            ["ID", "Username", "Имя", "Роль", "Guest лимит", "Бан", "Действия"], rows
        )
    )
    return _page("Пользователи", body)


async def users_action(request: web.Request) -> web.Response:
    db = await _get_db(request)
    config = await _get_config(request)
    data = await request.post()
    user_id_raw = data.get("user_id")
    action = data.get("action", "")
    try:
        user_id = int(user_id_raw)
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="Invalid user_id")

    if action.startswith("set_role:"):
        role_raw = action.split(":", 1)[1]
        try:
            role = Role(role_raw)
        except ValueError:
            raise web.HTTPBadRequest(text="Invalid role")
        await set_role(db, user_id, role)
        await log_action(db, config.owner_id, "web_set_role", user_id, role.value)
    elif action == "reset":
        await reset_guest_messages(db, user_id)
        await log_action(db, config.owner_id, "web_reset_guest_limit", user_id, None)
    elif action == "ban":
        await ban_user(db, user_id, config.owner_id, "web")
        await log_action(db, config.owner_id, "web_ban_user", user_id, None)
    elif action == "unban":
        await unban_user(db, user_id)
        await set_role(db, user_id, Role.GUEST)
        await log_action(db, config.owner_id, "web_unban_user", user_id, None)
    else:
        raise web.HTTPBadRequest(text="Invalid action")

    raise web.HTTPFound(f"{BASE_PATH}/users")


async def requests_page(request: web.Request) -> web.Response:
    db = await _get_db(request)
    status = request.query.get("status")
    requests = await list_requests(db, status=status, limit=100)

    rows = []
    for item in requests:
        req_id = item["id"]
        actions = (
            "<div class='actions'>"
            f"<form method='post' action='{BASE_PATH}/requests/action'>"
            f"<input type='hidden' name='request_id' value='{req_id}'/>"
            "<input type='hidden' name='action' value='approve'/>"
            "<button>Approved</button></form>"
            f"<form method='post' action='{BASE_PATH}/requests/action'>"
            f"<input type='hidden' name='request_id' value='{req_id}'/>"
            "<input type='hidden' name='action' value='premium'/>"
            "<button>Premium</button></form>"
            f"<form method='post' action='{BASE_PATH}/requests/action'>"
            f"<input type='hidden' name='request_id' value='{req_id}'/>"
            "<input type='hidden' name='action' value='reject'/>"
            "<button>Отклонить</button></form>"
            f"<form method='post' action='{BASE_PATH}/requests/action'>"
            f"<input type='hidden' name='request_id' value='{req_id}'/>"
            "<input type='hidden' name='action' value='ban'/>"
            "<button>Бан</button></form>"
            "</div>"
        )
        rows.append(
            (
                _escape(req_id),
                _escape(item.get("user_id")),
                _escape(item.get("request_type")),
                _escape(item.get("status")),
                _escape(item.get("created_at")),
                _escape(item.get("message") or "—"),
                actions,
            )
        )

    body = _nav() + (
        "<h2>Заявки</h2>"
        "<div class='muted'>Фильтр: "
        f"<a href='{BASE_PATH}/requests'>Все</a> | "
        f"<a href='{BASE_PATH}/requests?status=pending'>Pending</a> | "
        f"<a href='{BASE_PATH}/requests?status=approved'>Approved</a> | "
        f"<a href='{BASE_PATH}/requests?status=rejected'>Rejected</a>"
        "</div>"
        + _table(
            ["ID", "User", "Тип", "Статус", "Создано", "Сообщение", "Действия"],
            rows,
        )
    )
    return _page("Заявки", body)


async def requests_action(request: web.Request) -> web.Response:
    db = await _get_db(request)
    config = await _get_config(request)
    data = await request.post()
    req_id_raw = data.get("request_id")
    action = data.get("action", "")
    try:
        req_id = int(req_id_raw)
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="Invalid request_id")

    request_row = await get_request(db, req_id)
    if not request_row:
        raise web.HTTPNotFound(text="Request not found")

    user_id = request_row["user_id"]
    if action == "approve":
        await set_role(db, user_id, Role.APPROVED)
        await reset_guest_messages(db, user_id)
        await resolve_request(db, req_id, "approved", config.owner_id, None)
        await log_action(db, config.owner_id, "web_approve_request", user_id, f"{req_id}")
    elif action == "premium":
        await set_role(db, user_id, Role.PREMIUM)
        await reset_guest_messages(db, user_id)
        await resolve_request(db, req_id, "approved", config.owner_id, "premium")
        await log_action(db, config.owner_id, "web_premium_request", user_id, f"{req_id}")
    elif action == "reject":
        await resolve_request(db, req_id, "rejected", config.owner_id, None)
        await log_action(db, config.owner_id, "web_reject_request", user_id, f"{req_id}")
    elif action == "ban":
        await ban_user(db, user_id, config.owner_id, "request")
        await resolve_request(db, req_id, "rejected", config.owner_id, "banned")
        await log_action(db, config.owner_id, "web_ban_request", user_id, f"{req_id}")
    else:
        raise web.HTTPBadRequest(text="Invalid action")

    raise web.HTTPFound(f"{BASE_PATH}/requests")


async def sections_page(request: web.Request) -> web.Response:
    db = await _get_db(request)
    await ensure_default_sections(db)
    sections = await list_sections(db, include_inactive=True)

    rows = []
    for section in sections:
        sec_id = section["id"]
        actions = (
            "<div class='actions'>"
            f"<a href='{BASE_PATH}/sections/edit?section_id={sec_id}'>Изменить</a> "
            f"<form method='post' action='{BASE_PATH}/sections/toggle'>"
            f"<input type='hidden' name='section_id' value='{sec_id}'/>"
            f"<input type='hidden' name='is_active' value='{'0' if section['is_active'] else '1'}'/>"
            f"<button>{'Отключить' if section['is_active'] else 'Включить'}</button></form>"
            "</div>"
        )
        rows.append(
            (
                _escape(sec_id),
                _escape(section.get("title")),
                _escape("yes" if section.get("is_premium") else "no"),
                _escape("yes" if section.get("is_active") else "no"),
                actions,
            )
        )

    add_form = (
        "<h3>Новый раздел</h3>"
        f"<form method='post' action='{BASE_PATH}/sections/add'>"
        "<div><input name='title' placeholder='Название' required/></div>"
        "<div><textarea name='content' placeholder='Контент'></textarea></div>"
        "<div><label><input type='checkbox' name='is_premium'/> Premium</label></div>"
        "<button>Добавить</button>"
        "</form>"
    )

    body = _nav() + (
        "<h2>Разделы</h2>"
        + _table(["ID", "Название", "Premium", "Активен", "Действия"], rows)
        + add_form
    )
    return _page("Разделы", body)


async def sections_add(request: web.Request) -> web.Response:
    db = await _get_db(request)
    data = await request.post()
    title = (data.get("title") or "").strip()
    content = (data.get("content") or "").strip()
    is_premium = data.get("is_premium") == "on"
    if not title:
        raise web.HTTPBadRequest(text="Title required")
    await add_section(db, title, content, is_premium)
    raise web.HTTPFound(f"{BASE_PATH}/sections")


async def sections_edit(request: web.Request) -> web.Response:
    db = await _get_db(request)
    sec_id_raw = request.query.get("section_id")
    try:
        sec_id = int(sec_id_raw)
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="Invalid section_id")
    section = await get_section(db, sec_id)
    if not section:
        raise web.HTTPNotFound(text="Section not found")
    body = _nav() + (
        "<h2>Редактировать раздел</h2>"
        f"<form method='post' action='{BASE_PATH}/sections/update'>"
        f"<input type='hidden' name='section_id' value='{sec_id}'/>"
        f"<div><input name='title' value='{_escape(section.get('title'))}' required/></div>"
        f"<div><textarea name='content'>{_escape(section.get('content') or '')}</textarea></div>"
        "<div>"
        f"<label><input type='checkbox' name='is_premium' {'checked' if section.get('is_premium') else ''}/> Premium</label>"
        "</div>"
        "<button>Сохранить</button>"
        "</form>"
    )
    return _page("Редактировать раздел", body)


async def sections_update(request: web.Request) -> web.Response:
    db = await _get_db(request)
    data = await request.post()
    try:
        sec_id = int(data.get("section_id"))
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="Invalid section_id")
    title = (data.get("title") or "").strip()
    content = (data.get("content") or "").strip()
    is_premium = data.get("is_premium") == "on"
    if not title:
        raise web.HTTPBadRequest(text="Title required")
    await update_section(db, sec_id, title, content, is_premium)
    raise web.HTTPFound(f"{BASE_PATH}/sections")


async def sections_toggle(request: web.Request) -> web.Response:
    db = await _get_db(request)
    data = await request.post()
    try:
        sec_id = int(data.get("section_id"))
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="Invalid section_id")
    is_active = data.get("is_active") == "1"
    await toggle_section(db, sec_id, is_active)
    raise web.HTTPFound(f"{BASE_PATH}/sections")


async def content_page(request: web.Request) -> web.Response:
    db = await _get_db(request)
    keys = [
        "start_text",
        "guest_limit_reached",
        "basic_info",
        "full_info",
        "basic_contacts",
        "full_contacts",
        "music_info",
    ]
    values = await get_settings(db, keys)

    def field(name: str, label: str) -> str:
        return (
            f"<label>{_escape(label)}</label>"
            f"<textarea name='{_escape(name)}'>{_escape(values.get(name) or '')}</textarea>"
        )

    body = _nav() + (
        "<h2>Контент</h2>"
        f"<form method='post' action='{BASE_PATH}/content/save'>"
        + field("start_text", "Start текст")
        + field("guest_limit_reached", "Лимит гостя")
        + field("basic_info", "Базовая информация")
        + field("full_info", "Полная информация")
        + field("basic_contacts", "Базовые контакты")
        + field("full_contacts", "Полные контакты")
        + field("music_info", "Музыка")
        + "<button>Сохранить</button>"
        + "</form>"
    )
    return _page("Контент", body)


async def content_save(request: web.Request) -> web.Response:
    db = await _get_db(request)
    data = await request.post()
    for key in (
        "start_text",
        "guest_limit_reached",
        "basic_info",
        "full_info",
        "basic_contacts",
        "full_contacts",
        "music_info",
    ):
        value = (data.get(key) or "").strip()
        await set_setting(db, key, value)
    raise web.HTTPFound(f"{BASE_PATH}/content")


async def logs_page(request: web.Request) -> web.Response:
    db = await _get_db(request)
    rows = await list_recent_actions(db, limit=50)
    table_rows = [
        (
            _escape(row.get("created_at")),
            _escape(row.get("actor_id")),
            _escape(row.get("action")),
            _escape(row.get("target_id") or "-"),
            _escape(row.get("details") or "-"),
        )
        for row in rows
    ]
    body = _nav() + (
        "<h2>Логи</h2>"
        + _table(["Когда", "Actor", "Действие", "Цель", "Детали"], table_rows)
    )
    return _page("Логи", body)


async def dialogs_page(request: web.Request) -> web.Response:
    db = await _get_db(request)
    status = request.query.get("status")
    dialogs = await list_conversations(db, status, 50)
    rows = []
    for dialog in dialogs:
        user_id = dialog["user_id"]
        actions = (
            "<div class='actions'>"
            f"<form method='post' action='{BASE_PATH}/dialogs/status'>"
            f"<input type='hidden' name='user_id' value='{user_id}'/>"
            "<input type='hidden' name='status' value='active'/>"
            "<button>Active</button></form>"
            f"<form method='post' action='{BASE_PATH}/dialogs/status'>"
            f"<input type='hidden' name='user_id' value='{user_id}'/>"
            "<input type='hidden' name='status' value='archived'/>"
            "<button>Archived</button></form>"
            "</div>"
        )
        rows.append(
            (
                _escape(user_id),
                _escape(dialog.get("status")),
                _escape(dialog.get("last_message_at") or "-"),
                _escape(dialog.get("username") or "-"),
                actions,
            )
        )
    body = _nav() + (
        "<h2>Диалоги</h2>"
        "<div class='muted'>Фильтр: "
        f"<a href='{BASE_PATH}/dialogs'>Все</a> | "
        f"<a href='{BASE_PATH}/dialogs?status=active'>Active</a> | "
        f"<a href='{BASE_PATH}/dialogs?status=archived'>Archived</a>"
        "</div>"
        + _table(["User", "Статус", "Последнее", "Username", "Действия"], rows)
    )
    return _page("Диалоги", body)


async def dialogs_status(request: web.Request) -> web.Response:
    db = await _get_db(request)
    config = await _get_config(request)
    data = await request.post()
    try:
        user_id = int(data.get("user_id"))
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="Invalid user_id")
    status = data.get("status")
    if status not in {"active", "archived"}:
        raise web.HTTPBadRequest(text="Invalid status")
    await set_status(db, user_id, status)
    await log_action(db, config.owner_id, f"web_set_dialog_{status}", user_id, None)
    raise web.HTTPFound(f"{BASE_PATH}/dialogs")


async def search_page(request: web.Request) -> web.Response:
    db = await _get_db(request)
    query = request.query.get("q") or ""
    rows = []
    if query:
        messages = await list_messages_global(db, 50, query)
        rows = [
            (
                _escape(item.get("created_at")),
                _escape(item.get("user_id")),
                _escape(item.get("content") or ""),
            )
            for item in messages
        ]
    body = _nav() + (
        "<h2>Поиск по сообщениям</h2>"
        "<form method='get'>"
        "<input name='q' placeholder='Текст'/>"
        "<button>Найти</button>"
        "</form>"
        + (_table(["Когда", "User", "Контент"], rows) if rows else "")
    )
    return _page("Поиск", body)


def create_admin_app(db: Database, config: Config) -> web.Application:
    app = web.Application()
    app["db"] = db
    app["config"] = config
    app["auth_state"] = {"sessions": {}, "failures": {}}
    app.middlewares.append(auth_middleware)

    async def root_redirect(request: web.Request) -> web.Response:
        raise web.HTTPFound(f"{BASE_PATH}/")

    app.router.add_get("/", root_redirect)
    app.router.add_get(BASE_PATH, root_redirect)
    app.router.add_get(LOGIN_PATH, login_page)
    app.router.add_post(LOGIN_PATH, login_submit)
    app.router.add_get(LOGOUT_PATH, logout)
    app.router.add_get(f"{BASE_PATH}/", home)
    app.router.add_get(f"{BASE_PATH}/users", users_page)
    app.router.add_post(f"{BASE_PATH}/users/action", users_action)
    app.router.add_get(f"{BASE_PATH}/requests", requests_page)
    app.router.add_post(f"{BASE_PATH}/requests/action", requests_action)
    app.router.add_get(f"{BASE_PATH}/sections", sections_page)
    app.router.add_post(f"{BASE_PATH}/sections/add", sections_add)
    app.router.add_get(f"{BASE_PATH}/sections/edit", sections_edit)
    app.router.add_post(f"{BASE_PATH}/sections/update", sections_update)
    app.router.add_post(f"{BASE_PATH}/sections/toggle", sections_toggle)
    app.router.add_get(f"{BASE_PATH}/content", content_page)
    app.router.add_post(f"{BASE_PATH}/content/save", content_save)
    app.router.add_get(f"{BASE_PATH}/logs", logs_page)
    app.router.add_get(f"{BASE_PATH}/dialogs", dialogs_page)
    app.router.add_post(f"{BASE_PATH}/dialogs/status", dialogs_status)
    app.router.add_get(f"{BASE_PATH}/search", search_page)

    return app
