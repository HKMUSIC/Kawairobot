"""Restore a /backup file:  python -m scripts.restore_backup kawaii-backup-XXXX.jsonl.gz [--yes]
Timestamps come back as ISO strings; the script converts known time fields back to datetimes.
Existing documents with the same IDs are overwritten, so run on an empty/test project first."""
import asyncio
import gzip
import json
import sys
from datetime import datetime

from kawaii.config import get_config
from kawaii.db import col, init_firestore

TIME_FIELDS = {"created_at", "updated_at", "expires_at", "last_seen", "added_at", "last_active", "claimed_at", "died_at",
               "revived_at", "last_kill_at", "at", "earned_at", "seeded_at", "bought_at"}


def fix(v, key=None):
    if isinstance(v, dict):
        return {k: fix(x, k) for k, x in v.items()}
    if isinstance(v, list):
        return [fix(x, key) for x in v]
    if isinstance(v, str) and key in TIME_FIELDS:
        try:
            return datetime.fromisoformat(v)
        except ValueError:
            return v
    return v


async def main(path):
    init_firestore(get_config())
    n = 0
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            await col(r["c"]).document(r["id"]).set(fix(r["d"]))
            n += 1
    print("restored", n)


if __name__ == "__main__":
    if "--yes" not in sys.argv:
        sys.exit("Refusing to overwrite data without --yes")
    asyncio.run(main(sys.argv[1]))
