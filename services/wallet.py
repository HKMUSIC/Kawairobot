"""Wallet + immutable ledger. Every balance change goes through stage()."""
from __future__ import annotations

import logging
import uuid

from aiogram.types import User

from ..db import Increment, col, db, now, transactional
from .settings import get_settings

log = logging.getLogger(__name__)


class InsufficientFunds(Exception):
    pass


class AlreadyDone(Exception):
    pass


class Rejected(Exception):
    """Business-rule rejection; .code is mapped to a message by the caller."""

    def __init__(self, code: str, **info):
        super().__init__(code)
        self.code = code
        self.info = info


def wref(uid: int):
    return col("wallets").document(str(uid))


def uref(uid: int):
    return col("users").document(str(uid))


def lref(txid: str):
    return col("wallet_transactions").document(txid)


async def read_balance(tx, uid: int) -> int:
    s = await wref(uid).get(transaction=tx)
    return int((s.to_dict() or {}).get("balance", 0)) if s.exists else 0


def stage(tx, uid: int, old: int, delta: int, kind: str, *, txid: str | None = None,
          group_id: int | None = None, meta: dict | None = None, counterparty: int | None = None) -> int:
    """Stage wallet update + ledger row inside a transaction (all reads must be done before)."""
    new = old + delta
    if new < 0:
        raise InsufficientFunds(uid)
    t = now()
    tx.set(wref(uid), {
        "user_id": uid, "balance": new, "updated_at": t,
        "total_earned": Increment(max(delta, 0)), "total_spent": Increment(max(-delta, 0)),
    }, merge=True)
    tx.set(lref(txid or uuid.uuid4().hex), {
        "user_id": uid, "delta": delta, "kind": kind, "balance_after": new, "group_id": group_id,
        "counterparty": counterparty, "meta": meta or {}, "created_at": t,
    })
    return new


def profile_of(u: User) -> dict:
    return {
        "user_id": u.id, "first_name": u.first_name, "last_name": u.last_name, "username": u.username,
        "username_lower": (u.username or "").lower() or None, "last_seen": now(),
    }


@transactional
async def _ensure_tx(tx, uid, profile, bonus, grant):
    us = await uref(uid).get(transaction=tx)
    ws = await wref(uid).get(transaction=tx)
    led = await lref(f"welcome_{uid}").get(transaction=tx) if grant else None
    data = us.to_dict() if us.exists else {}
    bal = int((ws.to_dict() or {}).get("balance", 0)) if ws.exists else 0
    created = not us.exists
    upd = dict(profile)
    if created:
        upd.update(created_at=now(), welcome_claimed=False, stats={})
    granted = False
    if grant and not data.get("welcome_claimed") and not (led and led.exists):
        stage(tx, uid, bal, bonus, "welcome_bonus", txid=f"welcome_{uid}")
        upd["welcome_claimed"] = True
        granted = True
    elif not ws.exists:
        tx.set(wref(uid), {"user_id": uid, "balance": 0, "total_earned": 0, "total_spent": 0,
                           "created_at": now(), "updated_at": now()})
    tx.set(uref(uid), upd, merge=True)
    return created, granted


_known: set[int] = set()
_sig: dict[int, tuple] = {}
_names: dict[int, str] = {}


async def ensure_user(u: User, grant_bonus: bool = False) -> tuple[bool, bool]:
    s = await get_settings()
    res = await _ensure_tx(db().transaction(), u.id, profile_of(u), int(s["welcome_bonus"]), grant_bonus)
    _known.add(u.id)
    _sig[u.id] = (u.first_name, u.last_name, u.username)
    _names[u.id] = u.first_name
    return res


async def touch_user(u: User) -> None:
    if u.is_bot or u.id in (1087968824, 777000):
        return
    if u.id not in _known:
        await ensure_user(u)
        return
    sig = (u.first_name, u.last_name, u.username)
    if _sig.get(u.id) != sig:
        await uref(u.id).set(profile_of(u), merge=True)
        _sig[u.id] = sig
        _names[u.id] = u.first_name


async def get_names(ids) -> dict[int, str]:
    ids = list(dict.fromkeys(int(i) for i in ids))
    missing = [i for i in ids if i not in _names]
    if missing:
        async for s in db().get_all([uref(i) for i in missing]):
            if s.exists:
                _names[int(s.id)] = (s.to_dict() or {}).get("first_name") or "Player"
    return {i: _names.get(i, "Player") for i in ids}


async def resolve_username(name: str) -> int | None:
    q = col("users").where("username_lower", "==", name.lstrip("@").lower()).limit(1)
    async for d in q.stream():
        return int(d.id)
    return None


async def get_user_doc(uid: int) -> dict | None:
    s = await uref(uid).get()
    return s.to_dict() if s.exists else None


async def get_balance(uid: int) -> int:
    s = await wref(uid).get()
    return int((s.to_dict() or {}).get("balance", 0)) if s.exists else 0


async def get_wallet(uid: int) -> dict:
    s = await wref(uid).get()
    return s.to_dict() if s.exists else {"balance": 0, "total_earned": 0, "total_spent": 0}


@transactional
async def _credit_idem_tx(tx, uid, amount, kind, key, group_id, meta):
    led = await lref(key).get(transaction=tx)
    if led.exists:
        raise AlreadyDone()
    bal = await read_balance(tx, uid)
    return stage(tx, uid, bal, amount, kind, txid=key, group_id=group_id, meta=meta)


async def credit_idem(uid: int, amount: int, kind: str, key: str, group_id=None, meta=None) -> int | None:
    """Credit once per idempotency key. Returns new balance, or None when already applied."""
    try:
        return await _credit_idem_tx(db().transaction(), uid, amount, kind, key, group_id, meta)
    except AlreadyDone:
        return None


@transactional
async def _debit_tx(tx, uid, amount, kind, group_id, meta):
    bal = await read_balance(tx, uid)
    return stage(tx, uid, bal, -amount, kind, group_id=group_id, meta=meta)


async def debit(uid: int, amount: int, kind: str, group_id=None, meta=None) -> int:
    """Raises InsufficientFunds. Never produces a negative balance."""
    return await _debit_tx(db().transaction(), uid, amount, kind, group_id, meta)


@transactional
async def _adjust_tx(tx, owner_id, uid, amount, reason):
    bal = await read_balance(tx, uid)
    new = stage(tx, uid, bal, amount, "owner_adjust", counterparty=owner_id,
                meta={"owner_id": owner_id, "reason": reason, "previous_balance": bal})
    return bal, new


async def adjust(owner_id: int, uid: int, amount: int, reason: str) -> tuple[int, int]:
    return await _adjust_tx(db().transaction(), owner_id, uid, amount, reason)


async def list_transactions(uid: int, page: int = 0, per: int = 10) -> list[dict]:
    q = (col("wallet_transactions").where("user_id", "==", uid)
         .order_by("created_at", direction="DESCENDING").offset(page * per).limit(per))
    return [d.to_dict() async for d in q.stream()]
