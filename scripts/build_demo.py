"""Write docs/index.html from data/radar.json, then add the shared site chrome.

    python scripts/build_demo.py
"""

from __future__ import annotations

import datetime as dt
import html
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from demo_chrome import chrome  # noqa: E402

REPO = "post-training-account-radar"
SIGNAL_ORDER = ["post_training", "evals", "agent_product", "open_models", "feedback_loop"]
SIGNAL_SHORT = {"post_training": "Training", "evals": "Evals", "agent_product": "Agent",
                "open_models": "Open models", "feedback_loop": "Feedback"}
LABELS = {"post_training": "Hiring to post-train models", "evals": "Owns evals", "agent_product": "Ships an agent",
          "open_models": "Runs open-weight models", "feedback_loop": "Collects expert or user feedback"}


def slim(a: dict) -> dict:
    b = a.get("brief") or None
    if b and b.get("dropped"):
        b = {"dropped": b["dropped"]}
    return {
        "name": a["name"],
        "about": a.get("one_liner") or a.get("note") or "",
        "source": a.get("source", ""),
        "score": a.get("score", 0),
        "signals": {k: {"quote": v["quote"], "role": v["role"], "url": v["url"], "posted": v.get("posted", "")}
                    for k, v in a["signals"].items()},
        "ml_roles": len(a.get("ml_roles") or []),
        "open_roles": a.get("open_roles", 0),
        "board": a.get("board") or {},
        "hf": ({"count": a["hf"]["post_training_count"], "url": a["hf"]["url"], "example": a["hf"]["post_training_models"][0]}
               if a.get("hf") and a["hf"].get("post_training_count") else None),
        "brief": b,
    }


def timeline(accts: list[dict], generated: str) -> str:
    """One square per company, placed in the week its newest training post went up (last 120 days)."""
    end = dt.date.fromisoformat(generated)
    weeks = 18
    start = end - dt.timedelta(days=7 * weeks - 1)
    cols: list[list[str]] = [[] for _ in range(weeks)]
    undated = 0
    for a in accts:
        ev = a["signals"].get("post_training")
        if not ev:
            continue
        if not ev["posted"]:
            undated += 1
            continue
        d = dt.date.fromisoformat(ev["posted"][:10])
        i = (d - start).days // 7
        if 0 <= i < weeks:
            cols[i].append(a["name"])
    tallest = max(4, max(len(c) for c in cols))
    cell, gap, left, top, bottom = 22, 4, 8, 10, 40
    w = left * 2 + weeks * (cell + gap) - gap
    h = top + tallest * (cell + gap) + bottom
    out = [f'<svg class="tl" viewBox="0 0 {w} {h}" role="img" aria-label="Companies by the week their newest post-training job post went up">']
    base = top + tallest * (cell + gap)
    for i, names in enumerate(cols):
        x = left + i * (cell + gap)
        for j, n in enumerate(names):
            y = base - (j + 1) * (cell + gap) + gap
            out.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="4" class="sq" data-name="{html.escape(n)}">'
                       f'<title>{html.escape(n)}</title></rect>')
        wk = start + dt.timedelta(days=7 * i)
        if i % 3 == 0 or i == weeks - 1:
            out.append(f'<text x="{x + cell / 2}" y="{base + 18}" text-anchor="middle" class="ax">{wk.strftime("%b %-d")}</text>')
        if names:
            out.append(f'<text x="{x + cell / 2}" y="{base - len(names) * (cell + gap) - 2}" text-anchor="middle" class="ct">{len(names)}</text>')
    out.append(f'<line x1="{left}" x2="{w - left}" y1="{base + 1}" y2="{base + 1}" class="bl"/>')
    out.append("</svg>")
    note = f" {undated} more posts carry no date." if undated else ""
    return "".join(out), note


