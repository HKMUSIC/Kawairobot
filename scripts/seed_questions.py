"""Seed/refresh the quiz question bank in Firestore (idempotent: deterministic document IDs).
Usage:  python -m scripts.seed_questions            (writes)
        python -m scripts.seed_questions --dry-run  (validate only)
Extra questions: --file my.json  with [{"kind","difficulty","question","options":[4],"answer_index":0}, ...]
Only add questions whose answers you have verified yourself."""
import argparse
import asyncio
import hashlib
import json

from kawaii.config import get_config
from kawaii.data.questions import build_all
from kawaii.db import col, init_firestore, now


def load_extra(path):
    out = []
    for q in json.load(open(path, encoding="utf-8")):
        assert len(q["options"]) == 4 and len(set(q["options"])) == 4 and 0 <= q["answer_index"] < 4, q
        assert q["difficulty"] in ("easy", "medium", "hard"), q
        q["id"] = hashlib.sha1(f"{q['kind']}|{q['question']}".encode()).hexdigest()[:20]
        q["verified"] = True
        out.append(q)
    return out


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--file")
    a = ap.parse_args()
    docs = build_all() + (load_extra(a.file) if a.file else [])
    print(f"{len(docs)} validated questions")
    if a.dry_run:
        return
    init_firestore(get_config())
    for i in range(0, len(docs), 400):
        b = col("quiz_questions")._client.batch()
        for d in docs[i:i + 400]:
            qid = d.pop("id")
            b.set(col("quiz_questions").document(qid), {**d, "seeded_at": now()})
        await b.commit()
    print("done")


asyncio.run(main())
