from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web

from app.config import Config, load_config
from app.database.db import Database
from app.handlers import admin, relay, start, user_menu
from app.logging.setup import setup_logging
from app.middlewares.antispam import RateLimitMiddleware
from app.middlewares.ban import BanMiddleware
from app.middlewares.db import DbMiddleware
from app.middlewares.user import UserMiddleware
from app.web.admin import create_admin_app


async def _start_polling(bot: Bot, dp: Dispatcher, config: Config) -> None:
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


async def _start_webhook(bot: Bot, dp: Dispatcher, config: Config) -> None:
    webhook_url = config.webhook_url
    if not webhook_url:
        raise RuntimeError("WEBHOOK_URL is required for webhook mode.")

    try:
        await bot.set_webhook(
            url=f"{webhook_url.rstrip('/')}{config.webhook_path}",
            allowed_updates=dp.resolve_used_update_types(),
        )
    except TelegramBadRequest as exc:
        raise RuntimeError(f"Failed to set webhook: {exc}") from exc

    app = web.Application()
    SimpleRequestHandler(dispatcher=dp, bot=bot).register(
        app, path=config.webhook_path
    )
    setup_application(app, dp, bot=bot)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host=config.webhook_host, port=config.webhook_port)
    await site.start()

    logging.getLogger(__name__).info(
        "Webhook server started on %s:%s",
        config.webhook_host,
        config.webhook_port,
    )

    while True:
        await asyncio.sleep(3600)


async def _start_admin_server(db: Database, config: Config, bot: Bot) -> web.AppRunner:
    admin_app = create_admin_app(db, config, bot)
    runner = web.AppRunner(admin_app)
    await runner.setup()
    site = web.TCPSite(
        runner, host=config.web_admin_host, port=config.web_admin_port
    )
    await site.start()
    logging.getLogger(__name__).info(
        "Admin web started on %s:%s",
        config.web_admin_host,
        config.web_admin_port,
    )
    return runner


async def main() -> None:
    config = load_config()
    setup_logging(config.log_level)

    # Ensure all required directories exist
    required_dirs = [
        Path(config.database_path).parent,  # data/
        Path("logs"),
        Path("other"),
    ]
    for directory in required_dirs:
        directory.mkdir(parents=True, exist_ok=True)
        logger = logging.getLogger(__name__)
        logger.debug(f"Ensured directory exists: {directory.absolute()}")

    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML)
    )
    db = Database(config.database_path)
    await db.connect()
    await db.init_schema()

    dp = Dispatcher()
    dp["config"] = config
    dp.update.middleware(DbMiddleware(db))
    dp.update.middleware(UserMiddleware(config.owner_id))
    dp.update.middleware(BanMiddleware())
    dp.message.middleware(RateLimitMiddleware(config.rate_limit, config.rate_period))

    dp.include_router(admin.router)
    dp.include_router(start.router)
    dp.include_router(user_menu.router)
    dp.include_router(relay.router)

    admin_runner: web.AppRunner | None = None
    try:
        admin_runner = await _start_admin_server(db, config, bot)
        if config.webhook_url:
            await _start_webhook(bot, dp, config)
        else:
            await _start_polling(bot, dp, config)
    finally:
        if admin_runner:
            await admin_runner.cleanup()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