def main():
    d = json.loads(Path("data/radar.json").read_text())
    c = d["counts"]
    accts = [slim(a) for a in d["accounts"]]
    pt = [a for a in accts if "post_training" in a["signals"]]
    ev = [a for a in accts if "post_training" not in a["signals"] and "evals" in a["signals"]]
    u = d.get("brief_usage") or {}
    tl_svg, tl_note = timeline(accts, d["generated"])
    briefed = [a for a in accts if a["brief"] and not a["brief"].get("dropped")]
    fits = {f: sum(1 for a in briefed if a["brief"]["fit"] == f) for f in ("strong", "possible", "weak")}
    dropped = [a for a in accts if a["brief"] and a["brief"].get("dropped")]
    cost = u.get("cost_usd")
    written = u.get("briefs_written", len(briefed) + len(dropped))
    per = (cost / max(1, written)) if cost is not None else None
    run_date = dt.date.fromisoformat(d["generated"]).strftime("%B %-d, %Y")

    cost_html = ""
    if cost is not None:
        reused = len(briefed) + len(dropped) - written
        cost_html = (f'<p class="point">The last brief run wrote {written} briefs in one Message Batch for '
                     f'<b>${cost:.2f}</b> in total, about ${per:.3f} per account ({u.get("input", 0):,} input and '
                     f'{u.get("output", 0):,} output tokens, {u.get("cache_read", 0):,} read from the prompt cache). '
                     + (f"The other {reused} briefs on this page were reused, because their evidence had not changed. " if reused > 0 else "")
                     + "A weekly run only pays for accounts whose evidence changed.</p>")
    else:
        cost_html = '<p class="point">No brief run yet in this data.</p>'

    page = TEMPLATE
    for k, v in {
        "__DATA__": json.dumps({"accounts": accts}, separators=(",", ":")).replace("</", "<\\/"),
        "__CHECKED__": str(c["companies_checked"]),
        "__BOARDS__": str(c["with_public_job_board"]),
        "__ANY__": str(c["with_any_signal"]),
        "__PT__": str(len(pt)),
        "__EV__": str(len(ev)),
        "__STRONG__": str(fits["strong"]),
        "__POSSIBLE__": str(fits["possible"]),
        "__WEAK__": str(fits["weak"]),
        "__BRIEFED__": str(len(briefed)),
        "__DROPPED__": str(len(dropped)),
        "__RUNDATE__": run_date,
        "__TIMELINE__": tl_svg,
        "__TLNOTE__": tl_note,
        "__COST__": cost_html,
    }.items():
        page = page.replace(k, v)
    Path("docs").mkdir(exist_ok=True)
    Path("docs/index.html").write_text(chrome(page, REPO), encoding="utf-8")
    print("wrote docs/index.html:", len(accts), "accounts,", len(briefed), "briefs")


