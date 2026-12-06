"""Persistent job queue in Firestore (scheduled_jobs). Survives restarts; claims are atomic."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from ..db import col, db, now, transactional

log = logging.getLogger(__name__)
HANDLERS: dict = {}


class loop_state:  # tiny holder so the warning prints once
    warned = False


def job(kind: str):
    def deco(fn):
        HANDLERS[kind] = fn
        return fn
    return deco


async def schedule(job_id: str, kind: str, run_at: datetime, **payload) -> None:
    """Deterministic job_id => at most one pending job per logical timer (no duplicates)."""
    await col("scheduled_jobs").document(job_id).set(
        {"kind": kind, "run_at": run_at, "status": "pending", "payload": payload, "created_at": now()})


async def cancel(job_id: str) -> None:
    await col("scheduled_jobs").document(job_id).delete()


@transactional
async def _claim(tx, ref):
    s = await ref.get(transaction=tx)
    if not s.exists or s.to_dict().get("status") != "pending":
        return None
    tx.update(ref, {"status": "running", "claimed_at": now()})
    return s.to_dict()


async def _run_one(bot, ref) -> None:
    data = await _claim(db().transaction(), ref)
    if not data:
        return
    fn = HANDLERS.get(data["kind"])
    try:
        if fn:
            await fn(bot, **data.get("payload", {}))
        await ref.delete()
    except Exception:
        log.exception("job %s failed", ref.id)
        await ref.update({"status": "failed", "failed_at": now()})


async def scheduler_loop(bot, interval: float = 10.0) -> None:
    log.info("scheduler started")
    while True:
        try:
            t = now()
            # recover jobs stuck in 'running' (crash mid-job) after 5 minutes.
            # Isolated so a missing index here can never block the due-jobs query below.
            try:
                stuck = col("scheduled_jobs").where("status", "==", "running").where("claimed_at", "<=", t - timedelta(minutes=5))
                async for d in stuck.limit(20).stream():
                    await d.reference.update({"status": "pending"})
            except Exception as e:
                if not getattr(loop_state, "warned", False):
                    log.warning("stuck-job recovery disabled until its Firestore index exists: %s", str(e)[:300])
                    loop_state.warned = True
            due = col("scheduled_jobs").where("status", "==", "pending").where("run_at", "<=", t).limit(25)
            refs = [d.reference async for d in due.stream()]
            await asyncio.gather(*(_run_one(bot, r) for r in refs))
        except Exception:
            log.exception("scheduler tick failed")
        await asyncio.sleep(interval)
