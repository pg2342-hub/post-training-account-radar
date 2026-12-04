"""Public data sources: the YC company directory, three job-board APIs and Hugging Face.

Every fetch is cached under data/raw/ for the run, so a rerun of scoring or the brief step
never refetches. Nothing here needs a key.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import requests

UA = {"User-Agent": "post-training-account-radar (github.com/pg2342-hub/post-training-account-radar)"}
RAW = Path("data/raw")
YC_ALL = "https://yc-oss.github.io/api/companies/all.json"


def _get(url: str, *, tries: int = 3, timeout: int = 20):
    for i in range(tries):
        try:
            r = requests.get(url, headers=UA, timeout=timeout)
            if r.status_code == 404:
                return None
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(2 * (i + 1))
                continue
            r.raise_for_status()
            return r
        except requests.RequestException:
            time.sleep(2 * (i + 1))
    return None


def _cached(name: str, fn):
    path = RAW / f"{name}.json"
    if path.exists():
        return json.loads(path.read_text())
    data = fn()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    return data


# ---------- YC directory ----------

AI_TAG = re.compile(r"\b(AI|Artificial Intelligence|Generative AI|Machine Learning|LLM|AI Assistant|Conversational AI)\b", re.I)


def yc_companies(min_team: int = 20, max_team: int = 1500) -> list[dict]:
    """Active YC companies tagged AI with a team in the given range."""
    allc = _cached("yc_all", lambda: _get(YC_ALL, timeout=60).json())
    out = []
    for c in allc:
        if c.get("status") != "Active":
            continue
        tags = " ".join(c.get("tags") or []) + " " + (c.get("industry") or "")
        if not AI_TAG.search(tags):
            continue
        ts = c.get("team_size") or 0
        if not (min_team <= ts <= max_team):
            continue
        out.append({
            "name": c["name"], "slug": c["slug"], "website": c.get("website") or "",
            "one_liner": c.get("one_liner") or "", "team_size": ts, "batch": c.get("batch") or "",
            "industry": c.get("subindustry") or c.get("industry") or "", "source": "yc",
            "yc_url": c.get("url") or f"https://www.ycombinator.com/companies/{c['slug']}",
        })
    return out


# ---------- job boards ----------

def _slug_variants(name: str, slug: str = "") -> list[str]:
    base = re.sub(r"[^a-z0-9]", "", name.lower())
    dashed = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    out = []
    for s in [slug, base, dashed, base + "ai", base + "hq", "use" + base, "get" + base]:
        if s and s not in out:
            out.append(s)
    return out


def _strip_html(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = re.sub(r"&nbsp;|&#160;", " ", s)
    s = re.sub(r"&amp;", "&", s)
    s = re.sub(r"&[a-z]+;|&#\d+;", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def ashby(slug: str):
    r = _get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    if not r:
        return None
    jobs = r.json().get("jobs") or []
    return [{"title": j["title"], "url": j["jobUrl"], "posted": (j.get("publishedAt") or "")[:10],
             "location": j.get("location") or "", "text": j.get("descriptionPlain") or _strip_html(j.get("descriptionHtml"))}
            for j in jobs if j.get("isListed", True)]


def greenhouse(slug: str):
    r = _get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
    if not r:
        return None
    import html
    return [{"title": j["title"], "url": j["absolute_url"], "posted": (j.get("updated_at") or "")[:10],
             "location": (j.get("location") or {}).get("name", ""), "text": _strip_html(html.unescape(j.get("content") or ""))}
            for j in r.json().get("jobs") or []]


def lever(slug: str):
    r = _get(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    if not r:
        return None
    data = r.json()
    if not isinstance(data, list):
        return None
    out = []
    for j in data:
        lists = " ".join(f"{l.get('text','')} {_strip_html(l.get('content',''))}" for l in j.get("lists") or [])
        created = j.get("createdAt")
        out.append({"title": j["text"], "url": j["hostedUrl"],
                    "posted": time.strftime("%Y-%m-%d", time.gmtime(created / 1000)) if created else "",
                    "location": (j.get("categories") or {}).get("location", ""),
                    "text": f"{j.get('descriptionPlain','')} {lists} {j.get('additionalPlain','')}".strip()})
    return out


BOARDS = {"ashby": ashby, "greenhouse": greenhouse, "lever": lever}


def _board_matches(company: dict, jobs: list[dict]) -> bool:
    """Guard against a guessed slug landing on a different company's board.

    The board must name the company as a whole word, or carry its web domain. A short or common
    name ("Open") must match its domain, because the word alone shows up on any board.
    """
    if not jobs:
        return False
    name = company["name"].lower()
    host = re.sub(r"^https?://(www\.)?", "", company.get("website") or "").split("/")[0].lower()
    blob = " ".join(f"{j['url']} {j['text'][:4000]}".lower() for j in jobs[:15])
    if host and host in blob:
        return True
    if len(re.sub(r"[^a-z0-9]", "", name)) < 6:
        return False
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", blob))


def find_board(company: dict, blocked: set[str] = frozenset()) -> dict | None:
    """Try each board with each slug variant; keep the first board that is about this company.

    `blocked` holds normalized names the radar leaves out, so a guessed slug such as "openai"
    can never pull another company's board in.
    """
    key = re.sub(r"[^a-z0-9]", "", company["name"].lower())

    def probe():
        if company.get("ats") and company.get("ats_slug"):
            jobs = BOARDS[company["ats"]](company["ats_slug"])
            return {"ats": company["ats"], "slug": company["ats_slug"], "jobs": jobs or []} if jobs is not None else None
        for s in _slug_variants(company["name"], company.get("slug", "")):
            if re.sub(r"[^a-z0-9]", "", s) in blocked:
                continue
            for ats, fn in BOARDS.items():
                jobs = fn(s)
                if jobs is not None and _board_matches(company, jobs):
                    return {"ats": ats, "slug": s, "jobs": jobs}
        return None

    return _cached(f"board_v2_{key}", probe)


# ---------- Hugging Face ----------

POST_TRAIN_TAGS = ["grpo", "dpo", "ppo", "rlhf", "reinforcement-learning", "sft", "trl"]


def hf_org(name: str) -> dict | None:
    """Recent (90-day) post-training checkpoints an organization published, if it has a HF org."""
    key = re.sub(r"[^a-z0-9]", "", name.lower())

    def fetch():
        for cand in dict.fromkeys([name.replace(" ", ""), name.replace(" ", "-"), key]):
            r = _get(f"https://huggingface.co/api/organizations/{cand}/overview")
            if not r:
                continue
            org = r.json()
            r2 = _get(f"https://huggingface.co/api/models?author={cand}&sort=createdAt&direction=-1&limit=200&expand[]=createdAt&expand[]=tags")
            models = r2.json() if r2 else []
            cutoff = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 90 * 86400))
            recent = [m for m in models if (m.get("createdAt") or "")[:10] >= cutoff]
            pt = [m["id"] for m in recent if set(m.get("tags") or []) & set(POST_TRAIN_TAGS)]
            return {"org": cand, "fullname": org.get("fullname"), "url": f"https://huggingface.co/{cand}",
                    "recent_models": len(recent), "post_training_models": pt[:10], "post_training_count": len(pt)}
        return None

    return _cached(f"hf_{key}", fetch)
