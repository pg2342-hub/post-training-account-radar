"""Reads job posts for the five things that make a company ready to post-train its own models.

Each signal keeps the exact sentence it came from and the posting URL, so every score on the
page can be checked against its source.
"""

from __future__ import annotations

import re

SIGNALS = {
    # They are staffing up to train models themselves: the buy-or-build moment.
    "post_training": {
        "label": "Hiring to post-train models",
        "weight": 40,
        "pattern": r"post[- ]?train\w*|\bRLHF\b|\bRLAIF\b|\bGRPO\b|\bDPO\b|\bPPO\b|reinforcement learning|\bRL (?:environment|pipeline|training|infra\w*|from)|reward model\w*|fine[- ]?tun(?:e|es|ed|ing) (?:open[- ](?:source|weight) |small |custom |our (?:own )?|domain[- ]specific )?(?:LLMs?|language models?|foundation models?|models?|checkpoints?|weights)\b|\bSFT\b|distill\w* (?:model|into)",
    },
    # They already measure agent quality, so they hold the graders and tasks a training run needs.
    "evals": {
        "label": "Owns evals",
        "weight": 20,
        "pattern": r"\bevals?\b|evaluation (?:suite|harness|framework|pipeline|set)s?|LLM[- ]as[- ]a?[- ]?judge|grader\w*|rubric\w*|golden (?:set|dataset)",
    },
    # The product is an agent, with a harness and traces to learn from.
    "agent_product": {
        "label": "Ships an agent",
        "weight": 15,
        "pattern": r"\bAI agents?\b|\bagentic\b|agent harness|\b(?:support|voice|coding|sales|research|data|customer[- ]facing) agents?\b|tool[- ]use|tool calling|multi[- ]step (?:agent|reasoning|workflow|task)s?|agent (?:traces|trajectories)",
    },
    # They run or plan to run open-weight models, which is what gets post-trained.
    "open_models": {
        "label": "Runs open-weight models",
        "weight": 15,
        "pattern": r"open[- ](?:source|weight)s? (?:LLM|model)s?|\bLlama\b|\bQwen\b|\bMistral\b|\bDeepSeek\b|\bGemma\b|\bNemotron\b|\bvLLM\b|\bSGLang\b|self[- ]host\w* (?:model|LLM)s?",
    },
    # Their users already correct the product: the learning signal a platform can use.
    "feedback_loop": {
        "label": "Collects expert or user feedback",
        "weight": 10,
        "pattern": r"(?:user|human|expert|customer) (?:feedback|corrections?|edits|preferences)|feedback loops?|learn(?:s|ing)? from (?:usage|users|production)|continual(?:ly)? (?:learn\w*|improv\w*)|data flywheel",
    },
}

ML_ROLE = re.compile(
    r"machine learning|\bML\b|\bAI\b|research|applied scien|model|LLM|post[- ]?train|reinforcement|eval", re.I
)
# Agent and feedback words count in any building role (engineering, product, research, data, design),
# not in sales, success, recruiting or marketing posts that describe the product to buyers.
BUILD_ROLE = re.compile(r"engineer|developer|product|research|scien|\bML\b|\bAI\b|data|architect|design|founding|technical", re.I)
NOT_BUILD = re.compile(r"account (?:exec|manag)|sales|success|recruit|marketing|business development|\bSDR\b|\bBDR\b|partnership|support specialist", re.I)

MAX_AGE_DAYS = 120

# A training word inside a list of nice-to-have skills ("prompting, fine-tuning, or RAG";
# "familiarity with reinforcement learning") says nothing about the team's own work.
SKILL_LIST = re.compile(
    r"familiar|exposure to|understanding of|knowledge of|experience (?:with|in)|background in|nice to have|bonus|a plus|"
    r"useful (?:additional )?experience|such as|e\.g\.|\bor\b[^.]{0,40}$|skills?\b",
    re.I,
)
# Roles that use the words without doing the training: interns, designers, and field roles that tune prompts.
NOT_TRAINING_ROLE = re.compile(r"intern\b|design(?:er)?\b|forward deployed|solutions|deployment strateg|implementation", re.I)

_SENT = re.compile(r"(?<=[.!?])\s+|\s+-\s+|\s*•\s*")


def _sentence_with(text: str, start: int, end: int) -> str:
    """The sentence (or bullet) around a match, trimmed to 240 characters around it."""
    nl = text.rfind("\n\n", 0, start)
    left = max(text.rfind(". ", 0, start), text.rfind(" - ", 0, start), text.rfind("•", 0, start), nl + 1 if nl != -1 else -1)
    right_candidates = [i for i in (text.find(". ", end), text.find(" - ", end), text.find("•", end), text.find("\n\n", end)) if i != -1]
    right = min(right_candidates) if right_candidates else len(text)
    s = text[left + 1 if left >= 0 else 0: right + 1].strip(" .-•")
    if len(s) > 240:
        mid = start - (left + 1 if left >= 0 else 0)
        lo = max(0, mid - 110)
        s = ("..." if lo else "") + s[lo: lo + 230].strip() + "..."
    return s


def _recent(posted: str, today: str | None) -> bool:
    """Postings with no date are kept; dated ones must be under MAX_AGE_DAYS old."""
    if not posted:
        return True
    import datetime as dt
    t = dt.date.fromisoformat(today) if today else dt.date.today()
    try:
        return (t - dt.date.fromisoformat(posted[:10])).days <= MAX_AGE_DAYS
    except ValueError:
        return True


def read_jobs(jobs: list[dict], today: str | None = None) -> dict:
    """Signals found across a company's open roles, with one quoted sentence per signal."""
    found: dict[str, dict] = {}
    ml_roles = []
    jobs = [j for j in jobs if _recent(j.get("posted", ""), today)]
    for j in jobs:
        text = f"{j['title']}. {j['text']}"
        is_ml = bool(ML_ROLE.search(j["title"]))
        is_build = is_ml or (bool(BUILD_ROLE.search(j["title"])) and not NOT_BUILD.search(j["title"]))
        if is_ml:
            ml_roles.append({"title": j["title"], "url": j["url"], "posted": j.get("posted", "")})
        for key, spec in SIGNALS.items():
            # Training, eval and model words count only in AI/ML roles, so a sales posting that says
            # "evaluate" does not count as owning evals; agent and feedback words count in any building role.
            if key in ("post_training", "evals", "open_models") and not is_ml:
                continue
            if not is_build:
                continue
            m = None
            for cand in re.finditer(spec["pattern"], text, re.I):
                in_title = cand.start() < len(j["title"])
                if key == "post_training" and not in_title:
                    if NOT_TRAINING_ROLE.search(j["title"]) or SKILL_LIST.search(_sentence_with(text, cand.start(), cand.end())):
                        continue
                m = cand
                break
            if not m:
                continue
            ev = {"quote": _sentence_with(text, m.start(), m.end()), "match": m.group(0),
                  "role": j["title"], "url": j["url"], "posted": j.get("posted", "")}
            prev = found.get(key)
            # Prefer evidence from the newest posting, and a title match over a body match.
            title_hit = bool(re.search(spec["pattern"], j["title"], re.I))
            rank = (title_hit, ev["posted"])
            if not prev or rank > prev["_rank"]:
                found[key] = {**ev, "_rank": rank}
    for v in found.values():
        v.pop("_rank", None)
    return {"signals": found, "ml_roles": ml_roles, "open_roles": len(jobs)}


def score(sig: dict, hf: dict | None) -> int:
    pts = sum(SIGNALS[k]["weight"] for k in sig["signals"])
    if hf and hf.get("post_training_count"):
        pts += 10
    return min(100, pts)
