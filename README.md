# 100 Apps, Profiled

A research agent that profiles 100 developer-facing tools — auth methods, API breadth, MCP/Composio support, pricing, and buildability — using Composio's direct-execution SDK and Groq for structured extraction. Results are published as a single self-contained HTML page.

→ **[View the live findings page](index.html)**

---

## How it works

The agent runs in two passes over a list of 100 apps (`data/apps.json`):

1. **Pass 1 — wide extraction.** For each app, it searches the web, fetches the official API docs, checks Composio's toolkit list, and calls Groq to extract a strict JSON record. Every field is either a typed enum or `"unknown"` — no free text. Results are checkpointed one file per app so the run is resumable.

2. **Verification — 25-app stratified sample.** Three parallel agents re-researched the same 25 apps from scratch (fresh search, no Pass 1 answers visible) to produce a ground truth. Pass 1 accuracy against that ground truth: **61.6%**.

3. **Pass 2 — targeted re-check.** The 24 flagged apps were re-run with a skeptical prompt. Accuracy: **56.8%** — worse, not better. The confound: by the time Pass 2 ran, both stronger models had hit their daily token caps, so it ran on the weakest fallback. Reported as-is.

The pipeline uses **Composio's direct-execution interface** (`composio.tools.execute()`) rather than agentic tool-calling — every search query and fetched URL is logged per app, making the extraction fully auditable.

---

## Project structure

```
├── data/apps.json          # 100-app research set
├── src/
│   ├── config.py           # env loading + constants
│   ├── schema.py           # ResearchRecord + AppResult (Pydantic, enums enforced)
│   ├── composio_client.py  # search_web / fetch_url / search_composio_toolkits
│   ├── groq_client.py      # Groq JSON-mode call with retry + backoff
│   ├── research_agent.py   # per-app orchestration
│   ├── cost_tracker.py     # daily token counter + model fallback
│   └── sampling.py         # stratified 25-app sample (seed=42)
├── scripts/
│   ├── run_sampling.py     # generate + commit the sample before Pass 1
│   ├── run_pass1.py        # main agent run — checkpointed, resumable
│   ├── run_verification.py
│   └── run_pass2.py
├── output/
│   ├── pass1/              # one JSON file per app
│   ├── ground_truth.json   # 25-app independent re-research
│   ├── verification_report.json
│   └── pass2/
├── AGENT_PROMPT.md         # system prompt loaded verbatim — do not edit mid-run
├── DECISIONS.md            # pre-flight decisions (schema, sampling plan, cost ceiling)
├── build_page.py           # renders output/ → index.html
└── index.html              # the final deliverable
```

---

## Running it

```bash
# 1. Install dependencies
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 2. Set env vars
cp .env.example .env
# fill in: COMPOSIO_API_KEY, GROQ_API_KEY

# 3. Commit the verification sample (do this once, before Pass 1)
python -m scripts.run_sampling

# 4. Dry run — first 10 apps
python -m scripts.run_pass1 --dry-run

# 5. Full run — safe to Ctrl-C and resume
python -m scripts.run_pass1

# 6. Rebuild the HTML page
python build_page.py
```

Progress prints per app: `[ 71] Notion → ok`. Already-done apps are skipped on resume.

---

## Rate limits & token budget

This project ran on Groq's free tier: **200,000 tokens/day** per model. At ~3,500 tokens per app, 100 apps ≈ 350,000 tokens — over the single-model daily cap. The pipeline handles this automatically:

- `src/cost_tracker.py` stops the run cleanly at 180,000 tokens (safety margin), not mid-request.
- `src/config.py` defines a fallback model chain. Once the primary model's daily counter is full, it moves to the next. Restart tomorrow and already-done apps are skipped.
- `AppResult.llm_model` records which model produced each record.

**A full Pass 1 run spans 2 calendar days.** That's a real constraint, not a bug.

---

## What the agent got wrong

Pass 1 accuracy was **61.6%** on the 25-app sample. The main failure modes:

- **`mcp_exists`** — most common error. The agent defaulted to `"no"` for recently-released MCP servers that weren't yet indexed in search results.
- **`rate_limit_tier`** — rarely documented publicly; the agent guessed `"unknown"` correctly most of the time but occasionally hallucinated a tier from marketing copy.
- **`self_serve`** — contact-sales pages render differently for bots; the agent frequently misread gated apps as `"freemium"`.

Pass 2's skeptical re-prompt overcorrected on `mcp_exists` (missed several officially-documented servers) and ran on a weaker model due to token exhaustion. The two effects couldn't be separated cleanly — documented as a real limitation.

Only 25 of 100 apps were independently verified. The accuracy number does not imply anything about the other 75.

---

## Where a human was required

- **`self_serve` on contact-sales pages** — bot-rendered pages don't show pricing; requires actually attempting signup.
- **Enterprise SSO auth details** — actual SAML/OIDC mechanism only appears in admin docs behind a login.
- **`buildability_verdict = "hard"`** — requires attempting the Getting Started flow, not just reading it.
- **`rate_limit_tier` for paid tiers** — not publicly documented; needs a support ticket or empirical test.
- **`mcp_exists` for apps < 6 months old** — docs lag the ecosystem by weeks.
- **`BROWSER_TOOL`** — returned a live 403 ("temporarily disabled by the administrator") on this Composio account. Browser verification was not available; recorded as a real limitation.
