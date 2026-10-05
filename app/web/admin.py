from __future__ import annotations

import html
import csv
import io
import secrets
import tempfile
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Iterable
from urllib.parse import quote

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import BufferedInputFile
from aiohttp import web
from aiohttp.web_request import FileField

from app.config import Config
from app.database.db import Database
from app.permissions.definitions import Permission, Role
from app.services.audit import clear_actions, list_recent_actions, log_action
from app.services.conversations import list_conversations, set_status, touch_conversation
from app.services.messages import list_messages_global, list_user_messages, record_message
from app.services.permissions import grant_permission, resolve_permissions, revoke_permission
from app.services.requests import get_request, list_requests, resolve_request
from app.services.sections import (
    MAX_SECTION_IMAGES,
    add_section,
    add_section_image,
    count_section_images,
    delete_section,
    delete_section_image,
    ensure_default_sections,
    get_section,
    get_section_image,
    list_section_images,
    list_sections,
    section_access_label,
    toggle_section,
    update_section,
    update_section_image_file,
    update_section_images_order,
)
from app.services.settings import get_settings, set_setting
from app.services.users import ban_user, ensure_manual_user, get_user, list_bans, list_users, reset_guest_messages, set_role, unban_user, update_user_profile

BASE_PATH = "/admin"
LOGIN_PATH = f"{BASE_PATH}/login"
LOGOUT_PATH = f"{BASE_PATH}/logout"
ICON_URL = "https://cdn-icons-png.flaticon.com/512/306/306047.png"
SECTION_IMAGE_FALLBACK_URL = "https://m.gjcdn.net/fireside-post-image/900/38187532-srpbydcw-v4.webp"


def _theme_script() -> str:
    return """
    <script>
    (function(){
        var key = "niko-gate-theme";
        var root = document.documentElement;
        function preferredTheme(){
            try {
                var saved = localStorage.getItem(key);
                if (saved === "dark" || saved === "light") return saved;
            } catch (e) {}
            return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
        }
        function applyTheme(theme){
            root.setAttribute("data-theme", theme);
            try { localStorage.setItem(key, theme); } catch (e) {}
            document.querySelectorAll("[data-theme-toggle]").forEach(function(button){
                var label = theme === "dark" ? "Включить светлую тему" : "Включить тёмную тему";
                button.setAttribute("aria-label", label);
                button.setAttribute("title", label);
                button.setAttribute("aria-pressed", theme === "dark" ? "true" : "false");
            });
        }
        applyTheme(preferredTheme());
        document.addEventListener("DOMContentLoaded", function(){
            applyTheme(root.getAttribute("data-theme") || preferredTheme());
            document.querySelectorAll("[data-theme-toggle]").forEach(function(button){
                button.addEventListener("click", function(){
                    applyTheme(root.getAttribute("data-theme") === "dark" ? "light" : "dark");
                });
            });
        });
    })();
    </script>
    """


