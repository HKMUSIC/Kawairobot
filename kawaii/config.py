from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    return default if v is None else v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Config:
    bot_token: str
    owner_id: int
    firebase_credentials_path: str | None
    firebase_credentials_json: str | None
    log_level: str
    wordlist_path: str | None
    button_styles: bool
    rich_messages: bool = True
    icon_style: str = "emoji"
    welcome_photo: str | None = None
    welcome_effect: str | None = "5046509860389126442"
    button_icons: str = "emoji"   # emoji = buttons always keep real emoji icons; follow = obey ICON_STYLE (glyph) too
    inline_buttons: bool = True   # buttons live inside the rich card (like the chess board); off = keyboard under the message


@lru_cache
def get_config() -> Config:
    token = os.getenv("BOT_TOKEN", "").strip()
    owner = os.getenv("OWNER_TELEGRAM_ID", "").strip()
    missing = []
    if not token:
        missing.append("BOT_TOKEN (BotFather -> /newbot or /token)")
    if not owner.isdigit():
        missing.append("OWNER_TELEGRAM_ID (your numeric Telegram ID, e.g. from @userinfobot)")
    path = os.getenv("FIREBASE_CREDENTIALS_PATH") or None
    raw = os.getenv("FIREBASE_CREDENTIALS_JSON") or None
    if not path and not raw and not os.getenv("GOOGLE_APPLICATION_CREDENTIALS"):
        missing.append("FIREBASE_CREDENTIALS_PATH or FIREBASE_CREDENTIALS_JSON "
                       "(Firebase Console -> Project settings -> Service accounts -> Generate new private key)")
    if missing:
        raise RuntimeError("Missing configuration:\n - " + "\n - ".join(missing))
    return Config(
        bot_token=token,
        owner_id=int(owner),
        firebase_credentials_path=path,
        firebase_credentials_json=raw,
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        wordlist_path=os.getenv("WORDLIST_PATH") or None,
        button_styles=_bool("BUTTON_STYLES", True),
        rich_messages=_bool("RICH_MESSAGES", True),
        icon_style=os.getenv("ICON_STYLE", "emoji").strip().lower(),
        welcome_photo=os.getenv("WELCOME_PHOTO") or None,
        welcome_effect=os.getenv("WELCOME_EFFECT_ID", "5046509860389126442") or None,
        button_icons=os.getenv("BUTTON_ICONS", "emoji").strip().lower(),
        inline_buttons=_bool("INLINE_BUTTONS", True),
    )
    
