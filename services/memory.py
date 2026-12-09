"""Per-person memory in Firestore: profile (name / username / pfp) and per-chat facts + recent talk."""
from __future__ import annotations

import logging
import time

from ..db import col, now

log = logging.getLogger("kawaii.memory")
_pfp_checked: dict[int, float] = {}


async def context(bot, chat_id: int, user) -> tuple[str, list[dict]]:
    """Update the profile, return (notes for the prompt, saved recent messages)."""
    pref = col("chat_people").document(str(user.id))
    old = (await pref.get()).to_dict() or {}
    new = {"name": user.full_name, "username": user.username or ""}
    if time.time() - _pfp_checked.get(user.id, 0) > 600:
        _pfp_checked[user.id] = time.time()
        try:
            ph = await bot.get_user_profile_photos(user.id, limit=1)
            new["pfp"] = ph.photos[0][-1].file_unique_id if ph.photos else ""
        except Exception:  # noqa: BLE001
            log.debug("pfp check failed", exc_info=True)
    labels = {"name": "name", "username": "username", "pfp": "profile photo"}
    changes = [f"{labels[k]}: {old[k]!r} -> {v!r}" if k != "pfp" else "changed their profile photo"
               for k, v in new.items() if k in old and old[k] != v]
    await pref.set({**new, "last_seen": now()}, merge=True)
    mem = (await col("chat_memory").document(f"{chat_id}_{user.id}").get()).to_dict() or {}
    notes = ""
    if mem.get("facts"):
        notes += "\nThings you remember about this person: " + "; ".join(mem["facts"])
    if old.get("nick"):
        notes += (f"\nBoss saved the nickname {old['nick']!r} for this person: call them by it. If they ask why you "
                  "call them that, say playfully that boss had it saved (tumhe nahi pata? save karwaya gaya tha).")
    if changes:
        notes += "\nThey just changed (mention it casually once): " + "; ".join(changes)
    return notes, mem.get("recent", [])


async def save(chat_id: int, uid: int, recent: list[dict], fact: str = "") -> None:
    ref = col("chat_memory").document(f"{chat_id}_{uid}")
    facts = ((await ref.get()).to_dict() or {}).get("facts", [])
    if fact and fact not in facts:
        facts = (facts + [fact[:150]])[-30:]
    await ref.set({"uid": uid, "facts": facts, "recent": recent[-12:], "updated": now()})


async def forget(uid: int) -> None:
    async for d in col("chat_memory").where("uid", "==", uid).stream():
        await d.reference.delete()
    await col("chat_people").document(str(uid)).delete()
    