def _client_ip(request: web.Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    return forwarded.split(",")[0].strip() if forwarded else request.remote or "unknown"


def _escape(value: object) -> str:
    return html.escape(str(value)) if value is not None else ""


def _audit_action_description(row: dict) -> str:
    action = row.get("action") or ""
    details = row.get("details") or ""
    labels = {
        "web_update_permissions": "Изменены права пользователя",
        "web_update_user_profile": "Обновлен профиль пользователя",
        "web_reset_guest_limit": "Сброшен лимит сообщений гостя",
        "web_ban_user": "Пользователь заблокирован",
        "web_unban_user": "Пользователь разблокирован",
        "web_request_approve": "Заявка одобрена",
        "web_request_premium": "Заявка одобрена с ролью Premium",
        "web_request_reject": "Заявка отклонена",
        "web_request_ban": "Заявка отклонена, пользователь заблокирован",
        "web_delete_section": "Удален раздел",
        "web_restore_database": "Восстановлена база данных",
        "web_set_dialog_active": "Диалог возвращен в активные",
        "web_set_dialog_archived": "Диалог перенесен в архив",
    }
    if action == "web_set_role":
        return f"Изменена роль пользователя на {details}" if details else "Изменена роль пользователя"
    if action == "web_send_message":
        message_types = {
            "text": "текстовое сообщение",
            "photo": "фото",
            "video": "видео",
            "document": "файл",
        }
        return f"Отправлено {message_types.get(details, 'сообщение')} пользователю"
    if action in labels:
        label = labels[action]
        if action in {"web_delete_section", "web_restore_database"} and details:
            return f"{label}: {details}"
        return label
    return action.replace("_", " ") or "Неизвестное действие"


SECTION_IMAGE_DIR = Path("other") / "section_images"
SECTION_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def _section_image_path(filename: str) -> Path:
    suffix = Path(filename).suffix.lower()
    if suffix not in SECTION_IMAGE_EXTENSIONS:
        suffix = ".jpg"
    SECTION_IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    return SECTION_IMAGE_DIR / f"{secrets.token_urlsafe(16)}{suffix}"


def _is_image_upload(upload: FileField) -> bool:
    suffix = Path(upload.filename or "").suffix.lower()
    return suffix in SECTION_IMAGE_EXTENSIONS


def _remove_file(path: str | None) -> None:
    if not path:
        return
    target = Path(path)
    try:
        if target.is_file():
            target.unlink()
    except OSError:
        pass


def _save_section_image_file(upload: FileField) -> Path | None:
    if not upload.filename or not _is_image_upload(upload):
        return None
    payload = upload.file.read()
    if not payload:
        return None
    path = _section_image_path(upload.filename)
    path.write_bytes(payload)
    return path


def _section_image_files() -> list[Path]:
    if not SECTION_IMAGE_DIR.is_dir():
        return []
    return [
        path
        for path in SECTION_IMAGE_DIR.iterdir()
        if path.is_file() and path.suffix.lower() in SECTION_IMAGE_EXTENSIONS
    ]


async def _save_section_image_uploads(
    db: Database, section_id: int, uploads: Iterable[object]
) -> int:
    saved = 0
    existing_count = await count_section_images(db, section_id)
    for upload in uploads:
        if existing_count + saved >= MAX_SECTION_IMAGES:
            break
        if not isinstance(upload, FileField) or not upload.filename:
            continue
        path = _save_section_image_file(upload)
        if not path:
            continue
        await add_section_image(
            db,
            section_id,
            str(path),
            upload.filename,
            existing_count + saved + 1,
        )
        saved += 1
    return saved


def _auth_state(request: web.Request) -> dict:
    return request.app["auth_state"]


def _cleanup_sessions(state: dict) -> None:
    now = time.time()
    for token, entry in list(state["sessions"].items()):
        if entry["expires_at"] <= now:
            state["sessions"].pop(token, None)


def _is_blocked(state: dict, ip: str) -> tuple[bool, int]:
    entry = state["failures"].get(ip)
    if not entry:
        return False, 0
    blocked_until = entry.get("blocked_until", 0)
    if blocked_until > time.time():
        return True, int(blocked_until - time.time())
    if blocked_until:
        state["failures"].pop(ip, None)
    return False, 0


def _register_failure(state: dict, ip: str, max_attempts: int, block_seconds: int) -> None:
    entry = state["failures"].setdefault(ip, {"count": 0, "blocked_until": 0})
    entry["count"] += 1
    if entry["count"] >= max_attempts:
        entry["blocked_until"] = time.time() + block_seconds
        entry["count"] = 0


def _session_valid(state: dict, token: str | None, ip: str) -> bool:
    if not token:
        return False
    _cleanup_sessions(state)
    entry = state["sessions"].get(token)
    return bool(entry and entry["expires_at"] > time.time() and entry.get("ip") == ip)


def _page(title: str, body: str) -> web.Response:
    css = """
    :root{color-scheme:light;--bg:#f6f7f9;--panel:#fff;--text:#17202a;--muted:#667085;--line:#d9dee7;--accent:#1f7a5c;--danger:#b42318;--soft:#eef6f3;--nav-bg:#121820;--nav-hover:#202a35;--nav-text:#dbe3ea;--input-bg:#fff;--secondary-bg:#e9edf2;--secondary-text:#202a35;--th-bg:#eef1f5;--th-text:#475467;--msg-bg:#edf2f7;--owner-line:#c8e3d8}
    html[data-theme='dark']{color-scheme:dark;--bg:#0f141b;--panel:#171e27;--text:#eef2f6;--muted:#a6b0bf;--line:#2b3543;--accent:#41b883;--danger:#f97066;--soft:#143328;--nav-bg:#090d12;--nav-hover:#1d2631;--nav-text:#d8e1ea;--input-bg:#111821;--secondary-bg:#273241;--secondary-text:#eef2f6;--th-bg:#202a36;--th-text:#bac4d0;--msg-bg:#202a36;--owner-line:#275f4b}
    *{box-sizing:border-box} html{overflow-x:hidden} body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 Inter,Segoe UI,Arial,sans-serif;overflow-x:hidden}
    a{color:var(--accent);text-decoration:none} .layout{display:grid;grid-template-columns:220px 1fr;min-height:100vh}
    nav{background:var(--nav-bg);color:#fff;padding:20px 14px;position:sticky;top:0;height:100vh;overflow:auto} nav h1{font-size:18px;margin:0 0 18px;display:flex;align-items:center;gap:10px;white-space:nowrap} nav h1 img{width:30px;height:30px;border-radius:8px;background:#fff;padding:3px;flex:0 0 auto}
    .brand-title{flex:1}
    nav a{display:block;color:var(--nav-text);padding:10px 12px;border-radius:8px;margin:3px 0;white-space:nowrap} nav a:hover{background:var(--nav-hover);color:#fff}
    main{padding:24px;max-width:1280px;width:100%;min-width:0}.top{display:flex;justify-content:space-between;gap:12px;align-items:center;margin-bottom:18px;flex-wrap:wrap}
    h2{font-size:24px;margin:0;line-height:1.2} h3{font-size:17px;margin:18px 0 10px}.muted{color:var(--muted);font-size:13px}.grid{display:grid;grid-template-columns:repeat(4,minmax(150px,1fr));gap:12px;margin-bottom:12px}
    .card{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:16px}main>.card{margin-bottom:12px}.stat{font-size:26px;font-weight:700;margin-top:4px}
    .table-wrap{width:100%;overflow-x:auto;border:1px solid var(--line);border-radius:8px;background:var(--panel);margin-bottom:12px;-webkit-overflow-scrolling:touch}table{border-collapse:separate;border-spacing:0;width:100%;min-width:720px;background:var(--panel)}
    th,td{padding:10px 12px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;overflow-wrap:anywhere}.table-wrap th:first-child,.table-wrap td:first-child{min-width:48px;white-space:nowrap}th{background:var(--th-bg);font-size:12px;text-transform:uppercase;color:var(--th-text);white-space:nowrap}tr:last-child td{border-bottom:0}
    input,textarea,select{width:100%;min-width:0;border:1px solid var(--line);border-radius:8px;padding:10px;background:var(--input-bg);color:var(--text)}input[type=file]{padding:8px}textarea{min-height:110px;resize:vertical}
    button,.button{border:0;border-radius:8px;padding:9px 12px;background:var(--accent);color:#fff;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;min-height:38px;text-align:center}button.secondary,.button.secondary{background:var(--secondary-bg);color:var(--secondary-text)}
    button.danger{background:var(--danger)} form.inline{display:inline-block;margin:2px}.toolbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:10px 0 14px}.toolbar>*{max-width:100%}
    .theme-toggle{width:34px;min-height:34px;padding:0;margin-left:auto;background:transparent!important;color:var(--nav-text)!important;border:1px solid rgba(255,255,255,.22);border-radius:8px}
    .theme-toggle:before{content:"☾";font-size:18px;line-height:1}
    html[data-theme='dark'] .theme-toggle:before{content:"☀"}
    .theme-toggle:hover{background:var(--nav-hover)!important;color:#fff!important}
    .split{display:grid;grid-template-columns:minmax(260px,320px) minmax(0,1fr);gap:16px}.chat{display:flex;flex-direction:column;gap:8px}.msg{max-width:min(75%,720px);padding:10px 12px;border-radius:8px;background:var(--msg-bg);overflow-wrap:anywhere}.msg.owner{align-self:flex-end;background:var(--soft);border:1px solid var(--owner-line)}.msg .meta{font-size:11px;color:var(--muted);margin-bottom:4px}
    @media(max-width:1100px){.layout{grid-template-columns:1fr}nav{height:auto;position:static;display:flex;align-items:center;gap:6px;overflow-x:auto;padding:12px 14px}nav h1{margin:0 10px 0 0}nav a{display:inline-flex;margin:0}.grid{grid-template-columns:repeat(2,minmax(150px,1fr))}.split{grid-template-columns:1fr}}
    @media(max-width:1100px){.theme-toggle{flex:0 0 auto;margin-left:2px}}
    @media(max-width:640px){body{font-size:13px}nav{align-items:flex-start}nav h1{position:sticky;left:0;background:var(--nav-bg);padding-right:8px}main{padding:14px}.top{align-items:flex-start}.top .button,.toolbar button,.toolbar .button{width:100%}.grid{grid-template-columns:1fr}.card{padding:12px}.toolbar{align-items:stretch}.toolbar input,.toolbar select,.toolbar input[type=file]{flex:1 1 100%;max-width:none!important}.msg{max-width:100%}h2{font-size:21px}table{min-width:640px}}
    """
    nav = (
        f"<nav><h1><img src='{ICON_URL}' alt=''/><span class='brand-title'>Niko Gate</span><button class='theme-toggle' type='button' data-theme-toggle aria-label='Переключить тему'></button></h1>"
        f"<a href='{BASE_PATH}/'>Обзор</a>"
        f"<a href='{BASE_PATH}/chat'>Чат</a>"
        f"<a href='{BASE_PATH}/users'>Пользователи</a>"
        f"<a href='{BASE_PATH}/requests'>Заявки</a>"
        f"<a href='{BASE_PATH}/sections'>Разделы</a>"
        f"<a href='{BASE_PATH}/content'>Контент</a>"
        f"<a href='{BASE_PATH}/data'>Данные</a>"
        f"<a href='{BASE_PATH}/logs'>Логи</a>"
        f"<a href='{BASE_PATH}/search'>Поиск</a>"
        f"<a href='{LOGOUT_PATH}'>Выход</a>"
        "</nav>"
    )
    return web.Response(
        text=f"<!doctype html><html lang='ru'><head><meta charset='utf-8'/><meta name='viewport' content='width=device-width,initial-scale=1'/><link rel='icon' href='{ICON_URL}'/><title>{_escape(title)}</title>{_theme_script()}<style>{css}</style></head><body><div class='layout'>{nav}<main>{body}</main></div></body></html>",
        content_type="text/html",
    )


def _table(headers: Iterable[str], rows: Iterable[Iterable[str]]) -> str:
    head = "".join(f"<th>{_escape(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<div class='table-wrap'><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


async def _get_db(request: web.Request) -> Database:
    return request.app["db"]


async def _get_config(request: web.Request) -> Config:
    return request.app["config"]


async def _get_bot(request: web.Request) -> Bot:
    return request.app["bot"]


@web.middleware
async def auth_middleware(request: web.Request, handler) -> web.StreamResponse:
    if not request.path.startswith(BASE_PATH) or request.path in {LOGIN_PATH, LOGOUT_PATH}:
        return await handler(request)
    if _session_valid(_auth_state(request), request.cookies.get("admin_session"), _client_ip(request)):
        return await handler(request)
    raise web.HTTPFound(LOGIN_PATH)


async def login_page(request: web.Request, message: str | None = None) -> web.Response:
    blocked, remaining = _is_blocked(_auth_state(request), _client_ip(request))
    notice = (
        f"<div class='notice'>Слишком много попыток. Подождите {remaining} сек.</div>"
        if blocked
        else (f"<div class='notice'>{_escape(message)}</div>" if message else "")
    )
    css = """
    :root{color-scheme:light;--bg:#eef2f6;--panel:#fff;--text:#17202a;--muted:#667085;--line:#d7dee8;--accent:#1f7a5c;--accent-dark:#166348;--danger:#b42318;--soft:#eef6f3;--login-bg:url('https://images.steamusercontent.com/ugc/2499024787985471771/CFCF3F379BDA488D0B981CF0F40BBCB346126F4A/?imw=5000&imh=5000&ima=fit&impolicy=Letterbox&imcolor=%23000000&letterbox=false');--card-bg:rgba(255,255,255,.94);--card-border:rgba(255,255,255,.55);--brand-bg:linear-gradient(180deg,rgba(255,255,255,.86) 0%,rgba(247,250,249,.76) 100%);--field-bg:#fff;--label:#475467;--overlay:linear-gradient(135deg,rgba(8,14,21,.56),rgba(18,24,32,.38) 48%,rgba(238,242,246,.18))}
    html[data-theme='dark']{color-scheme:dark;--bg:#0f141b;--panel:#171e27;--text:#eef2f6;--muted:#a6b0bf;--line:#2b3543;--accent:#41b883;--accent-dark:#2f9569;--danger:#f97066;--soft:#143328;--card-bg:rgba(17,24,33,.9);--card-border:rgba(255,255,255,.14);--brand-bg:linear-gradient(180deg,rgba(23,30,39,.88) 0%,rgba(17,24,33,.76) 100%);--field-bg:#111821;--label:#bac4d0;--overlay:linear-gradient(135deg,rgba(3,7,11,.72),rgba(8,14,21,.6) 50%,rgba(15,20,27,.48))}
    *{box-sizing:border-box} body{margin:0;min-height:100vh;background:var(--bg);color:var(--text);font:14px/1.45 Inter,Segoe UI,Arial,sans-serif}
    .login-shell{position:relative;min-height:100vh;display:grid;place-items:center;padding:28px;background-image:var(--login-bg);background-size:cover;background-position:center;background-repeat:no-repeat;overflow:hidden}
    .login-shell:before{content:"";position:absolute;inset:0;background:var(--overlay);backdrop-filter:blur(2px)}
    .login-card{position:relative;z-index:1;width:min(100%,420px);background:var(--card-bg);border:1px solid var(--card-border);border-radius:18px;box-shadow:0 24px 70px rgba(8,14,21,.28);overflow:hidden;backdrop-filter:blur(14px)}
    .brand{padding:24px 26px 18px;border-bottom:1px solid rgba(215,222,232,.35);background:var(--brand-bg)}
    .brand-mark{display:flex;align-items:center;gap:12px;margin-bottom:14px}
    .brand-mark img{width:42px;height:42px;border-radius:12px;background:#fff;border:1px solid var(--line);padding:5px;box-shadow:0 8px 18px rgba(23,32,42,.08)}
    .brand-name{flex:1;font-size:13px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--accent)}
    h1{margin:0;font-size:26px;line-height:1.15;font-weight:760;letter-spacing:0}
    .subtitle{margin:8px 0 0;color:var(--muted)}
    form{padding:24px 26px 26px}
    label{display:block;margin:0 0 7px;font-size:12px;font-weight:700;text-transform:uppercase;color:var(--label)}
    .field{margin:0 0 16px}
    input{width:100%;height:46px;border:1px solid var(--line);border-radius:10px;padding:0 13px;background:var(--field-bg);color:var(--text);font:inherit;outline:none;transition:border-color .15s,box-shadow .15s}
    input:focus{border-color:var(--accent);box-shadow:0 0 0 4px rgba(31,122,92,.14)}
    .notice{margin:0 26px 0;padding:11px 12px;border:1px solid rgba(180,35,24,.18);border-radius:10px;background:#fff4f2;color:var(--danger)}
    button{width:100%;height:46px;border:0;border-radius:10px;background:var(--accent);color:#fff;font:inherit;font-weight:700;cursor:pointer;box-shadow:0 10px 24px rgba(31,122,92,.24);transition:background .15s,transform .15s,box-shadow .15s}
    button:hover{background:var(--accent-dark);box-shadow:0 12px 28px rgba(31,122,92,.28)}
    button:active{transform:translateY(1px)}
    .theme-toggle{width:36px;height:36px;padding:0;border:1px solid rgba(31,122,92,.22);background:rgba(255,255,255,.46);color:var(--accent);box-shadow:none;backdrop-filter:blur(12px)}
    .theme-toggle:before{content:"☾";font-size:18px;line-height:1}
    html[data-theme='dark'] .theme-toggle:before{content:"☀"}
    .theme-toggle:hover{background:rgba(255,255,255,.62);box-shadow:none}
    html[data-theme='dark'] .theme-toggle{background:rgba(8,14,21,.34);border-color:rgba(255,255,255,.18);color:var(--accent)}
    html[data-theme='dark'] .theme-toggle:hover{background:rgba(8,14,21,.54)}
    .footer-note{padding:0 26px 24px;color:var(--muted);font-size:12px;text-align:center}
    @media(max-width:520px){.login-shell{padding:16px}.login-card{border-radius:14px}.brand,form{padding-left:20px;padding-right:20px}.notice{margin-left:20px;margin-right:20px}h1{font-size:23px}}
    """
    body = (
        "<main class='login-shell'><section class='login-card'>"
        "<div class='brand'>"
        f"<div class='brand-mark'><img src='{ICON_URL}' alt=''/><span class='brand-name'>Niko Gate</span><button class='theme-toggle' type='button' data-theme-toggle aria-label='Переключить тему'></button></div>"
        "<h1>Вход в админ-панель</h1>"
        "<p class='subtitle'>Управление пользователями, чатами и заявками бота.</p>"
        "</div>"
        f"{notice}<form method='post' action='{LOGIN_PATH}'>"
        "<div class='field'><label for='username'>Логин</label><input id='username' name='username' autocomplete='username' placeholder='Введите логин' autofocus required/></div>"
        "<div class='field'><label for='password'>Пароль</label><input id='password' name='password' type='password' autocomplete='current-password' placeholder='Введите пароль' required/></div>"
        "<button>Войти</button></form>"
        "<div class='footer-note'>Защищённый доступ к панели администратора</div>"
        "</section></main>"
    )
    return web.Response(text=f"<!doctype html><html lang='ru'><head><meta charset='utf-8'/><meta name='viewport' content='width=device-width,initial-scale=1'/><link rel='icon' href='{ICON_URL}'/><title>Вход</title>{_theme_script()}<style>{css}</style></head><body>{body}</body></html>", content_type="text/html")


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
    if secrets.compare_digest(username, config.web_admin_user) and secrets.compare_digest(password, config.web_admin_pass):
        token = secrets.token_urlsafe(32)
        state["sessions"][token] = {"ip": ip, "expires_at": time.time() + config.web_admin_session_ttl}
        state["failures"].pop(ip, None)
        response = web.HTTPFound(f"{BASE_PATH}/")
        response.set_cookie("admin_session", token, max_age=config.web_admin_session_ttl, httponly=True, samesite="Strict", path=BASE_PATH)
        return response
    _register_failure(state, ip, config.web_admin_max_attempts, config.web_admin_block_seconds)
    return await login_page(request, "Неверный логин или пароль.")


async def logout(request: web.Request) -> web.Response:
    token = request.cookies.get("admin_session")
    if token:
        _auth_state(request)["sessions"].pop(token, None)
    response = web.HTTPFound(LOGIN_PATH)
    response.del_cookie("admin_session", path=BASE_PATH)
    return response


async def home(request: web.Request) -> web.Response:
    db = await _get_db(request)
    users_count = (await db.fetchone("SELECT COUNT(*) AS count FROM users"))["count"]
    dialogs_count = (await db.fetchone("SELECT COUNT(*) AS count FROM conversations"))["count"]
    requests_count = (await db.fetchone("SELECT COUNT(*) AS count FROM access_requests WHERE status = ?", "pending"))["count"]
    logs = await list_recent_actions(db, limit=8)
    rows = [(_escape(x["created_at"]), _escape(_audit_action_description(x)), _escape(x.get("target_id") or "-")) for x in logs]
    body = (
        "<div class='top'><div><h2>Обзор</h2><div class='muted'>Управление ботом, диалогами, заявками и контентом.</div></div>"
        f"<a class='button' href='{BASE_PATH}/chat'>Открыть чат</a></div>"
        "<div class='grid'>"
        f"<div class='card'><div class='muted'>Пользователей</div><div class='stat'>{users_count}</div></div>"
        f"<div class='card'><div class='muted'>Диалоги</div><div class='stat'>{dialogs_count}</div></div>"
        f"<div class='card'><div class='muted'>Новые заявки</div><div class='stat'>{requests_count}</div></div>"
        f"<div class='card'><div class='muted'>Быстро</div><p><a href='{BASE_PATH}/content'>Настроить тексты</a></p></div>"
        "</div><h3>Последние действия</h3>"
        + _table(["Когда", "Действие", "Цель"], rows)
    )
    return _page("Обзор", body)


async def users_page(request: web.Request) -> web.Response:
    db = await _get_db(request)
    query = request.query.get("search") or ""
    users = await list_users(db, limit=100, search=query or None)
    banned_ids = {item["user_id"] for item in await list_bans(db, limit=200)}
    rows = []
    for user in users:
        user_id = user["id"]
        actions = (
            f"<a class='button secondary' href='{BASE_PATH}/chat?user_id={user_id}'>Чат</a> "
            f"<a class='button secondary' href='{BASE_PATH}/users/edit?user_id={user_id}'>Имя</a> "
        )
        if user.get("role") != Role.OWNER.value:
            actions += (
                f"<a class='button secondary' href='{BASE_PATH}/users/permissions?user_id={user_id}'>Права</a> "
                f"<form class='inline' method='post' action='{BASE_PATH}/users/action'><input type='hidden' name='user_id' value='{user_id}'/><select name='action' onchange='this.form.submit()'><option value='set_role:guest' {'selected' if user.get('role') == 'guest' else ''}>Guest</option><option value='set_role:approved' {'selected' if user.get('role') == 'approved' else ''}>Approved</option><option value='set_role:premium' {'selected' if user.get('role') == 'premium' else ''}>Premium</option></select></form>"
                f"<form class='inline' method='post' action='{BASE_PATH}/users/action'><input type='hidden' name='user_id' value='{user_id}'/><input type='hidden' name='action' value='reset'/><button class='secondary'>Лимит</button></form>"
                f"<form class='inline' method='post' action='{BASE_PATH}/users/action'><input type='hidden' name='user_id' value='{user_id}'/><input type='hidden' name='action' value='ban'/><button class='danger'>Бан</button></form>"
                f"<form class='inline' method='post' action='{BASE_PATH}/users/action'><input type='hidden' name='user_id' value='{user_id}'/><input type='hidden' name='action' value='unban'/><button class='secondary'>Разбан</button></form>"
            )
        rows.append((_escape(user_id), _escape(user.get("username") or "-"), _escape(user.get("first_name") or "-"), _escape(user.get("role")), _escape(user.get("guest_messages_sent")), "да" if user_id in banned_ids else "нет", actions))
    body = (
        "<div class='top'><h2>Пользователи</h2></div>"
        f"<form class='toolbar' method='get'><input style='max-width:360px' name='search' value='{_escape(query)}' placeholder='ID, username или имя'/><button>Найти</button></form>"
        + _table(["ID", "Username", "Имя", "Роль", "Guest лимит", "Бан", "Действия"], rows)
    )
    return _page("Пользователи", body)


async def user_permissions_page(request: web.Request) -> web.Response:
    db = await _get_db(request)
    try:
        user_id = int(request.query.get("user_id"))
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="Invalid user_id")
    user = await get_user(db, user_id)
    if not user:
        raise web.HTTPNotFound(text="User not found")
    permissions = await resolve_permissions(db, user_id, Role(user["role"]))
    rows = []
    for permission in Permission:
        checked = "checked" if permission in permissions else ""
        rows.append(
            "<label class='card' style='display:block;margin-bottom:8px'>"
            f"<input style='width:auto' type='checkbox' name='permissions' value='{permission.value}' {checked}/> "
            f"{_escape(permission.value)}</label>"
        )
    body = (
        f"<div class='top'><h2>Права пользователя {user_id}</h2><a class='button secondary' href='{BASE_PATH}/users'>Назад</a></div>"
        f"<form method='post' action='{BASE_PATH}/users/permissions'>"
        f"<input type='hidden' name='user_id' value='{user_id}'/>"
        + "".join(rows)
        + "<button>Сохранить права</button></form>"
    )
    return _page("Права пользователя", body)


async def user_permissions_save(request: web.Request) -> web.Response:
    db = await _get_db(request)
    config = await _get_config(request)
    data = await request.post()
    try:
        user_id = int(data.get("user_id"))
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="Invalid user_id")
    selected = set(data.getall("permissions", []))
    for permission in Permission:
        if permission.value in selected:
            await grant_permission(db, user_id, permission)
        else:
            await revoke_permission(db, user_id, permission)
    await log_action(db, config.owner_id, "web_update_permissions", user_id, ",".join(sorted(selected)))
    raise web.HTTPFound(f"{BASE_PATH}/users/permissions?user_id={user_id}")


