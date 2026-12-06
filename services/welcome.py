from __future__ import annotations

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Chat, User

from ..db import col, now
from ..ui import esc, fmt, mention

DEFAULT_WELCOME = "Welcome to {group}, {first_name}! 🌸\nYou are member #{member_count}. Be kind, have fun and play some games! 💗"
DEFAULT_GOODBYE = "Goodbye {first_name}! 🥀 We hope to see you again."

APPROVED_DM_WELCOME = """🌸 ʏᴏᴋᴏꜱᴏ! ᴡᴇʟᴄᴏᴍᴇ ᴛᴏ ᴋᴀᴡᴀɪɪ! 🌸

ʜᴇʏ, {first_name}! 💗

ᴀ ᴡʜᴏʟᴇ ɴᴇᴡ ᴡᴏʀʟᴅ ᴏꜰ ꜰᴜɴ, ꜰʀɪᴇɴᴅꜱ, ɢᴀᴍᴇꜱ ᴀɴᴅ ʀᴇᴡᴀʀᴅꜱ ɪꜱ ᴡᴀɪᴛɪɴɢ ꜰᴏʀ ʏᴏᴜ! ✨

🎁 <b>ʏᴏᴜ'ᴠᴇ ʀᴇᴄᴇɪᴠᴇᴅ ᴀ ꜱᴛᴀʀᴛᴇʀ ɢɪꜰᴛ!</b>

💴 +{bonus} ʏᴇɴ ᴀᴅᴅᴇᴅ ᴛᴏ ʏᴏᴜʀ ᴡᴀʟʟᴇᴛ!

ᴜꜱᴇ ʏᴏᴜʀ ʏᴇɴ ᴛᴏ ᴇxᴘʟᴏʀᴇ ᴛʜᴇ ᴇᴄᴏɴᴏᴍʏ, ᴘʟᴀʏ ɢᴀᴍᴇꜱ, ᴇᴀʀɴ ʀᴇᴡᴀʀᴅꜱ ᴀɴᴅ ᴄᴏᴍᴘᴇᴛᴇ ᴡɪᴛʜ ᴏᴛʜᴇʀ ᴘʟᴀʏᴇʀꜱ!

╭──────────────╮
🌷 ᴡʜᴀᴛ ᴄᴀɴ ʏᴏᴜ ᴅᴏ?

🎮 ᴘʟᴀʏ ᴇxᴄɪᴛɪɴɢ ɢᴀᴍᴇꜱ
💴 ᴇᴀʀɴ ᴀɴᴅ ꜱᴘᴇɴᴅ ʏᴇɴ
🏆 ᴄʟɪᴍʙ ᴛʜᴇ ʟᴇᴀᴅᴇʀʙᴏᴀʀᴅ
🛡️ ᴊᴏɪɴ ꜱᴜʀᴠɪᴠᴀʟ ʙᴀᴛᴛʟᴇꜱ
🌸 ᴍᴀᴋᴇ ʏᴏᴜʀ ᴋᴀᴡᴀɪɪ ᴊᴏᴜʀɴᴇʏ!
╰──────────────╯

💗 ʏᴏᴜʀ ᴀᴅᴠᴇɴᴛᴜʀᴇ ꜱᴛᴀʀᴛꜱ ɴᴏᴡ!

<i>ᴛʜᴀɴᴋ ʏᴏᴜ ꜰᴏʀ ᴊᴏɪɴɪɴɢ ᴋᴀᴡᴀɪɪ. ʟᴇᴛ'ꜱ ᴍᴀᴋᴇ ꜱᴏᴍᴇ ᴍᴇᴍᴏʀɪᴇꜱ!</i> 🌸"""


def bold_digits(n: int) -> str:
    table = str.maketrans("0123456789", "𝟬𝟭𝟮𝟯𝟰𝟱𝟲𝟳𝟴𝟵")
    return f"{n:,}".translate(table)


async def get_cfg(gid: int) -> dict:
    s = await col("welcome_configs").document(str(gid)).get()
    d = s.to_dict() if s.exists else {}
    return {"enabled": d.get("enabled", True), "text": d.get("text"), "media": d.get("media"),
            "goodbye_enabled": d.get("goodbye_enabled", False), "goodbye_text": d.get("goodbye_text")}


async def patch_cfg(gid: int, **fields) -> None:
    await col("welcome_configs").document(str(gid)).set({"group_id": gid, "updated_at": now(), **fields}, merge=True)


async def render(bot: Bot, chat: Chat, user: User, template: str, custom: bool) -> str:
    """Variables are substituted into HTML-escaped text; the user's name is a clickable mention."""
    try:
        count = await bot.get_chat_member_count(chat.id)
    except TelegramAPIError:
        count = "?"
    body = esc(template)
    vals = {"{first_name}": mention(user.id, user.first_name), "{username}": esc("@" + user.username) if user.username else esc(user.first_name),
            "{user_id}": str(user.id), "{group}": esc(chat.title or ""), "{member_count}": str(count)}
    if not custom:
        # KAWAII-generated text uses the small-caps style; user-provided text is left untouched.
        from ..fonts import sc
        body = sc(body)
    for k, v in vals.items():
        body = body.replace(k, v)
    return body


async def send_with_media(bot: Bot, chat_id: int, text: str, media: dict | None) -> None:
    """Rich welcome card. Photo/video go in as rich media blocks; GIFs/documents use the classic caption path."""
    from .. import rich
    from ..richfmt import legacy_to_rich
    html = legacy_to_rich(text)
    try:
        if media and media["type"] in ("photo", "video"):
            tag = "img" if media["type"] == "photo" else "video"
            src = f"tg://{media['type']}?id=welcome"
            await rich.send(bot, chat_id, f'<{tag} src="{src}"></{tag}>' + html, None, legacy=text,
                            media=[{"id": "welcome", "media": {"type": media["type"], "media": media["file_id"]}}])
            return
        if not media:
            await rich.send(bot, chat_id, html, None, legacy=text)
            return
    except TelegramAPIError:
        pass  # stale/invalid file_id or no media rights -> fall through to the classic path
    if not media:
        await bot.send_message(chat_id, text)
        return
    fid, kind = media["file_id"], media["type"]
    sender = {"photo": bot.send_photo, "video": bot.send_video, "animation": bot.send_animation,
              "document": bot.send_document}[kind]
    try:
        if len(text) <= 1000:
            await sender(chat_id, **{kind: fid}, caption=text)
        else:
            await sender(chat_id, **{kind: fid})
            await bot.send_message(chat_id, text)
    except TelegramAPIError:
        await bot.send_message(chat_id, text)
