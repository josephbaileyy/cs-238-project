"""Pre-declared dev / held-out split of the 16 tasks (issue #4).

Usage:  python3 benchmark/split.py           # print the split and verify split.json
        python3 benchmark/split.py --write   # (re)write split.json

Rule, fixed before any model run:
- Stratify by repo so both splits contain requests and flask tasks.
- Hold out HELDOUT_PER_REPO tasks per repo: 4 of 10 requests, 2 of 6 flask
  (6 of 16 overall, about 3/8 per repo).
- Within each repo, order task ids by sha256(f"{SEED}:{id}") and take the first
  k as held-out. A hash ordering gives the same answer on any Python version,
  unlike random.shuffle, and anyone can recompute it by hand.

Dev tasks are used to build and tune things (observation model, thresholds).
Held-out tasks are touched only for the final policy comparison.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manifest  # noqa: E402

SEED = "cs238-fall2026"
HELDOUT_PER_REPO = {"requests": 4, "flask": 2}
SPLIT_PATH = manifest.BENCH_DIR / "split.json"


def rank_key(task_id: str) -> str:
    return hashlib.sha256(f"{SEED}:{task_id}".encode()).hexdigest()


def compute() -> dict:
    tasks = manifest.load()["task_objs"]
    split = {"seed": SEED, "heldout_per_repo": HELDOUT_PER_REPO, "dev": [], "heldout": []}
    for repo, k in HELDOUT_PER_REPO.items():
        ids = sorted((t.id for t in tasks if t.repo == repo), key=rank_key)
        split["heldout"] += sorted(ids[:k])
        split["dev"] += sorted(ids[k:])
    assert len(split["dev"]) + len(split["heldout"]) == len(tasks)
    return split


def main() -> None:
    split = compute()
    if "--write" in sys.argv:
        SPLIT_PATH.write_text(json.dumps(split, indent=2) + "\n")
        print(f"wrote {SPLIT_PATH}")
    elif json.loads(SPLIT_PATH.read_text()) != split:
        sys.exit("split.json does not match the rule in split.py")
    for name in ("dev", "heldout"):
        print(f"{name} ({len(split[name])}):")
        for tid in split[name]:
            print(f"   {tid}")


if __name__ == "__main__":
    main()