async def user_edit_page(request: web.Request) -> web.Response:
    db = await _get_db(request)
    try:
        user_id = int(request.query.get("user_id"))
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="Invalid user_id")
    user = await get_user(db, user_id)
    if not user:
        user = await ensure_manual_user(db, user_id)
    body = (
        f"<div class='top'><h2>Пользователь {user_id}</h2><a class='button secondary' href='{BASE_PATH}/users'>Назад</a></div>"
        f"<section class='card'><form method='post' action='{BASE_PATH}/users/edit'>"
        f"<input type='hidden' name='user_id' value='{user_id}'/>"
        f"<label>Username без @</label><p><input name='username' value='{_escape(user.get('username') or '')}' placeholder='username'/></p>"
        f"<label>Имя</label><p><input name='first_name' value='{_escape(user.get('first_name') or '')}' placeholder='Имя'/></p>"
        f"<label>Фамилия</label><p><input name='last_name' value='{_escape(user.get('last_name') or '')}' placeholder='Фамилия'/></p>"
        "<button>Сохранить</button></form></section>"
    )
    return _page("Пользователь", body)


async def user_edit_save(request: web.Request) -> web.Response:
    db = await _get_db(request)
    config = await _get_config(request)
    data = await request.post()
    try:
        user_id = int(data.get("user_id"))
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="Invalid user_id")
    await ensure_manual_user(db, user_id)
    username = (data.get("username") or "").strip().lstrip("@") or None
    first_name = (data.get("first_name") or "").strip() or None
    last_name = (data.get("last_name") or "").strip() or None
    await update_user_profile(db, user_id, username, first_name, last_name)
    await log_action(db, config.owner_id, "web_update_user_profile", user_id, username)
    raise web.HTTPFound(f"{BASE_PATH}/users/edit?user_id={user_id}")


