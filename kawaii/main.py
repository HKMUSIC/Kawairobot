from __future__ import annotations

import asyncio
import logging
import warnings

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import ErrorEvent

from .config import get_config
from .db import init_firestore
from .handlers import arcade_h, chat_h, chess_h, mod_h, owner_h, smart_h, user_h, welcome_h
from .services import chatlog
from .middlewares import MaintenanceMiddleware, ProtectionMiddleware, ThrottleMiddleware, TrackerMiddleware
from .services import quiz  # noqa: F401  (registers scheduler jobs)
from .fonts import sc
from .services.scheduler import scheduler_loop

warnings.filterwarnings("ignore", message="Detected filter using positional arguments")
log = logging.getLogger("kawaii")


async def _firestore_check() -> None:
    """Fail loudly (with a reason) instead of hanging silently when Firestore is unreachable."""
    from .db import col
    try:
        await asyncio.wait_for(col("owner_settings").document("global").get(timeout=15), timeout=20)
        log.info("Firestore OK")
    except Exception:
        log.exception("FIRESTORE CHECK FAILED - bot /start etc. will hang. Check FIREBASE_CREDENTIALS_JSON/PATH, "
                      "project id, and that a Firestore database (Native mode) is created in Firebase Console")
        raise


async def amain() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
    log.info("Starting KAWAII...")
    cfg = get_config()
    logging.getLogger().setLevel(cfg.log_level)
    init_firestore(cfg)
    await _firestore_check()
    bot = Bot(cfg.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True))
    dp = Dispatcher()

    @dp.errors()
    async def on_error(ev: ErrorEvent) -> bool:
        log.error("handler error", exc_info=ev.exception)
        text = sc("⚠️ Something went wrong. Please try again in a moment.")
        if "requires an index" in str(ev.exception):
            text = sc("⚠️ The database index is still building. Try again in a few minutes.")
        try:
            u = ev.update
            if u.callback_query:
                await u.callback_query.answer(text, show_alert=True)
            elif u.message:
                await u.message.answer(text)
        except Exception:
            pass
        return True
    @dp.update.outer_middleware()
    async def _log_updates(handler, event, data):
        log.info("update %s received", event.update_id)
        return await handler(event, data)

    for ev in (dp.message, dp.callback_query):
        ev.outer_middleware(MaintenanceMiddleware())
        ev.outer_middleware(ThrottleMiddleware())
        ev.outer_middleware(TrackerMiddleware())
    dp.message.outer_middleware(ProtectionMiddleware())
    dp.message.outer_middleware(chatlog.LogMiddleware())
    # order matters: owner first (filtered), then moderation/welcome, user commands, chess typing, chat (only when triggered), arcade (text-game catch-all last)
    for r in (owner_h.router, welcome_h.router, mod_h.router, user_h.router, chess_h.router, smart_h.router, chat_h.router, arcade_h.router):
        dp.include_router(r)
    me = await bot.get_me()
    log.info("KAWAII running as @%s", me.username)
    asyncio.create_task(scheduler_loop(bot))
    asyncio.create_task(smart_h.alert_loop(bot))
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


def run() -> None:
    asyncio.run(amain())
    
