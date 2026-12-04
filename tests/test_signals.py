from radar import signals
from radar.brief import check, prompt_for


def job(title, text, url="https://x/1", posted="2026-11-20"):
    return {"title": title, "text": text, "url": url, "posted": posted}


def test_training_words_only_count_in_ml_roles():
    r = signals.read_jobs([job("Account Executive", "You will help customers fine-tune their workflows and evaluate vendors.")])
    assert "post_training" not in r["signals"] and "evals" not in r["signals"]


def test_ml_role_signals_and_quote():
    r = signals.read_jobs([job("Research Engineer, Post-Training",
        "You will build RL environments for our support agent. You will own our evals and LLM-as-judge graders. We serve Qwen with vLLM.")])
    s = r["signals"]
    assert {"post_training", "evals", "agent_product", "open_models"} <= set(s)
    assert "RL environments" in s["post_training"]["quote"] or "Post-Training" in s["post_training"]["quote"]
    assert signals.score(r, None) == 90


def test_hf_bonus_and_cap():
    r = {"signals": {k: {} for k in signals.SIGNALS}}
    assert signals.score(r, {"post_training_count": 3}) == 100


def test_newest_posting_wins():
    r = signals.read_jobs([
        job("ML Engineer", "Fine-tuning models for search.", url="old", posted="2026-08-01"),
        job("ML Engineer", "Fine-tuning models for agents.", url="new", posted="2026-11-01"),
    ])
    assert r["signals"]["post_training"]["url"] == "new"


ACCT = {"name": "Acme", "one_liner": "Support agents", "ml_roles": [{"title": "ML Engineer", "posted": "2026-11-01"}],
        "signals": {"post_training": {"quote": "Build RL training for 3 agents.", "role": "ML Engineer", "posted": "2026-11-01"}}}


def test_check_accepts_grounded_brief():
    p, ids = prompt_for(ACCT)
    b = {"fit": "strong", "what_they_would_train": "Their support agent's ticket resolution.", "why_now": "They are hiring to build RL training for 3 agents.",
         "champion_role": "Head of AI", "first_question": "Would you rather run training in-house?", "evidence_ids": ["post_training"]}
    assert check(b, p, ids) == []


def test_check_rejects_invented_number_and_unknown_id():
    p, ids = prompt_for(ACCT)
    b = {"fit": "strong", "what_they_would_train": "x", "why_now": "They raised 40 million.", "champion_role": "CTO",
         "first_question": "q?", "evidence_ids": ["funding"]}
    probs = check(b, p, ids)
    assert any("40" in x for x in probs) and any("unknown evidence" in x for x in probs)