async def users_action(request: web.Request) -> web.Response:
    db = await _get_db(request)
    config = await _get_config(request)
    data = await request.post()
    try:
        user_id = int(data.get("user_id"))
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="Invalid user_id")
    action = data.get("action", "")
    if action.startswith("set_role:"):
        role = Role(action.split(":", 1)[1])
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


async def chat_page(request: web.Request) -> web.Response:
    db = await _get_db(request)
    dialogs = await list_conversations(db, None, 100)
    user_id_raw = request.query.get("user_id")
    selected_id = int(user_id_raw) if user_id_raw and user_id_raw.isdigit() else (dialogs[0]["user_id"] if dialogs else None)
    if selected_id:
        await ensure_manual_user(db, selected_id)
    messages = await list_user_messages(db, selected_id, 80) if selected_id else []
    selected_user = await get_user(db, selected_id) if selected_id else None
    people = "".join(
        f"<a class='button {'secondary' if d['user_id'] != selected_id else ''}' href='{BASE_PATH}/chat?user_id={d['user_id']}'>@{_escape(d.get('username') or d['user_id'])}</a>"
        for d in dialogs
    )
    bubbles = ""
    for item in reversed(messages):
        owner = item["direction"] == "owner_to_user"
        content = _escape(item.get("content") or f"[{item.get('message_type')}]")
        bubbles += f"<div class='msg {'owner' if owner else ''}'><div class='meta'>{_escape(item['created_at'])} · {'бот' if owner else 'пользователь'} · {_escape(item.get('message_type'))}</div>{content}</div>"
    selected_value = _escape(selected_id or "")
    error = request.query.get("error") or ""
    notice = f"<div class='card' style='border-color:#f5c2c7;color:#842029;background:#fff5f5'>{_escape(error)}</div>" if error else ""
    empty_people = '<span class="muted">Диалогов пока нет</span>'
    empty_chat = '<div class="muted">История пуста. Отправьте первое сообщение.</div>'
    status_actions = ""
    if selected_id:
        status_actions = (
            f"<form class='inline' method='post' action='{BASE_PATH}/dialogs/status'>"
            f"<input type='hidden' name='user_id' value='{selected_id}'/>"
            "<input type='hidden' name='status' value='active'/><button class='secondary'>Активный</button></form>"
            f"<form class='inline' method='post' action='{BASE_PATH}/dialogs/status'>"
            f"<input type='hidden' name='user_id' value='{selected_id}'/>"
            "<input type='hidden' name='status' value='archived'/><button class='secondary'>В архив</button></form>"
        )
    body = (
        "<div class='top'><div><h2>Чат от имени бота</h2><div class='muted'>Можно выбрать существующий диалог или указать Telegram ID вручную.</div></div></div>"
        f"{notice}"
        "<div class='split'><section class='card'>"
        f"<form method='get' action='{BASE_PATH}/chat'><label>Telegram ID</label><div class='toolbar'><input name='user_id' value='{selected_value}' placeholder='123456789'/><button>Открыть</button></div></form>"
        f"<form method='post' action='{BASE_PATH}/users/edit'><input type='hidden' name='user_id' value='{selected_value}'/><label>Username</label><p><input name='username' value='{_escape((selected_user or {}).get('username') or '')}' placeholder='username'/></p><label>Имя</label><p><input name='first_name' value='{_escape((selected_user or {}).get('first_name') or '')}' placeholder='Имя'/></p><label>Фамилия</label><p><input name='last_name' value='{_escape((selected_user or {}).get('last_name') or '')}' placeholder='Фамилия'/></p><button class='secondary'>Сохранить имя</button></form>"
        f"<div class='toolbar'>{status_actions}</div>"
        f"<div class='toolbar'>{people or empty_people}</div></section>"
        "<section class='card'><div class='chat'>"
        f"{bubbles or empty_chat}</div>"
        f"<form method='post' enctype='multipart/form-data' action='{BASE_PATH}/chat/send' style='margin-top:14px'>"
        f"<input type='hidden' name='user_id' value='{selected_value}'/>"
        "<label>Сообщение</label><textarea name='text' placeholder='Текст сообщения'></textarea>"
        "<div class='toolbar'><select name='file_kind' style='max-width:180px'><option value='document'>Файл</option><option value='photo'>Фото</option><option value='video'>Видео</option></select><input type='file' name='file'/><button>Отправить</button></div>"
        "</form></section></div>"
    )
    return _page("Чат", body)


