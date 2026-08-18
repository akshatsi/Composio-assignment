# Prerequisites — 100-App Agent Toolkit Research

Before writing a line of the actual research agent, get all of this in place. Nothing here needs a paid plan — the task explicitly allows "gated behind payment" to be a finding, not a blocker.

---

## 1. Accounts & API keys you need

| What | Why | Cost |
|---|---|---|
| **Composio account + API key** | The task explicitly wants Composio's own SDK/MCP used to build the agent — this is the "in the spirit of the role" requirement. Sign up at [composio.dev](https://composio.dev), grab an API key from the dashboard. | Free tier is enough |
| **An LLM API key** (Anthropic Claude, or whatever the agent calls) | The agent needs a model to drive research steps, read docs, extract structured fields (auth method, self-serve vs gated, etc.) and write the final synthesis. | Pay-as-you-go, keep usage capped — 100 apps × multiple lookups adds up |
| **A web-search/fetch capability** | For the "research" step: finding and reading each app's official docs. Either an LLM-native web tool, a search API (Tavily, Serper, Bing/Google Custom Search), or Composio's own search-enabled toolkits. | Free tier usually enough for 100 lookups |
| **A browser-automation capability** (Playwright, Browserbase, or Composio's browser tool) | The task explicitly asks for **verification loops** including "browser-use" — this is separate from plain doc-fetching, since some docs pages are JS-rendered or need you to click into an auth/getting-started section. | Playwright is free; Browserbase has a free tier |
| **GitHub account** | For the source repo + README deliverable. | Free |
| **A static hosting target** (Vercel, Netlify, GitHub Pages, or Cloudflare Pages) | For the live link to the final HTML case-study page. Pick whichever you're already set up with — this is a static single HTML file, nothing fancy needed. | Free tier |

You do **not** need: paid accounts for any of the 100 apps, admin/partner access to any of them, or a Composio paid plan — the free tier covers toolkit browsing and a moderate number of connected-account/tool-schema lookups.

---

## 2. Environment setup

- [ ] Node.js ≥ 18 or Python ≥ 3.10 (pick one — match whichever Composio SDK you're using; Composio has both `composio-core` (Python) and `@composio/core` (TS/JS))
- [ ] `pip install composio_core` or `npm install composio-core` (check current package names on [docs.composio.dev](https://docs.composio.dev) — they've renamed packages before)
- [ ] `composio login` (or API key set as env var — `COMPOSIO_API_KEY`)
- [ ] LLM API key set as env var (e.g. `ANTHROPIC_API_KEY`)
- [ ] Search/browser tool credentials set as env vars
- [ ] A local `.env.example` committed to the repo so the README's "how to run" section is reproducible without leaking your own keys

---

## 3. Before touching the agent — decide these

- [ ] **Output schema first.** Nail down the exact fields per app (category, one-liner, auth method(s), self-serve vs gated, API surface breadth, MCP existence, buildability verdict, evidence URL, +2 more of your choosing) as a strict JSON schema. The agent should be forced to emit this shape — free text here makes the "cluster and find patterns" step much harder later.
- [ ] **Evidence requirement.** Decide now that every field must carry a source URL, and that "I couldn't find X" is a valid, recorded value — not a skipped row. This is what makes the accuracy-verification step credible later.
- [ ] **Sampling plan for verification.** Pick your cross-check sample size and method *before* running the full batch (e.g. random 15–20 of 100, stratified across categories) so you're not accused of cherry-picking easy wins after the fact.
- [ ] **Two-pass structure.** Plan for a first pass (fast, wide, some errors) and a second pass informed by what the verification pass caught — the task wants you to *show* accuracy improving, so the pipeline needs to be built to run twice by design, not once with manual patching.
- [ ] **Rate limits / cost ceiling.** 100 apps × (search + doc fetch + LLM extraction + browser verification on a subset) can burn tokens and API quota fast — set a budget and a concurrency cap before running the full batch, not after.
- [ ] **Where a human is required.** Decide in advance which categories of finding you will *not* trust to automation (e.g. "self-serve vs gated" often requires actually attempting a signup flow or reading a contact-sales page that renders differently for bots) — this becomes the "where it needed a human" writeup the task asks for.

---

## 4.5 Architecture (as built)

```
Composio/
├── AGENT_PROMPT.md        # LLM contract — locked, loaded verbatim as the system prompt
├── DECISIONS.md           # pre-flight decisions — locked
├── data/apps.json         # the 100-app research set (id, name, hint, source_category)
├── src/
│   ├── config.py           # env loading + constants — every constant here is either from
│   │                        # DECISIONS.md or a real, verified finding (see comments)
│   ├── schema.py            # ResearchRecord (the LLM output contract) + AppResult (pipeline
│   │                        # provenance wrapper) — both Pydantic, enums enforced at parse time
│   ├── composio_client.py   # search_web / fetch_url / search_composio_toolkits / browser_task
│   ├── groq_client.py       # AGENT_PROMPT.md -> Groq JSON-mode call, retries once on bad JSON,
│   │                        # retries on Groq rate-limit errors with backoff
│   ├── research_agent.py    # research_app(app) -> AppResult — the per-app orchestration
│   ├── cost_tracker.py       # checkpointing (resumable) + a call-count safety net
│   └── sampling.py           # DECISIONS.md §3 stratified sample, split into a pre-Pass-1
│                              # baseline and a post-Pass-1 finalize step (see docstring)
├── scripts/
│   ├── run_sampling.py       # commit the category-baseline sample — run before Pass 1
│   ├── run_pass1.py           # the actual agent run — checkpointed, resumable
│   ├── run_verification.py    # STUB — needs Pass 1 output + one live browser_task test first
│   └── run_pass2.py           # STUB — needs run_verification.py's output shape first
└── output/
    ├── pass1/app_NNN.json     # one file per app, written as it completes
    ├── sample_20.json         # committed baseline sample
    ├── verification/          # (not yet populated)
    └── pass2/                 # (not yet populated)
```

**Design choice worth calling out:** Pass 1 does not use Composio "sessions"
or agentic tool-calling — it uses Composio's *direct execution* interface
(`composio.tools.execute()`), calling search/fetch/toolkit-lookup itself in
plain Python, then handing the gathered evidence to Groq purely as text for
structured extraction. This was a deliberate pivot, not the original plan:
Composio has no native Groq provider adapter (verified against
`docs.composio.dev/docs/providers.md`), and Composio's own docs describe
direct execution as the fit "for deterministic workflows and scripts" —
which is exactly what a 100-item structured-extraction batch job is. It's
also simpler and more auditable than an agentic loop: every search query
and every fetched URL is logged per app (`search_queries_used`,
`urls_fetched` in `AppResult`), instead of being buried in a tool-call
trace.

## 4.6 How to run

```bash
cd "Composio "   # note the trailing space in the folder name
source .venv/bin/activate

python -m scripts.run_sampling         # commits the 20-app baseline sample once
python -m scripts.run_pass1 --dry-run  # first 10 apps, proves the pipeline end-to-end
python -m scripts.run_pass1            # the remaining ~90 — safe to Ctrl-C and re-run
```

Progress prints per app (`[ 71] Notion  -> ok`); results land one JSON file
per app in `output/pass1/`. Verification and Pass 2 aren't runnable yet —
see the STUB docstrings in `scripts/run_verification.py` and
`scripts/run_pass2.py` for exactly what's left and why.

## 4.7 Real findings from building this (not assumptions)

Every one of these was hit live while wiring the pipeline, not predicted in
advance — worth knowing before running the full batch:

- **`.env` was malformed** (`KEY: value` instead of `KEY=value`, which
  silently breaks `python-dotenv`). Fixed.
- **The installed `composio-core` package (0.7.21) was the legacy SDK** —
  no `.tools.get()/.execute()` at all, just the old `ComposioToolSet`-era
  surface (`.actions`, `.apps`, `.integrations`). Swapped for the current
  `composio` package (0.19.0), which matches the docs.
- **No web-search/scraping toolkit needs connecting.** `COMPOSIO_SEARCH`
  (22 tools — web search, URL-to-markdown fetch, etc.) and `BROWSER_TOOL`
  (AI-driven cloud browser) are both `NO_AUTH` — they work with just the
  Composio API key already in `.env`. This is what Pass 1 and the planned
  verification pass use.
- **`tools.execute()` requires a toolkit version** and rejects `"latest"`
  for manual execution (`ToolVersionRequiredError`). The toolkit-versioning
  docs page 404'd while researching this, so the pipeline currently uses
  the SDK's `dangerously_skip_version_check=True` escape hatch
  (`src/config.py`) — worth tightening to a pinned version once that docs
  page is findable.
- **This Groq account has no Llama 3.x models at all** — `client.models.
  list()` returned none live. Using `openai/gpt-oss-120b` instead (verified
  to support `response_format={"type": "json_object"}`), a reasoning model
  that spends real tokens on hidden reasoning before its visible answer.
- **This Groq account is on the free tier: 8,000 tokens/minute** for that
  model. A single extraction call (system prompt + 2 fetched doc pages) was
  already ~8,179 tokens on the first attempt and got HTTP 413'd — the
  original DECISIONS.md §5 concurrency plan (5 → 10 parallel workers) is
  **not safe on this tier**, since several calls in parallel share the same
  per-minute budget regardless of individual size. Fixed by trimming fetched
  page length and defaulting `run_pass1.py` to sequential (concurrency=1);
  see `src/config.py` and `src/groq_client.py` for the reproduced error and
  the backoff-retry mitigation. This also changes the time estimate for a
  full run — see the open questions below.
- **`DECISIONS.md §3`'s sampling plan has an internal inconsistency**: it
  states "Sample size: 20" but lists a 20-app category baseline *plus* two
  "override" strata (up to 5 each) without saying whether overrides replace
  baseline members or are simply added on top. `src/sampling.py` currently
  takes the union and reports the true final count rather than silently
  forcing it back to 20 — flagged for you to confirm or correct.

## 4.8 Status of the open questions

1. **Cost cap — resolved, and it's not a dollar cap.** The user checked the
   real Groq dashboard: this account has no billing at all. It's a free
   tier gated by hard rate limits instead — 8,000 TPM, 30 requests/min,
   1,000 requests/day, **200,000 tokens/day**. Requests/day isn't binding
   for 100 apps (~100-140 Groq calls total). Tokens/day **is** binding: real
   measured calls (Stripe 3,207 tokens, GitHub 3,744 tokens, both with
   `reasoning_effort="low"` already applied) put the realistic per-app cost
   at ~3,500 tokens, so 100 apps ~= 350,000 tokens — **over the 200k/day
   cap**. About half of every call is the fixed AGENT_PROMPT.md system
   prompt, repeated per app by design (single source of truth). Fix: added
   a persistent daily-token counter (`src/cost_tracker.py`,
   `output/daily_usage.json`) that stops the run cleanly before crossing
   180,000 tokens (safety margin under the real 200k cap) instead of
   letting Groq 429 mid-batch. **A full Pass 1 run now spans 2 calendar
   days** — checkpointing already supports this with zero extra code: stop
   today, re-run tomorrow, already-done apps are skipped automatically.
2. **Pacing — confirmed OK by the user.** Sequential (concurrency=1),
   ~10-15 minutes of wall-clock time for however many apps a day's token
   budget covers (roughly 50-55 apps/day at ~3,500 tokens each against the
   180k safety cap).
3. **Sampling ambiguity — explained, not yet decided.** Using the union
   default (nothing dropped from the sample, final count may exceed 20)
   unless told otherwise.
4. **`reasoning_effort="low"` added** after discovering it live: cut
   reasoning-token overhead ~80% on a toy prompt (62 -> 12 tokens) with no
   correctness loss on the real extraction task — necessary to make the
   daily budget math work at all.
5. **A second real bug found and fixed during this round of testing:**
   Groq's own JSON-mode validator occasionally rejects a generation as
   `json_validate_failed` (HTTP 400) even when the model's output was
   well-formed JSON matching the schema — reproduced once on Stripe,
   succeeded on an identical immediate retry. Treated as transient (short
   retry, no prompt change, no long backoff) in `src/groq_client.py`.

Real Groq calls made so far across all verification during this build:
Attio, Notion (x2), Stripe (x2, one of which hit the transient 400 above),
GitHub, Twilio, Mailchimp — nine calls, all real, well inside today's
budget. Nothing beyond that has run yet.

## 4.9 Finishing all 100 today: per-model fallback

The user needs all 100 apps done today, which the single-model daily
budget doesn't allow (§4.8.1). Added a fallback chain
(`GROQ_MODEL_FALLBACKS` in `src/config.py`): once the primary model's daily
counter hits the safety cap, `CostTracker.pick_model()` automatically moves
to the next model, tracked separately per model in
`output/daily_usage.json`. This also happens to be how the "is the 8k
TPM/200k daily limit per-model or account-wide?" question gets answered
empirically rather than guessed — if calls to a fallback model keep
succeeding after the primary is exhausted, that confirms per-model budgets.

All three models were individually verified on **real apps**, not just a
toy prompt, before being trusted in the chain:

| Model | Real test app | Total tokens | Quality | Notes |
|---|---|---|---|---|
| `openai/gpt-oss-120b` | Attio, Notion, Stripe, GitHub | ~3,200-3,800 | Good | Primary. `reasoning_effort="low"`. |
| `qwen/qwen3.6-27b` | Twilio | 3,542 | Good, comparable to primary | Most token-efficient of the three. Rejects `reasoning_effort="low"` (400) — must be `"none"`. |
| `openai/gpt-oss-20b` | Mailchimp | 4,143 | Good | Rejects `reasoning_effort="low"` specifically (consistent `json_validate_failed`, reproduced twice) — works fine with the parameter omitted entirely, but then burns *more* reasoning tokens by default (992) than the 120b model does at low effort — least efficient of the three despite being the smallest model. Kept last in the chain for that reason. |

`AppResult.llm_model` records which model produced each record, so the
verification pass can check whether quality actually holds up per model
rather than assuming it does.

## 4.10 Verification — real results

25 apps (the stratified sample) were independently re-researched by three parallel agents that
never saw Pass 1's answers — fresh web search + fetch, real docs, `"unknown"` where the docs
genuinely didn't say — producing `output/ground_truth.json`. `BROWSER_TOOL` (the planned browser-use
loop) returned a live 403 ("temporarily disabled by the administrator") on this account, so it
isn't part of this build's verification story — recorded as a real limitation, not routed around
with something fake.

| Stage | Overall accuracy (n=25) |
|---|---|
| Pass 1 alone vs. ground truth | **61.6%** |
| Pass 1 + targeted Pass 2 (skeptical re-check of the 24 flagged apps) vs. ground truth | **56.8%** |

The targeted re-check made things *worse*, not better — reported as-is rather than smoothed over.
Two things changed between passes at once: the skeptical prompt, and the fact that by the time
Pass 2 ran, the two stronger models had already hit their real daily token caps, so Pass 2 had to
run on `openai/gpt-oss-20b`, the weakest model in the fallback chain. That's a genuine confound
this build can't cleanly separate. What *is* clean: `mcp_exists` got specifically worse under the
skeptical prompt (missed several officially-documented MCP servers, defaulting to "no") — the same
false-optimism-to-false-pessimism pattern a much larger reference submission for this identical
assignment also found. A skeptical re-pass is not, by itself, a verification strategy.

Only 25 of 100 apps were independently checked — the page states this plainly rather than letting
the sample's accuracy number imply anything about the other 75.

## 5. Deliverable checklist (so the agent's output maps cleanly to what's due)

- [ ] Single self-contained HTML page: findings table, patterns/insights up top, agent description, live proof, verification results (first pass vs second pass accuracy)
- [ ] Deployed + live link
- [ ] Source repo with README explaining how to run the research agent (this file is the start of that)
- [ ] Honest "where it got it wrong" section — do not scrub failures before publishing
