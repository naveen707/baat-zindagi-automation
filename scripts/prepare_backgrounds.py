#!/usr/bin/env python3
"""Generate AI backgrounds in advance for every quote in content/bank.json.

Saves content/backgrounds/<category>/<index>.jpg (1080x1350, no text) so the 6-a-day posts
never depend on the free AI service being up at posting time. Skips images that already exist.

Usage: python prepare_backgrounds.py [--limit 30] [--category family] [--redo family:3]
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import autopost as A  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, default=30, help="max new images this run")
    p.add_argument("--category", default="", help="only this category")
    p.add_argument("--redo", default="", help="comma list of category:index to regenerate")
    p.add_argument("--gap", type=float, default=16, help="seconds between requests (free tier: 1 per 15s)")
    a = p.parse_args()

    bank = json.loads(A.BANK.read_text(encoding="utf-8"))
    redo = {tuple(x.split(":")) for x in a.redo.split(",") if ":" in x}
    todo = []
    # start each category at the quote that will be posted next, and interleave categories,
    # so even a partial run covers every slot's upcoming posts first
    state = json.loads(A.STATE.read_text(encoding="utf-8")) if A.STATE.exists() else {}
    longest = max(len(v) for v in bank.values())
    for k in range(longest):
        for cat, items in bank.items():
            if (a.category and cat != a.category) or k >= len(items):
                continue
            i = (state.get(cat, 0) + k) % len(items)
            path = A.premade_path(cat, i)
            if not path.exists() or (cat, str(i)) in redo:
                todo.append((cat, i, items[i]["p"], path))

    made = failed = 0
    for cat, i, prompt, path in todo[: a.limit]:
        bg, src = A.bg_pollinations(prompt, seed=1000 + i * 7 + len(cat), attempts=3, wait=20)
        if bg is None:
            failed += 1
            print(f"✗ {cat}/{i:03d}: no image this time (will retry next run)")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            bg.save(path, "JPEG", quality=86, optimize=True)
            made += 1
            print(f"✓ {cat}/{i:03d} via {src}")
        time.sleep(a.gap)

    total = sum(len(v) for v in bank.values())
    have = sum(1 for c, v in bank.items() for i in range(len(v)) if A.premade_path(c, i).exists())
    print(f"made {made}, failed {failed}; {have}/{total} backgrounds ready")


if __name__ == "__main__":
    main()