async def chat_send(request: web.Request) -> web.Response:
    db = await _get_db(request)
    bot = await _get_bot(request)
    config = await _get_config(request)
    data = await request.post()
    try:
        user_id = int(data.get("user_id"))
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="Укажите Telegram ID")
    text = (data.get("text") or "").strip()
    file = data.get("file")
    file_kind = data.get("file_kind") or "document"
    await ensure_manual_user(db, user_id)
    try:
        if isinstance(file, FileField) and file.filename:
            payload = BufferedInputFile(file.file.read(), filename=file.filename)
            caption = text or None
            if file_kind == "photo":
                sent = await bot.send_photo(user_id, payload, caption=caption)
                message_type = "photo"
            elif file_kind == "video":
                sent = await bot.send_video(user_id, payload, caption=caption)
                message_type = "video"
            else:
                sent = await bot.send_document(user_id, payload, caption=caption)
                message_type = "document"
            content = text or file.filename
        elif text:
            sent = await bot.send_message(user_id, text)
            message_type = "text"
            content = text
        else:
            raise web.HTTPBadRequest(text="Нужен текст или файл")
    except TelegramAPIError as exc:
        raise web.HTTPBadRequest(text=f"Telegram не принял отправку: {exc}") from exc
    await record_message(db, user_id, "owner_to_user", message_type, sent.message_id, sent.message_id, content)
    await touch_conversation(db, user_id)
    await log_action(db, config.owner_id, "web_send_message", user_id, message_type)
    raise web.HTTPFound(f"{BASE_PATH}/chat?user_id={user_id}")


async def requests_page(request: web.Request) -> web.Response:
    db = await _get_db(request)
    status = request.query.get("status")
    requests = await list_requests(db, status=status, limit=100)
    rows = []
    for item in requests:
        req_id = item["id"]
        actions = (
            f"<form class='inline' method='post' action='{BASE_PATH}/requests/action'><input type='hidden' name='request_id' value='{req_id}'/><input type='hidden' name='action' value='approve'/><button>Approved</button></form>"
            f"<form class='inline' method='post' action='{BASE_PATH}/requests/action'><input type='hidden' name='request_id' value='{req_id}'/><input type='hidden' name='action' value='premium'/><button>Premium</button></form>"
            f"<form class='inline' method='post' action='{BASE_PATH}/requests/action'><input type='hidden' name='request_id' value='{req_id}'/><input type='hidden' name='action' value='reject'/><button class='secondary'>Отклонить</button></form>"
            f"<form class='inline' method='post' action='{BASE_PATH}/requests/action'><input type='hidden' name='request_id' value='{req_id}'/><input type='hidden' name='action' value='ban'/><button class='danger'>Бан</button></form>"
            f"<a class='button secondary' href='{BASE_PATH}/chat?user_id={item['user_id']}'>Ответить</a>"
        )
        rows.append((_escape(req_id), _escape(item.get("user_id")), _escape(item.get("request_type")), _escape(item.get("status")), _escape(item.get("created_at")), _escape(item.get("message") or "-"), actions))
    body = "<div class='top'><h2>Заявки</h2></div><div class='toolbar'>" + f"<a href='{BASE_PATH}/requests'>Все</a><a href='{BASE_PATH}/requests?status=pending'>Pending</a><a href='{BASE_PATH}/requests?status=approved'>Approved</a><a href='{BASE_PATH}/requests?status=rejected'>Rejected</a></div>" + _table(["ID", "User", "Тип", "Статус", "Создано", "Сообщение", "Действия"], rows)
    return _page("Заявки", body)


async def requests_action(request: web.Request) -> web.Response:
    db = await _get_db(request)
    config = await _get_config(request)
    data = await request.post()
    req_id = int(data.get("request_id"))
    request_row = await get_request(db, req_id)
    if not request_row:
        raise web.HTTPNotFound(text="Request not found")
    user_id = request_row["user_id"]
    action = data.get("action", "")
    if action == "approve":
        await set_role(db, user_id, Role.APPROVED)
        await reset_guest_messages(db, user_id)
        await resolve_request(db, req_id, "approved", config.owner_id, None)
    elif action == "premium":
        await set_role(db, user_id, Role.PREMIUM)
        await reset_guest_messages(db, user_id)
        await resolve_request(db, req_id, "approved", config.owner_id, "premium")
    elif action == "reject":
        await resolve_request(db, req_id, "rejected", config.owner_id, None)
    elif action == "ban":
        await ban_user(db, user_id, config.owner_id, "request")
        await resolve_request(db, req_id, "rejected", config.owner_id, "banned")
    else:
        raise web.HTTPBadRequest(text="Invalid action")
    await log_action(db, config.owner_id, f"web_request_{action}", user_id, str(req_id))
    raise web.HTTPFound(f"{BASE_PATH}/requests")


