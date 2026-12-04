"""One Claude pass per shortlisted account, in a single Message Batch.

Claude reads only what the radar found (the company line, the quoted job-post sentences and
the open AI roles) and writes the account brief a rep would want before a first call. Code then
checks every brief: it may cite only evidence ids it was given, and any number it writes must
appear in its input. A brief that fails a check is dropped, not shown.
"""

from __future__ import annotations

import json
import re
import time

MODEL = "claude-opus-5-5"

SYSTEM = """You help a go-to-market team pick which companies to call first.

The team sells a platform that lets a company post-train open-weight models on its own agent traces, evals and expert corrections, so the model behind its product keeps improving from real use instead of staying frozen. The best-fit buyer is an AI product company that already runs its own agent and harness, already measures quality with evals, and is now hiring or planning to train models itself. The buyer is usually a head of AI or research, a VP of engineering, or a CTO.

For each company you get its one-line description, the evidence the radar found (each item has an id, the exact sentence from a public job post, the role it came from, and the posting date) and its open AI and ML roles. Use only that input. Do not add facts about the company from memory: no funding, customers, headcount or product details that are not in the input. Do not claim more than a quote says: a training word in a list of skills, or a single intern posting, is weak evidence, and fit is then at most "possible". If no reporting line is in the evidence, name the role most likely to own the decision and say it is inferred.

Return:
- fit: "strong" if the evidence shows they are building post-training or RL in-house now; "possible" if they run agents and evals but show no training work yet; "weak" if the evidence is thin or the posts are about something else.
- what_they_would_train: one plain sentence naming the model behavior they would most likely improve, grounded in the evidence (for example, how their support agent resolves billing tickets). At most 22 words.
- why_now: one or two plain sentences on why this quarter, citing what the posts say. At most 40 words. No hype words, no exclamation marks.
- champion_role: the job title of the person most likely to own this decision, taken from the roles or reporting lines in the evidence when present.
- first_question: one discovery question for a first call that would show whether they would rather build this themselves or buy it. At most 25 words.
- evidence_ids: the ids you relied on, at least one.
"""

SCHEMA = {
    "type": "object",
    "properties": {
        "fit": {"type": "string", "enum": ["strong", "possible", "weak"]},
        "what_they_would_train": {"type": "string"},
        "why_now": {"type": "string"},
        "champion_role": {"type": "string"},
        "first_question": {"type": "string"},
        "evidence_ids": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["fit", "what_they_would_train", "why_now", "champion_role", "first_question", "evidence_ids"],
    "additionalProperties": False,
}


def prompt_for(acct: dict) -> tuple[str, set[str]]:
    lines = [f"Company: {acct['name']}", f"Description: {acct.get('one_liner') or acct.get('note') or 'not given'}", "", "Evidence:"]
    ids = set()
    for key, ev in acct["signals"].items():
        ids.add(key)
        lines.append(f"[{key}] \"{ev['quote']}\" (role: {ev['role']}; posted {ev['posted'] or 'date not shown'})")
    if acct.get("hf") and acct["hf"].get("post_training_count"):
        ids.add("hugging_face")
        lines.append(f"[hugging_face] Published {acct['hf']['post_training_count']} post-training checkpoints on Hugging Face in the last 90 days, for example {acct['hf']['post_training_models'][0]}.")
    lines += ["", "Open AI and ML roles:"] + [f"- {r['title']} (posted {r['posted'] or 'date not shown'})" for r in acct["ml_roles"][:12]]
    return "\n".join(lines), ids


def check(brief: dict, prompt: str, ids: set[str]) -> list[str]:
    problems = []
    cited = set(brief.get("evidence_ids") or [])
    if not cited:
        problems.append("cites no evidence")
    if cited - ids:
        problems.append(f"cites unknown evidence {sorted(cited - ids)}")
    out_text = " ".join(str(brief.get(k, "")) for k in ("what_they_would_train", "why_now", "champion_role", "first_question"))
    for num in re.findall(r"\d[\d,.]*", out_text):
        if num.strip(".,") not in prompt:
            problems.append(f"number {num} not in input")
    for k, limit in (("what_they_would_train", 26), ("why_now", 46), ("first_question", 30)):
        if len(str(brief.get(k, "")).split()) > limit:
            problems.append(f"{k} too long")
    return problems


def run_batch(accounts: list[dict], client=None, poll: int = 20) -> dict:
    """Returns {name: brief or {"dropped": [...]}}; usage totals under '_usage'."""
    import anthropic
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request

    client = client or anthropic.Anthropic()
    prompts = {}
    reqs = []
    for i, a in enumerate(accounts):
        p, ids = prompt_for(a)
        cid = f"acct-{i}"
        prompts[cid] = (a["name"], p, ids)
        reqs.append(Request(custom_id=cid, params=MessageCreateParamsNonStreaming(
            model=MODEL, max_tokens=4000,
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
            system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": p}],
        )))
    batch = client.messages.batches.create(requests=reqs)
    while client.messages.batches.retrieve(batch.id).processing_status != "ended":
        time.sleep(poll)
    out, usage = {}, {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    for r in client.messages.batches.results(batch.id):
        name, p, ids = prompts[r.custom_id]
        if r.result.type != "succeeded":
            out[name] = {"dropped": [f"batch result {r.result.type}"]}
            continue
        msg = r.result.message
        u = msg.usage
        usage["input"] += u.input_tokens
        usage["output"] += u.output_tokens
        usage["cache_read"] += u.cache_read_input_tokens or 0
        usage["cache_write"] += u.cache_creation_input_tokens or 0
        if msg.stop_reason == "refusal":
            out[name] = {"dropped": ["refusal"]}
            continue
        text = next((b.text for b in msg.content if b.type == "text"), "")
        try:
            brief = json.loads(text)
        except json.JSONDecodeError:
            out[name] = {"dropped": ["invalid JSON"]}
            continue
        probs = check(brief, p, ids)
        out[name] = {"dropped": probs, "raw": brief} if probs else brief
    # Batch price is half the list price ($4 in / $20 out per million on claude-opus-5-5).
    cost = (usage["input"] * 4 + usage["output"] * 20 + usage["cache_read"] * 0.2 + usage["cache_write"] * 5) / 1e6 / 2
    out["_usage"] = {**usage, "batch_id": batch.id, "cost_usd": round(cost, 4), "model": MODEL}
    return out
