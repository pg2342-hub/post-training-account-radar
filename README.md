# Post-training account radar

Finds AI product companies that are getting ready to train their own models, from public job posts, and writes a first-call brief for each one.

Demo: https://pranavgudise.dev/post-training-account-radar/

## What it does

1. **Builds the list.** AI-tagged companies from the YC directory (20 to 1,500 people) plus a hand-picked list of AI product companies in `config/seeds.csv`. Model labs, companies that already train their own models, labeling and RL-data vendors, developer infrastructure, and companies outside the target are left out; names that should not sit in a public repo come from the `EXCLUDE_PRIVATE` secret (`config/exclude.txt`).
2. **Finds the job board.** Tries the public Ashby, Greenhouse, and Lever APIs. A guessed board only counts if it carries the company's domain or its full name, so a short name can't land on someone else's board.
3. **Reads the posts.** Five signals, each kept with the exact sentence it came from, the role, the date and the link:

   | Signal | Points | Counts in |
   |---|---|---|
   | Hiring to post-train models (RL, reward models, fine-tuning) | 40 | AI and ML roles |
   | Owns evals (eval suites, graders, LLM-as-judge) | 20 | AI and ML roles |
   | Ships an agent | 15 | engineering, product, research, data roles |
   | Runs open-weight models (Llama, Qwen, vLLM) | 15 | AI and ML roles |
   | Collects expert or user feedback | 10 | engineering, product, research, data roles |

   Recent post-training checkpoints on Hugging Face add 10. A training word inside a list of nice-to-have skills, or in an intern, design, or field role, does not count. Posts older than 120 days are ignored.
4. **Writes briefs.** Companies hiring to post-train or owning evals (up to 30) go to Claude in one Message Batch with a cached system prompt. Claude sees only the quotes and roles. Each brief gives fit, what they would train, why now, the likely champion and a first discovery question.
5. **Checks every brief in code.** Cited evidence must exist for that company, every number written in digits must appear in the input, and fields must stay in their word limits. A brief that fails is dropped. A brief is reused until the evidence behind it or the prompt changes, so a weekly run only pays for new or changed accounts.

## Run it

```
pip install -r requirements.txt
python -m pytest -q
python -m radar.run --no-brief        # collect and score; no key needed
python -m radar.run                   # plus the brief batch; needs ANTHROPIC_API_KEY
python scripts/build_demo.py          # writes docs/index.html
```

GitHub Actions runs it every Monday (`.github/workflows/radar.yml`), commits `data/radar.json` and publishes the page.

## Data

Everything is public: the YC directory (via yc-oss), the Ashby, Greenhouse, and Lever job board APIs, and the Hugging Face API. Nothing is synthetic.