async def sections_page(request: web.Request) -> web.Response:
    db = await _get_db(request)
    await ensure_default_sections(db)
    sections = await list_sections(db, include_inactive=True)
    rows = []
    for section in sections:
        sec_id = section["id"]
        image_count = await count_section_images(db, sec_id)
        actions = f"<a class='button secondary' href='{BASE_PATH}/sections/edit?section_id={sec_id}'>Изменить</a> <form class='inline' method='post' action='{BASE_PATH}/sections/toggle'><input type='hidden' name='section_id' value='{sec_id}'/><input type='hidden' name='is_active' value='{'0' if section['is_active'] else '1'}'/><button>{'Отключить' if section['is_active'] else 'Включить'}</button></form> <form class='inline' method='post' action='{BASE_PATH}/sections/delete'><input type='hidden' name='section_id' value='{sec_id}'/><button class='danger' onclick=\"return confirm('Удалить раздел и все его изображения?')\">Удалить</button></form>"
        rows.append((
            _escape(sec_id),
            _escape(section.get("title")),
            _escape(section_access_label(section.get("access_role"))),
            _escape(image_count),
            "да" if section.get("is_active") else "нет",
            actions,
        ))
    role_select = (
        "<select name='access_role'>"
        "<option value='guest'>Guest и выше</option>"
        "<option value='approved'>Approved и выше</option>"
        "<option value='premium'>Premium и владелец</option>"
        "</select>"
    )
    add_form = f"<section class='card'><h3>Новый раздел</h3><form method='post' enctype='multipart/form-data' action='{BASE_PATH}/sections/add'><p><input name='title' placeholder='Название' required/></p><p><textarea name='content' placeholder='Контент'></textarea></p><label>Доступен для ролей</label><p>{role_select}</p><label>Изображения</label><p><input type='file' name='images' accept='image/*' multiple/></p><p class='muted'>Можно добавить от 1 до {MAX_SECTION_IMAGES} изображений или оставить раздел без изображений.</p><button>Добавить</button></form></section>"
    body = "<div class='top'><h2>Разделы</h2></div>" + _table(["ID", "Название", "Доступ", "Изображения", "Активен", "Действия"], rows) + add_form
    return _page("Разделы", body)


async def sections_add(request: web.Request) -> web.Response:
    db = await _get_db(request)
    data = await request.post()
    title = (data.get("title") or "").strip()
    if not title:
        raise web.HTTPBadRequest(text="Title required")
    section_id = await add_section(
        db,
        title,
        (data.get("content") or "").strip(),
        data.get("access_role") or "guest",
    )
    await _save_section_image_uploads(db, section_id, data.getall("images", []))
    raise web.HTTPFound(f"{BASE_PATH}/sections")


async def sections_edit(request: web.Request) -> web.Response:
    db = await _get_db(request)
    sec_id = int(request.query.get("section_id"))
    section = await get_section(db, sec_id)
    if not section:
        raise web.HTTPNotFound(text="Section not found")
    access_role = section.get("access_role") or ("premium" if section.get("is_premium") else "guest")
    role_select = (
        "<select name='access_role'>"
        f"<option value='guest' {'selected' if access_role == 'guest' else ''}>Guest и выше</option>"
        f"<option value='approved' {'selected' if access_role == 'approved' else ''}>Approved и выше</option>"
        f"<option value='premium' {'selected' if access_role == 'premium' else ''}>Premium и владелец</option>"
        "</select>"
    )
    images = await list_section_images(db, sec_id)
    image_count = len(images)
    image_items = ""
    delete_forms = ""
    replace_forms = ""
    for image in images:
        image_id = int(image["id"])
        image_path = Path(image.get("file_path") or "")
        image_exists = image_path.is_file()
        image_version = image_path.stat().st_mtime_ns if image_exists else ""
        preview = f"{BASE_PATH}/sections/image?image_id={image_id}&v={image_version}" if image_exists else SECTION_IMAGE_FALLBACK_URL
        missing_note = "" if image_exists else "<p class='muted'>Файл не найден, показан шаблон.</p>"
        image_items += (
            "<div class='card'>"
            f"<img src='{preview}' alt='' style='width:100%;max-width:220px;height:140px;object-fit:cover;border-radius:8px;border:1px solid var(--line)'/>"
            f"<p class='muted'>{_escape(image.get('original_name') or Path(image.get('file_path') or '').name)}</p>"
            f"{missing_note}"
            f"<label>Порядок</label><input type='number' min='1' max='{MAX_SECTION_IMAGES}' name='order_{image_id}' value='{_escape(image.get('sort_order'))}' form='section-image-order'/>"
            f"<label>Заменить</label><p><input type='file' name='image' accept='image/*' form='section-image-replace-{image_id}' onchange=\"this.closest('.card').querySelector('[data-replace-button]').style.display=this.files.length?'inline-flex':'none'\"/></p>"
            f"<p><button data-replace-button style='display:none' form='section-image-replace-{image_id}'>Заменить</button></p>"
            f"<p><button class='danger' form='section-image-delete-{image_id}' onclick=\"return confirm('Удалить изображение?')\">Удалить</button></p>"
            "</div>"
        )
        delete_forms += (
            f"<form id='section-image-delete-{image_id}' method='post' action='{BASE_PATH}/sections/images/delete'>"
            f"<input type='hidden' name='image_id' value='{image_id}'/>"
            f"<input type='hidden' name='section_id' value='{sec_id}'/>"
            "</form>"
        )
        replace_forms += (
            f"<form id='section-image-replace-{image_id}' method='post' enctype='multipart/form-data' action='{BASE_PATH}/sections/images/replace'>"
            f"<input type='hidden' name='image_id' value='{image_id}'/>"
            f"<input type='hidden' name='section_id' value='{sec_id}'/>"
            "</form>"
        )
    empty_images = '<p class="muted">Изображений пока нет.</p>'
    images_block = (
        f"<section class='card'><h3>Изображения</h3>"
        f"<p class='muted'>Сейчас: {image_count} из {MAX_SECTION_IMAGES}. Можно не использовать изображения вообще.</p>"
        f"<form method='post' enctype='multipart/form-data' action='{BASE_PATH}/sections/images/add'>"
        f"<input type='hidden' name='section_id' value='{sec_id}'/>"
        "<label>Добавить изображения</label><p><input type='file' name='images' accept='image/*' multiple onchange=\"this.form.querySelector('[data-upload-button]').style.display=this.files.length?'inline-flex':'none'\"/></p>"
        "<button data-upload-button style='display:none'>Загрузить</button></form>"
        f"<form id='section-image-order' method='post' action='{BASE_PATH}/sections/images/order'>"
        f"<input type='hidden' name='section_id' value='{sec_id}'/>"
        f"<div class='grid' style='margin-top:14px'>{image_items or empty_images}</div>"
        f"{'<p><button>Сохранить порядок</button></p>' if images else ''}</form>{delete_forms}{replace_forms}</section>"
    )
    body = f"<div class='top'><h2>Редактировать раздел</h2></div><section class='card'><form method='post' action='{BASE_PATH}/sections/update'><input type='hidden' name='section_id' value='{sec_id}'/><p><input name='title' value='{_escape(section.get('title'))}' required/></p><p><textarea name='content'>{_escape(section.get('content') or '')}</textarea></p><label>Доступен для ролей</label><p>{role_select}</p><button>Сохранить</button></form></section>{images_block}"
    return _page("Редактировать раздел", body)


async def sections_update(request: web.Request) -> web.Response:
    db = await _get_db(request)
    data = await request.post()
    await update_section(db, int(data.get("section_id")), (data.get("title") or "").strip(), (data.get("content") or "").strip(), data.get("access_role") or "guest")
    raise web.HTTPFound(f"{BASE_PATH}/sections")


async def sections_image(request: web.Request) -> web.StreamResponse:
    db = await _get_db(request)
    image_id = int(request.query.get("image_id"))
    image = await get_section_image(db, image_id)
    if not image:
        raise web.HTTPNotFound(text="Image not found")
    path = Path(image["file_path"])
    if not path.is_file():
        raise web.HTTPFound(SECTION_IMAGE_FALLBACK_URL)
    return web.FileResponse(path, headers={"Cache-Control": "no-store"})