TEMPLATE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Post-training account radar</title>
<meta name="description" content="A weekly read of public job posts that finds AI product companies staffing up to train their own models (__PT__ of __CHECKED__ this week), with a first-call brief for each.">
<style>
.head{padding:8px 0 0}
.head h1{margin:40px 0 14px}
.head .lead{max-width:40em}
.layout{display:grid;grid-template-columns:minmax(0,1fr) 270px;gap:56px;align-items:start;margin-top:8px}
.side{position:sticky;top:24px;margin-top:64px;display:grid;gap:22px;font-size:14px;color:var(--ink-2)}
.side h3{margin:0 0 6px;font:500 13px/1.3 var(--sans);color:var(--ink)}
.side p{margin:0}
.side nav a{display:block;padding:5px 0;color:var(--ink-2);text-decoration:none;border-bottom:1px solid var(--rule-soft)}
.side nav a:hover{color:var(--ink)}
.side pre{font-size:12px;margin:6px 0 0;white-space:pre-wrap}
.point{font-size:17px;max-width:40em;margin:0 0 14px}
.point b{font-weight:500}
.seg{display:flex;width:fit-content;max-width:100%;flex-wrap:wrap;gap:2px;padding:3px;border:1px solid var(--rule);border-radius:999px;margin:0;background:#f7f7f5}
.seg button{min-height:34px;padding:0 14px;border:0;border-radius:999px;background:transparent;color:var(--ink-2);font:500 14px/1 var(--sans);cursor:pointer}
.seg button span{font-weight:400;opacity:.8}
.seg button[aria-checked=true]{background:var(--ink);color:var(--paper)}
.rule{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.rule div{border:1px solid var(--rule);border-radius:16px;padding:20px 22px;background:#f7f7f5}
.rule div:last-child{background:var(--ink);color:var(--paper);border-color:var(--ink)}
.rule h3{margin:0 0 6px;font:300 22px/1.2 var(--serif)}
.rule p{margin:0 0 10px;font-size:15px;opacity:.85}
.rule ul{margin:0;font-size:15px;padding-left:1.2em}
.rule div:last-child li::marker{color:rgb(244 242 236/.6)}

/* result card: state switch, summary bar, board */
.radar{margin:36px 0 0;border:1px solid var(--rule);border-radius:16px;background:#f7f7f5;overflow:hidden}
.rtop{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px 24px;padding:16px 20px;border-bottom:1px solid var(--rule)}
.rtop p{margin:0;color:var(--ink-2);font-size:14px}
.rtop p b{color:var(--ink);font-weight:500}
.sum{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));border-bottom:1px solid var(--rule)}
.sum div{padding:16px 20px}
.sum div+div{border-left:1px solid var(--rule-soft)}
.sum b{display:block;font:300 36px/1 var(--serif);font-variant-numeric:tabular-nums}
.sum span{display:block;color:var(--ink-2);font-size:13px;line-height:1.35;margin-top:6px}
.board{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px;padding:20px}
.tile{all:unset;box-sizing:border-box;display:flex;flex-direction:column;gap:10px;padding:16px;border:1px solid var(--rule);border-radius:12px;background:var(--paper);cursor:pointer;transition:transform .2s var(--ease),box-shadow .2s;min-width:0}
.tile:hover,.tile:focus-visible{transform:translateY(-2px);box-shadow:0 8px 16px -10px rgb(27 26 23/.45)}
.board .tile[aria-pressed=true]{background:var(--paper);color:var(--ink);border-color:var(--ink);box-shadow:0 0 0 1px var(--ink)}
.tile:focus-visible{outline:2px solid var(--green);outline-offset:2px}
.trow{display:flex;justify-content:space-between;align-items:flex-start;gap:10px}
.tname{font:300 21px/1.15 var(--serif);overflow-wrap:anywhere}
.tabout{color:var(--ink-2);font-size:13px;line-height:1.4;margin-top:3px}
.tscore{font:300 28px/1 var(--serif);font-variant-numeric:tabular-nums;text-align:right}
.tscore span{display:block;font:400 11px/1.2 var(--mono);color:var(--ink-2);margin-top:3px}
.dots{display:flex;gap:4px}
.dots i{width:14px;height:14px;border-radius:3px;border:1.5px solid var(--rule)}
.dots i.on{background:var(--green);border-color:var(--green)}
.ttrain{font-size:14px;line-height:1.4;margin:0}
.fit{display:inline-flex;align-items:center;min-height:24px;padding:0 10px;border-radius:999px;font:500 11px/1 var(--mono);letter-spacing:.06em;width:fit-content}
.fit.strong{background:var(--green-wash);color:var(--green-deep, var(--green))}
.fit.possible{border:1.5px solid var(--ink);color:var(--ink)}
.fit.weak{border:1.5px dashed var(--ink-2);color:var(--ink-2)}
.fit.none{color:var(--ink-2);padding:0}
.more{display:flex;justify-content:center;padding:0 20px 20px}
.more button{min-height:36px;padding:0 18px;border:1px solid var(--rule);border-radius:999px;background:var(--paper);font:500 14px/1 var(--sans);color:var(--ink);cursor:pointer}
.legend{display:flex;flex-wrap:wrap;gap:6px 18px;padding:12px 20px;border-top:1px solid var(--rule);color:var(--ink-2);font-size:13px}
.legend .dots{margin-right:4px}

/* account detail */
.detail{border-top:1px solid var(--rule);background:var(--paper);padding:22px 24px}
.detail[hidden]{display:none}
.dhead{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:8px 20px}
.dhead h3{margin:0;font:300 28px/1.15 var(--serif)}
.dhead p{margin:0;color:var(--ink-2);font-size:14px}
.brief{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px 28px;margin:18px 0 6px}
.brief div{min-width:0}
.brief h4{margin:0 0 4px;font:500 12px/1.3 var(--mono);color:var(--ink-2);letter-spacing:.04em}
.brief p{margin:0;font-size:15px;line-height:1.45}
.brief .wide{grid-column:1/-1}
.ev{list-style:none;margin:16px 0 0;padding:0;display:grid;gap:12px}
.ev li{border-top:1px solid var(--rule-soft);padding-top:12px}
.ev b{font:500 13px/1.3 var(--sans)}
.ev q{display:block;font:300 italic 17px/1.45 var(--serif);margin:4px 0}
.ev small{color:var(--ink-2);font-size:13px}
.ev .cited{font:400 11px/1 var(--mono);border:1px solid var(--green);color:var(--green);border-radius:999px;padding:3px 7px;margin-left:6px;vertical-align:1px}
.dropped{color:var(--ink-2);font-size:14px;margin:14px 0 0}

/* signature visual: week of each training post */
.tlwrap{border:1px solid var(--rule);border-radius:16px;background:#f7f7f5;padding:18px 18px 10px;overflow:hidden}
.tl{display:block;width:100%;height:auto}
.tl .sq{fill:var(--green);cursor:pointer}
.tl .sq.lit{fill:var(--ink)}
.tl .ax{font:400 11px var(--mono);fill:var(--ink-2)}
.tl .ct{font:400 11px var(--mono);fill:var(--ink-2)}
.tl .bl{stroke:var(--rule)}
.tlcap{color:var(--ink-2);font-size:13px;margin:8px 0 0}
.checks{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin-top:6px}
.checks div{border:1px solid var(--rule);border-radius:16px;background:#f7f7f5;padding:16px 18px}
.checks b{display:block;font:300 30px/1 var(--serif);font-variant-numeric:tabular-nums}
.checks span{display:block;color:var(--ink-2);font-size:13px;margin-top:6px;line-height:1.4}
@media (max-width:1000px){
 .layout{grid-template-columns:minmax(0,1fr);gap:0}
 .side{position:static;margin-top:48px;order:2}
 .rule{grid-template-columns:1fr}
}
@media (max-width:760px){
 .sum{grid-template-columns:repeat(2,minmax(0,1fr))}
 .sum div+div{border-left:0}
 .sum div{border-top:1px solid var(--rule-soft)}
 .sum div:first-child{grid-column:1/-1;border-top:0}
 .brief{grid-template-columns:1fr}
 .checks{grid-template-columns:1fr}
 .board{padding:14px;grid-template-columns:1fr}
 .detail{padding:18px}
}
@media (prefers-reduced-motion:reduce){.tile{transition:none}}
</style></head><body><main>

<div class="head">
<h1>Post-training account radar</h1>
<p class="lead">Every week it reads the public job posts of a few hundred AI product companies, finds the ones that are staffing up to train their own models, and writes a first-call brief for each one. Every brief cites the job-post sentences it relies on, and code checks those citations and its numbers before it is shown.</p>
</div>

<section class="radar" aria-labelledby="radar-h">
  <div class="rtop">
    <div class="seg" role="radiogroup" aria-label="Which accounts to show" id="state">
      <button type="button" role="radio" aria-checked="true" data-s="pt">Hiring to post-train&nbsp; <span>__PT__</span></button>
      <button type="button" role="radio" aria-checked="false" data-s="ev">Agents and evals, no training yet&nbsp; <span>__EV__</span></button>
      <button type="button" role="radio" aria-checked="false" data-s="all">Any signal&nbsp; <span>__ANY__</span></button>
    </div>
    <p id="radar-h">Run of <b>__RUNDATE__</b>: <b>__CHECKED__</b> companies checked, <b>__BOARDS__</b> with a public job board</p>
  </div>
  <div class="sum" id="sum" aria-live="polite"></div>
  <div class="board" id="board"></div>
  <div class="more" id="more" hidden><button type="button"></button></div>
  <div class="detail" id="detail" hidden></div>
  <div class="legend"><span class="dots"><i class="on"></i></span><span>Each square is one signal, in order: training, evals, agent, open models, feedback. Score is out of 100. Select a company to read its brief and the posts behind it.</span></div>
</section>

<div class="layout">
<div class="content">
  <h2 id="why">Why job posts</h2>
  <p class="point">A company that decides to post-train its own models has to hire for it first, and the job post says so in plain words: the reward models, the RL environments, the evals it already runs, and often the open-weight model it serves. That post shows up weeks before any announcement, and it often names the team the role sits in.</p>
  <p class="point">The radar scores five signals. Hiring to post-train counts most (40 points), then owning evals (20), shipping an agent (15), running open-weight models (15), and collecting expert or user feedback (10). Recent post-training checkpoints on Hugging Face add 10. Training, eval, and model words only count in AI and ML roles, a training word inside a list of nice-to-have skills does not count, and posts older than 120 days are ignored.</p>

  <h2 id="timeline">When the training roles went up</h2>
  <div class="tlwrap">__TIMELINE__</div>
  <p class="tlcap">One square per company, in the week of its newest post-training job post, over the last 18 weeks. Select a square to open that company above.__TLNOTE__</p>

  <h2 id="checks">How a brief is checked</h2>
  <p class="point">Claude reads only what the radar found for one company: its one-line description, the quoted sentences, and its open AI roles. Code then checks every brief before it is shown.</p>
  <div class="checks">
    <div><b>__BRIEFED__</b><span>briefs passed every check</span></div>
    <div><b>__DROPPED__</b><span>briefs dropped for failing one</span></div>
    <div><b>__STRONG__ / __POSSIBLE__ / __WEAK__</b><span>strong, possible and weak fit among the briefs shown</span></div>
  </div>
  <div class="rule" style="margin-top:16px">
    <div><h3>What code checks</h3><ul><li>Every cited evidence id exists for that company.</li><li>Every number written in digits appears in its input.</li><li>Each field stays inside its word limit.</li></ul></div>
    <div><h3>What happens on a failure</h3><p>The brief is dropped, not repaired. The company keeps its score and quotes, and the next run tries again.</p></div>
  </div>

  <h2 id="cost">What a run costs</h2>
  __COST__
</div>

<aside class="side" aria-label="About this build">
  <nav aria-label="On this page"><a href="#radar-h">Accounts</a><a href="#why">Why job posts</a><a href="#timeline">When the roles went up</a><a href="#checks">How a brief is checked</a><a href="#cost">What a run costs</a></nav>
  <div><h3>Data</h3><p>All public, nothing synthetic. Companies come from the YC company directory (AI-tagged, 20 to 1,500 people) plus a hand-picked list of AI product companies. Job posts come from the public Ashby, Greenhouse, and Lever job board APIs; checkpoints from the Hugging Face API. Model labs, companies that already train their own models, data vendors, and developer infrastructure are left out. Briefs are written by Claude from the quoted posts only.</p></div>
  <div><h3>Run it yourself</h3><p>Python 3.12. The brief step needs an Anthropic API key; the rest needs no key.</p><pre>pip install -r requirements.txt
python -m radar.run --no-brief
python scripts/build_demo.py</pre></div>
  <div><a class="pill" href="https://github.com/pg2342-hub/post-training-account-radar">Code on GitHub</a></div>
</aside>
</div>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
const D=JSON.parse(document.getElementById('data').textContent).accounts;
const ORDER=["post_training","evals","agent_product","open_models","feedback_loop"];
const LABEL={post_training:"Hiring to post-train models",evals:"Owns evals",agent_product:"Ships an agent",open_models:"Runs open-weight models",feedback_loop:"Collects expert or user feedback"};
const SETS={
 pt:D.filter(a=>a.signals.post_training),
 ev:D.filter(a=>!a.signals.post_training&&a.signals.evals),
 all:D};
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const ok=a=>a.brief&&!a.brief.dropped;
let state="pt",shown=12,sel=null;
const fmt=d=>d?new Date(d+"T12:00:00Z").toLocaleDateString("en-US",{month:"short",day:"numeric",year:"numeric",timeZone:"UTC"}):"date not shown";
function fitBadge(a){
 if(ok(a))return `<span class="fit ${a.brief.fit}">${a.brief.fit.toUpperCase()} FIT</span>`;
 return `<span class="fit none">No brief</span>`;
}
function summary(){
 const s=SETS[state];
 const n=f=>s.filter(a=>ok(a)&&a.brief.fit===f).length;
 const newest=s.map(a=>(a.signals.post_training||a.signals.evals||{}).posted||"").filter(Boolean).sort().pop();
 document.getElementById('sum').innerHTML=
  `<div><b>${s.length}</b><span>companies in this view</span></div>`+
  `<div><b>${n("strong")}</b><span>strong fit</span></div>`+
  `<div><b>${n("possible")}</b><span>possible fit</span></div>`+
  `<div><b>${s.filter(a=>!ok(a)).length+n("weak")}</b><span>weak fit or no brief</span></div>`+
  `<div><b>${newest?fmt(newest).replace(/, \d{4}$/,""):"none"}</b><span>newest post in view</span></div>`;
}
function board(){
 const s=SETS[state];
 const el=document.getElementById('board');
 el.innerHTML=s.slice(0,shown).map(a=>{
  const i=D.indexOf(a);
  const line=ok(a)?a.brief.what_they_would_train:((a.signals.post_training||a.signals.evals||Object.values(a.signals)[0]||{}).quote||"");
  return `<button class="tile" type="button" data-i="${i}" aria-pressed="${sel===i}" aria-controls="detail">
   <div class="trow"><div><div class="tname">${esc(a.name)}</div><div class="tabout">${esc(a.about)}</div></div>
   <div class="tscore">${a.score}<span>/100</span></div></div>
   <div class="dots" aria-label="${ORDER.filter(k=>a.signals[k]).map(k=>LABEL[k]).join(', ')}">${ORDER.map(k=>`<i class="${a.signals[k]?'on':''}" title="${LABEL[k]}"></i>`).join('')}</div>
   ${fitBadge(a)}
   <p class="ttrain">${esc(line.length>150?line.slice(0,147)+'...':line)}</p></button>`;}).join('');
 el.querySelectorAll('.tile').forEach(t=>t.addEventListener('click',()=>show(+t.dataset.i,true)));
 const m=document.getElementById('more');
 m.hidden=s.length<=shown;
 m.querySelector('button').textContent=`Show all ${s.length}`;
}
function show(i,keep){
 sel=sel===i&&keep?null:i;
 const det=document.getElementById('detail');
 document.querySelectorAll('.tile').forEach(t=>t.setAttribute('aria-pressed',String(+t.dataset.i===sel)));
 document.querySelectorAll('.tl .sq').forEach(q=>q.classList.toggle('lit',sel!==null&&q.dataset.name===D[sel].name));
 if(sel===null){det.hidden=true;return}
 const a=D[sel],b=a.brief;
 const cited=new Set(ok(a)?a.brief.evidence_ids:[]);
 let h=`<div class="dhead"><h3>${esc(a.name)}</h3><p>${a.ml_roles} open AI or ML roles of ${a.open_roles} open roles${a.board.ats?`, on ${a.board.ats[0].toUpperCase()+a.board.ats.slice(1)}`:""}</p></div>`;
 if(ok(a)){
  h+=`<div class="brief">
   <div class="wide"><h4>WHAT THEY WOULD TRAIN</h4><p>${esc(b.what_they_would_train)}</p></div>
   <div class="wide"><h4>WHY NOW</h4><p>${esc(b.why_now)}</p></div>
   <div><h4>LIKELY CHAMPION</h4><p>${esc(b.champion_role)}</p></div>
   <div><h4>FIRST QUESTION</h4><p>${esc(b.first_question)}</p></div></div>`;
 }else if(b&&b.dropped){
  h+=`<p class="dropped">The brief for this company failed a check (${esc(b.dropped.join('; '))}), so it is not shown.</p>`;
 }else{
  h+=`<p class="dropped">No brief: only companies hiring to post-train or owning evals get one, up to 30 per run.</p>`;
 }
 h+=`<ul class="ev">`+ORDER.filter(k=>a.signals[k]).map(k=>{const e=a.signals[k];
  return `<li><b>${LABEL[k]}</b>${cited.has(k)?'<span class="cited">CITED</span>':''}<q>${esc(e.quote)}</q><small>${esc(e.role)}, posted ${fmt(e.posted)}. <a href="${esc(e.url)}" rel="noopener">Job post</a></small></li>`}).join('');
 if(a.hf)h+=`<li><b>Post-training checkpoints on Hugging Face</b>${cited.has('hugging_face')?'<span class="cited">CITED</span>':''}<q>${a.hf.count} in the last 90 days, for example ${esc(a.hf.example)}</q><small><a href="${esc(a.hf.url)}" rel="noopener">Hugging Face</a></small></li>`;
 h+=`</ul>`;
 det.innerHTML=h;det.hidden=false;
 det.scrollIntoView({behavior:"smooth",block:"nearest"});
}
document.querySelectorAll('#state button').forEach(b=>b.addEventListener('click',()=>{
 document.querySelectorAll('#state button').forEach(x=>x.setAttribute('aria-checked',String(x===b)));
 state=b.dataset.s;shown=12;sel=null;document.getElementById('detail').hidden=true;
 document.querySelectorAll('.tl .sq').forEach(q=>q.classList.remove('lit'));
 summary();board();
}));
document.querySelector('#more button').addEventListener('click',()=>{shown=1e9;board()});
document.querySelectorAll('.tl .sq').forEach(q=>q.addEventListener('click',()=>{
 const i=D.findIndex(a=>a.name===q.dataset.name);
 if(state!=="pt"){document.querySelector('#state [data-s=pt]').click()}
 const pos=SETS.pt.indexOf(D[i]);if(pos>=shown){shown=1e9;board()}
 show(i,false);
}));
summary();board();
</script></body></html>
"""

if __name__ == "__main__":
    main()
