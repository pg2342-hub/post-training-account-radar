"""Run the radar: collect, read, score, brief, write data/radar.json.

    python -m radar.run                 # full run (needs network; brief step needs ANTHROPIC_API_KEY)
    python -m radar.run --no-brief      # everything except the Claude pass
    python -m radar.run --top 30        # how many accounts get a brief
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from radar import signals, sources

OUT = Path("data/radar.json")


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def excluded() -> set[str]:
    lines = Path("config/exclude.txt").read_text().splitlines()
    return {norm(l) for l in lines if l.strip() and not l.startswith("#")}


def excluded_private() -> set[str]:
    import os
    return {norm(x) for x in os.environ.get("EXCLUDE_PRIVATE", "").split(",") if x.strip()}


def is_excluded(name: str, ex: set[str]) -> bool:
    return norm(name) in ex


def universe() -> list[dict]:
    seen, out = set(), []
    for row in csv.DictReader(open("config/seeds.csv")):
        out.append({"name": row["name"], "website": row["website"], "note": row["note"], "source": "seed list"})
        seen.add(norm(row["name"]))
    for c in sources.yc_companies():
        if norm(c["name"]) not in seen:
            out.append(c)
            seen.add(norm(c["name"]))
    ex = excluded() | excluded_private()
    return [c for c in out if not is_excluded(c["name"], ex)]


BLOCKED: set[str] = set()


def collect(c: dict) -> dict:
    board = sources.find_board(c, BLOCKED)
    if not board:
        return {**c, "board": None}
    read = signals.read_jobs(board["jobs"])
    hf = sources.hf_org(c["name"]) if read["ml_roles"] else None
    if hf and norm(c["name"]) not in norm(hf.get("fullname") or "") + norm(hf["org"]):
        hf = None  # an org with a similar handle that is not this company
    return {**c, "board": {"ats": board["ats"], "slug": board["slug"]}, **read, "hf": hf,
            "score": signals.score(read, hf)}


def evidence_key(a: dict) -> str:
    import hashlib
    from radar.brief import SYSTEM
    blob = json.dumps({k: v.get("quote") for k, v in sorted(a.get("signals", {}).items())}, sort_keys=True) + SYSTEM
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-brief", action="store_true")
    ap.add_argument("--top", type=int, default=30)
    args = ap.parse_args()

    t0 = time.time()
    BLOCKED.update(excluded() | excluded_private())
    uni = universe()
    with ThreadPoolExecutor(max_workers=12) as pool:
        accts = list(pool.map(collect, uni))
    with_board = [a for a in accts if a.get("board")]
    ranked = sorted((a for a in with_board if a.get("score", 0) > 0), key=lambda a: (-a["score"], a["name"]))

    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    shortlist = [a for a in ranked if "post_training" in a["signals"] or "evals" in a["signals"]][: args.top]
    # A brief is kept until the evidence behind it (or the prompt) changes, so a weekly run only pays for new accounts.
    briefs, usage = {}, old.get("brief_usage")
    for a in old.get("accounts", []):
        if a.get("brief") and not a["brief"].get("dropped") and a.get("evidence_key") == evidence_key(a):
            briefs[a["name"]] = a["brief"]
    todo = [a for a in shortlist if a["name"] not in briefs]
    if not args.no_brief and todo:
        from radar.brief import run_batch
        res = run_batch(todo)
        usage = {**res.pop("_usage"), "briefs_written": len(todo), "run_date": time.strftime("%Y-%m-%d")}
        briefs.update(res)

    for a in ranked:
        a["evidence_key"] = evidence_key(a)
        a["brief"] = briefs.get(a["name"]) if a in shortlist else None
    result = {
        "generated": time.strftime("%Y-%m-%d"),
        "counts": {
            "companies_checked": len(uni),
            "with_public_job_board": len(with_board),
            "with_any_signal": len(ranked),
            "hiring_to_post_train": sum("post_training" in a["signals"] for a in ranked),
            "briefed": sum(1 for a in ranked if a.get("brief") and not a["brief"].get("dropped")),
            "briefs_dropped": sum(1 for a in ranked if a.get("brief") and a["brief"].get("dropped")),
        },
        "brief_usage": usage,
        "accounts": [{k: v for k, v in a.items() if k not in ("text",)} for a in ranked],
        "runtime_s": round(time.time() - t0),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=1))
    print(json.dumps(result["counts"]), "usage:", usage)


if __name__ == "__main__":
    main()