async def sections_images_add(request: web.Request) -> web.Response:
    db = await _get_db(request)
    data = await request.post()
    section_id = int(data.get("section_id"))
    section = await get_section(db, section_id)
    if not section:
        raise web.HTTPNotFound(text="Section not found")
    await _save_section_image_uploads(db, section_id, data.getall("images", []))
    raise web.HTTPFound(f"{BASE_PATH}/sections/edit?section_id={section_id}")


async def sections_images_order(request: web.Request) -> web.Response:
    db = await _get_db(request)
    data = await request.post()
    section_id = int(data.get("section_id"))
    image_orders: dict[int, int] = {}
    for key, value in data.items():
        if not key.startswith("order_"):
            continue
        try:
            image_orders[int(key.removeprefix("order_"))] = int(value)
        except (TypeError, ValueError):
            continue
    await update_section_images_order(db, section_id, image_orders)
    raise web.HTTPFound(f"{BASE_PATH}/sections/edit?section_id={section_id}")


async def sections_images_replace(request: web.Request) -> web.Response:
    db = await _get_db(request)
    data = await request.post()
    section_id = int(data.get("section_id"))
    image_id = int(data.get("image_id"))
    upload = data.get("image")
    if not isinstance(upload, FileField) or not upload.filename:
        raise web.HTTPFound(f"{BASE_PATH}/sections/edit?section_id={section_id}")
    path = _save_section_image_file(upload)
    if not path:
        raise web.HTTPFound(f"{BASE_PATH}/sections/edit?section_id={section_id}")
    old_image = await update_section_image_file(
        db,
        image_id,
        str(path),
        upload.filename,
    )
    if old_image:
        _remove_file(old_image.get("file_path"))
        await update_section_images_order(db, section_id, {})
    else:
        _remove_file(str(path))
    raise web.HTTPFound(f"{BASE_PATH}/sections/edit?section_id={section_id}")


async def sections_images_delete(request: web.Request) -> web.Response:
    db = await _get_db(request)
    data = await request.post()
    section_id = int(data.get("section_id"))
    image = await delete_section_image(db, int(data.get("image_id")))
    if image:
        _remove_file(image.get("file_path"))
        await update_section_images_order(db, section_id, {})
    raise web.HTTPFound(f"{BASE_PATH}/sections/edit?section_id={section_id}")


async def sections_delete(request: web.Request) -> web.Response:
    db = await _get_db(request)
    config = await _get_config(request)
    data = await request.post()
    section_id = int(data.get("section_id"))
    images = await list_section_images(db, section_id)
    section = await delete_section(db, section_id)
    if section:
        for image in images:
            _remove_file(image.get("file_path"))
        await log_action(
            db,
            config.owner_id,
            "web_delete_section",
            section_id,
            section.get("title"),
        )
    raise web.HTTPFound(f"{BASE_PATH}/sections")


async def sections_toggle(request: web.Request) -> web.Response:
    db = await _get_db(request)
    data = await request.post()
    await toggle_section(db, int(data.get("section_id")), data.get("is_active") == "1")
    raise web.HTTPFound(f"{BASE_PATH}/sections")


async def content_page(request: web.Request) -> web.Response:
    db = await _get_db(request)
    keys = ["start_text", "guest_limit_reached", "basic_info", "full_info", "basic_contacts", "full_contacts", "music_info"]
    labels = {
        "start_text": "Приветствие (все роли)",
        "guest_limit_reached": "Лимит гостя (Guest)",
        "basic_info": "Базовая информация (Guest, Approved)",
        "full_info": "Полная информация (Premium, Owner)",
        "basic_contacts": "Базовые контакты (Approved)",
        "full_contacts": "Полные контакты (Premium, Owner)",
        "music_info": "Музыка (Premium, Owner)",
    }
    values = await get_settings(db, keys)
    fields = "".join(f"<label>{labels[key]}</label><textarea name='{key}'>{_escape(values.get(key) or '')}</textarea>" for key in keys)
    role_hint = (
        "<section class='card'><h3>Доступ по ролям</h3>"
        "<p class='muted'>Базовая информация показывается гостям и всем старшим ролям. "
        "Полная информация, полные контакты и музыка доступны Premium и владельцу. "
        "Базовые контакты доступны Approved и выше.</p></section>"
    )
    body = f"<div class='top'><h2>Контент и настройки текстов</h2></div>{role_hint}<section class='card'><form method='post' action='{BASE_PATH}/content/save'>{fields}<p><button>Сохранить</button></p></form></section>"
    return _page("Контент", body)


async def content_save(request: web.Request) -> web.Response:
    db = await _get_db(request)
    data = await request.post()
    for key in ("start_text", "guest_limit_reached", "basic_info", "full_info", "basic_contacts", "full_contacts", "music_info"):
        await set_setting(db, key, (data.get(key) or "").strip())
    raise web.HTTPFound(f"{BASE_PATH}/content")


async def data_page(request: web.Request) -> web.Response:
    db = await _get_db(request)
    status = request.query.get("status")
    messages = {
        "restored": ("ok", "База данных восстановлена из загруженного файла."),
        "missing_file": ("error", "Выберите файл базы данных для восстановления."),
        "invalid": ("error", "Файл не похож на резервную копию этой базы данных."),
        "failed": ("error", "Не удалось восстановить базу данных. Текущая база оставлена без изменений."),
    }
    notice = ""
    if status in messages:
        kind, text = messages[status]
        notice = f"<section class='card'><strong>{'Готово' if kind == 'ok' else 'Ошибка'}.</strong> {_escape(text)}</section>"
    db_path = Path(db.path)
    size = db_path.stat().st_size if db_path.exists() else 0
    image_count_row = await db.fetchone("SELECT COUNT(1) as count FROM section_images")
    image_record_count = int(image_count_row["count"]) if image_count_row else 0
    image_files = _section_image_files()
    image_files_size = sum(path.stat().st_size for path in image_files)
    body = (
        "<div class='top'><div><h2>Данные и резервные копии</h2>"
        "<div class='muted'>Ручное сохранение и восстановление файла базы данных бота.</div></div></div>"
        f"{notice}"
        "<section class='grid'>"
        f"<div class='card'><div class='muted'>Файл базы</div><div class='stat'>{_escape(db_path.name)}</div><div class='muted'>{_escape(db_path)}</div></div>"
        f"<div class='card'><div class='muted'>Размер</div><div class='stat'>{size // 1024} КБ</div></div>"
        f"<div class='card'><div class='muted'>Изображения разделов</div><div class='stat'>{len(image_files)}</div><div class='muted'>Записей в базе: {image_record_count}. Размер файлов: {image_files_size // 1024} КБ.</div></div>"
        "</section>"
        "<section class='card'><h3>Скачать резервную копию</h3>"
        "<p class='muted'>Будет создан консистентный SQLite-снимок текущей базы со всеми данными бота.</p>"
        f"<p><a class='button' href='{BASE_PATH}/data/export'>Скачать базу данных</a></p></section>"
        "<section class='card'><h3>Скачать изображения</h3>"
        "<p class='muted'>Архив включает файлы из папки изображений разделов. Записи базы без файла в архив не попадут.</p>"
        f"<p><a class='button' href='{BASE_PATH}/data/images/export'>Скачать архив изображений</a></p></section>"
        "<section class='card'><h3>Восстановить из файла</h3>"
        "<p class='muted'>Загруженный файл пройдет проверку. После успешной проверки текущая база будет заменена выбранной копией.</p>"
        f"<form method='post' enctype='multipart/form-data' action='{BASE_PATH}/data/restore'>"
        "<p><input type='file' name='backup' accept='.db,.sqlite,.sqlite3,application/octet-stream' required/></p>"
        "<p><button class='danger' onclick=\"return confirm('Текущая база данных будет заменена загруженным файлом. Продолжить?')\">Восстановить базу данных</button></p>"
        "</form></section>"
    )
    return _page("Данные", body)


