from __future__ import annotations

import random
import time

from ..db import col

_ids: dict[tuple[str, str], list[str]] = {}
_loaded_at = 0.0


async def _load() -> None:
    global _loaded_at
    _ids.clear()
    async for d in col("quiz_questions").where("verified", "==", True).stream():
        x = d.to_dict()
        _ids.setdefault((x["kind"], x["difficulty"]), []).append(d.id)
    _loaded_at = time.time()


async def pick(kinds: list[str], difficulty: str, exclude: set[str]) -> dict | None:
    if time.time() - _loaded_at > 3600 or not _ids:
        await _load()
    diffs = ["easy", "medium", "hard"] if difficulty == "mixed" else [difficulty]
    pool = [i for k in kinds for d in diffs for i in _ids.get((k, d), [])]
    fresh = [i for i in pool if i not in exclude] or pool
    random.shuffle(fresh)
    for qid in fresh[:5]:
        s = await col("quiz_questions").document(qid).get()
        d = s.to_dict() if s.exists else None
        if d and d.get("verified") and len(d["options"]) == 4 and 0 <= d["answer_index"] < 4:
            return {**d, "id": qid}
    return None
