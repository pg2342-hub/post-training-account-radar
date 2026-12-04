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
    ], today="2026-11-20")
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


def test_old_postings_are_ignored():
    r = signals.read_jobs([job("ML Engineer", "Fine-tuning models for agents.", posted="2025-11-06")], today="2026-12-04")
    assert r["signals"] == {} and r["open_roles"] == 0


def test_agent_and_feedback_words_skip_sales_roles():
    r = signals.read_jobs([job("Account Executive", "Sell our AI agents. Customer feedback loops drive our roadmap.")])
    assert r["signals"] == {}
    r = signals.read_jobs([job("Product Engineer", "Build the AI agents. Customer feedback loops drive our roadmap.")])
    assert {"agent_product", "feedback_loop"} <= set(r["signals"])


def test_hard_to_trace_is_not_an_agent_signal():
    r = signals.read_jobs([job("Software Engineer", "Debug hard-to-trace issues and plan vehicle trajectory.")])
    assert "agent_product" not in r["signals"]


def test_short_name_needs_its_domain():
    from radar.sources import _board_matches
    other = [{"title": "Researcher", "url": "https://jobs.ashbyhq.com/bigco/1", "text": "Open roles at BigCo."}]
    assert not _board_matches({"name": "Open", "website": "https://open.cx"}, other)
    own = [{"title": "AE", "url": "https://jobs.ashbyhq.com/open/1", "text": "Join us at open.cx."}]
    assert _board_matches({"name": "Open", "website": "https://open.cx"}, own)


def test_blocked_slug_is_never_probed(monkeypatch):
    from radar import sources
    tried = []
    monkeypatch.setattr(sources, "_cached", lambda name, fn: fn())
    monkeypatch.setattr(sources, "BOARDS", {"ashby": lambda s: tried.append(s)})
    sources.find_board({"name": "Open", "website": ""}, blocked={"openai"})
    assert "openai" not in tried and "open" in tried


def test_skill_lists_and_prompt_tuning_are_not_training():
    for title, text in [
        ("Forward Deployed Engineer, AI", "You will fine-tune prompts and configurations for each customer."),
        ("AI Engineer", "Experience with prompt engineering, fine-tuning, or building AI agents."),
        ("Machine Learning Engineer", "Familiarity with reinforcement learning is a plus."),
        ("Research Intern, AI", "Our team post-trains open-weight models."),
    ]:
        assert "post_training" not in signals.read_jobs([job(title, text)])["signals"], text
    r = signals.read_jobs([job("ML Engineer", "You will fine-tune open-weight models on our support transcripts.")])
    assert "post_training" in r["signals"]


def test_quote_stops_at_a_section_break():
    r = signals.read_jobs([job("Software Engineer", "Build the AI agents that review code.\n\n\nCAREERS")])
    assert "CAREERS" not in r["signals"]["agent_product"]["quote"]


def test_quote_keeps_its_first_letter():
    r = signals.read_jobs([job("Member of Product Staff, Post-Training", "Train models.")])
    assert r["signals"]["post_training"]["quote"].startswith("Member")