async def data_images_export(request: web.Request) -> web.Response:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    filename = f"niko-gate-section-images-{timestamp}.zip"
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as temp_file:
            temp_path = Path(temp_file.name)
        with zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in _section_image_files():
                archive.write(path, f"section_images/{path.name}")
        payload = temp_path.read_bytes()
    finally:
        if temp_path and temp_path.exists():
            temp_path.unlink()
    return web.Response(
        body=payload,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
        content_type="application/zip",
    )


async def data_export(request: web.Request) -> web.Response:
    db = await _get_db(request)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    filename = f"niko-gate-backup-{timestamp}.db"
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as temp_file:
            temp_path = Path(temp_file.name)
        await db.backup_to(temp_path)
        payload = temp_path.read_bytes()
    finally:
        if temp_path and temp_path.exists():
            temp_path.unlink()
    return web.Response(
        body=payload,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
        content_type="application/vnd.sqlite3",
    )


async def data_restore(request: web.Request) -> web.Response:
    db = await _get_db(request)
    config = await _get_config(request)
    data = await request.post()
    upload = data.get("backup")
    if not isinstance(upload, FileField) or not upload.filename:
        raise web.HTTPFound(f"{BASE_PATH}/data?status=missing_file")

    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as temp_file:
            temp_path = Path(temp_file.name)
            while chunk := upload.file.read(1024 * 1024):
                temp_file.write(chunk)
        await db.replace_from(temp_path)
        await log_action(db, config.owner_id, "web_restore_database", None, upload.filename)
    except ValueError:
        raise web.HTTPFound(f"{BASE_PATH}/data?status=invalid")
    except Exception:
        raise web.HTTPFound(f"{BASE_PATH}/data?status=failed")
    finally:
        if temp_path and temp_path.exists():
            temp_path.unlink()

    raise web.HTTPFound(f"{BASE_PATH}/data?status=restored")


async def logs_page(request: web.Request) -> web.Response:
    db = await _get_db(request)
    query = request.query.get("q") or ""
    logs = await list_recent_actions(db, limit=200, search=query or None)
    rows = [
        (
            _escape(row.get("created_at")),
            _escape(row.get("actor_id")),
            _escape(_audit_action_description(row)),
            _escape(row.get("target_id") or "-"),
            _escape(row.get("details") or "-"),
        )
        for row in logs
    ]
    export_query = f"?q={quote(query)}" if query else ""
    body = (
        "<div class='top'><h2>Логи</h2></div>"
        f"<form class='toolbar' method='get' action='{BASE_PATH}/logs'>"
        f"<input style='max-width:360px' name='q' value='{_escape(query)}' placeholder='Поиск по логам'/>"
        "<button>Найти</button>"
        f"<a class='button secondary' href='{BASE_PATH}/logs'>Сбросить</a>"
        f"<a class='button secondary' href='{BASE_PATH}/logs/export{export_query}'>Скачать логи</a>"
        "</form>"
        f"<form class='toolbar' method='post' action='{BASE_PATH}/logs/clear'>"
        "<button class='danger' onclick=\"return confirm('Удалить все логи?')\">Очистить логи</button>"
        "</form>"
        + (
            _table(["Когда", "Админ", "Событие", "Цель", "Детали"], rows)
            if rows
            else "<section class='card'><div class='muted'>Логи не найдены.</div></section>"
        )
    )
    return _page("Логи", body)


async def logs_export(request: web.Request) -> web.Response:
    db = await _get_db(request)
    query = request.query.get("q") or ""
    logs = await list_recent_actions(db, limit=10000, search=query or None)
    output = io.StringIO()
    writer = csv.writer(output, delimiter=";")
    writer.writerow(["Когда", "Админ", "Событие", "Код действия", "Цель", "Детали"])
    for row in logs:
        writer.writerow(
            [
                row.get("created_at") or "",
                row.get("actor_id") or "",
                _audit_action_description(row),
                row.get("action") or "",
                row.get("target_id") or "",
                row.get("details") or "",
            ]
        )
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return web.Response(
        body=output.getvalue().encode("utf-8-sig"),
        headers={
            "Content-Disposition": f'attachment; filename="niko-gate-logs-{timestamp}.csv"',
            "Cache-Control": "no-store",
        },
        content_type="text/csv",
    )


async def logs_clear(request: web.Request) -> web.Response:
    db = await _get_db(request)
    await clear_actions(db)
    raise web.HTTPFound(f"{BASE_PATH}/logs")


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
    await ensure_manual_user(db, user_id)
    await set_status(db, user_id, status)
    await log_action(db, config.owner_id, f"web_set_dialog_{status}", user_id, None)
    raise web.HTTPFound(f"{BASE_PATH}/chat?user_id={user_id}")


async def search_page(request: web.Request) -> web.Response:
    db = await _get_db(request)
    query = request.query.get("q") or ""
    rows = []
    if query:
        rows = [(_escape(item.get("created_at")), _escape(item.get("user_id")), _escape(item.get("content") or "")) for item in await list_messages_global(db, 50, query)]
    body = f"<div class='top'><h2>Поиск по сообщениям</h2></div><form class='toolbar' method='get'><input style='max-width:360px' name='q' value='{_escape(query)}' placeholder='Текст'/><button>Найти</button></form>" + (_table(["Когда", "User", "Контент"], rows) if rows else "")
    return _page("Поиск", body)


def create_admin_app(db: Database, config: Config, bot: Bot) -> web.Application:
    app = web.Application(client_max_size=64 * 1024**2)
    app["db"] = db
    app["config"] = config
    app["bot"] = bot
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
    app.router.add_get(f"{BASE_PATH}/users/edit", user_edit_page)
    app.router.add_post(f"{BASE_PATH}/users/edit", user_edit_save)
    app.router.add_post(f"{BASE_PATH}/users/action", users_action)
    app.router.add_get(f"{BASE_PATH}/users/permissions", user_permissions_page)
    app.router.add_post(f"{BASE_PATH}/users/permissions", user_permissions_save)
    app.router.add_get(f"{BASE_PATH}/chat", chat_page)
    app.router.add_post(f"{BASE_PATH}/chat/send", chat_send)
    app.router.add_post(f"{BASE_PATH}/dialogs/status", dialogs_status)
    app.router.add_get(f"{BASE_PATH}/requests", requests_page)
    app.router.add_post(f"{BASE_PATH}/requests/action", requests_action)
    app.router.add_get(f"{BASE_PATH}/sections", sections_page)
    app.router.add_post(f"{BASE_PATH}/sections/add", sections_add)
    app.router.add_get(f"{BASE_PATH}/sections/edit", sections_edit)
    app.router.add_post(f"{BASE_PATH}/sections/update", sections_update)
    app.router.add_get(f"{BASE_PATH}/sections/image", sections_image)
    app.router.add_post(f"{BASE_PATH}/sections/images/add", sections_images_add)
    app.router.add_post(f"{BASE_PATH}/sections/images/order", sections_images_order)
    app.router.add_post(f"{BASE_PATH}/sections/images/replace", sections_images_replace)
    app.router.add_post(f"{BASE_PATH}/sections/images/delete", sections_images_delete)
    app.router.add_post(f"{BASE_PATH}/sections/delete", sections_delete)
    app.router.add_post(f"{BASE_PATH}/sections/toggle", sections_toggle)
    app.router.add_get(f"{BASE_PATH}/content", content_page)
    app.router.add_post(f"{BASE_PATH}/content/save", content_save)
    app.router.add_get(f"{BASE_PATH}/data", data_page)
    app.router.add_get(f"{BASE_PATH}/data/export", data_export)
    app.router.add_get(f"{BASE_PATH}/data/images/export", data_images_export)
    app.router.add_post(f"{BASE_PATH}/data/restore", data_restore)
    app.router.add_get(f"{BASE_PATH}/logs", logs_page)
    app.router.add_get(f"{BASE_PATH}/logs/export", logs_export)
    app.router.add_post(f"{BASE_PATH}/logs/clear", logs_clear)
    app.router.add_get(f"{BASE_PATH}/dialogs", chat_page)
    app.router.add_get(f"{BASE_PATH}/search", search_page)
    return app
