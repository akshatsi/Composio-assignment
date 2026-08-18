"""
Environment + constants. Every value here was verified against a real call
during setup (see README "How this was verified") rather than assumed from
docs alone, because the installed SDK version and the live Groq model list
both diverged from what the docs currently describe.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

COMPOSIO_API_KEY = os.environ.get("COMPOSIO_API_KEY")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")

if not COMPOSIO_API_KEY:
    raise RuntimeError("COMPOSIO_API_KEY missing from .env")
if not GROQ_API_KEY:
    raise RuntimeError("GROQ_API_KEY missing from .env")

# A stable identity for Composio direct-tool-execution calls. Not a real
# end-user — this is a one-off research script, not a multi-tenant product,
# so a fixed constant is correct here (see .agents/skills/composio SKILL.md,
# "Platform" guidance on session/user identity).
COMPOSIO_USER_ID = "apps-research-agent"

# As of this build (2026-08-18), the Groq account behind GROQ_API_KEY has NO
# llama-3.x chat models available (`client.models.list()` returned none —
# verified live, not assumed). openai/gpt-oss-120b was smoke-tested and
# confirmed to support response_format={"type": "json_object"}. It is a
# reasoning model: budget generous max_tokens, since reasoning tokens are
# consumed before the visible JSON answer.
GROQ_MODEL = "openai/gpt-oss-120b"
GROQ_MAX_TOKENS = 2000

# Verified live: reasoning_effort="low" cut reasoning_tokens from 62 to 12
# on a trivial prompt (~80% drop) with no loss of output correctness. Set
# low here because the real daily budget (below) requires it, not because
# effort=medium/high produced worse answers — they weren't compared on the
# actual extraction task, only on a toy prompt during setup.
GROQ_REASONING_EFFORT = "low"

# Fallback models to finish all 100 apps in one day: the 200k-tokens/day
# limit error message explicitly scopes the limit "for model
# openai/gpt-oss-120b", which reads as per-model, not account-wide — the
# fallback chain below is how that reading gets tested empirically (if a
# second model's calls succeed after the first is exhausted, that confirms
# it; src/cost_tracker.py tracks daily usage per model either way, so it's
# safe even if budgets turn out to be shared).
#
# Every model in this list was individually smoke-tested live before being
# added:
#   - openai/gpt-oss-120b: primary. Verified on 4 real apps (Attio, Notion,
#     Stripe, GitHub) — good-quality structured output.
#   - qwen/qwen3.6-27b: verified callable with JSON mode. Rejects
#     reasoning_effort="low"/"high" (400 error) -> must be "none" or
#     omitted. NOT yet verified for extraction quality on a real app.
#   - openai/gpt-oss-20b: verified callable with JSON mode, but ONLY
#     without reasoning_effort — passing "low" caused a consistent
#     json_validate_failed on this smaller model (reproduced twice). NOT
#     yet verified for extraction quality on a real app.
# Quality-unverified fallbacks are intentionally last in the chain, and
# AppResult.llm_model records which model actually produced each record so
# quality differences are traceable during verification rather than mixed
# in silently.
GROQ_MODEL_FALLBACKS = [
    "openai/gpt-oss-120b",
    "qwen/qwen3.6-27b",
    "openai/gpt-oss-20b",
]
GROQ_MODEL_REASONING_EFFORT: dict[str, str | None] = {
    "openai/gpt-oss-120b": "low",
    "qwen/qwen3.6-27b": "none",
    "openai/gpt-oss-20b": None,  # omit entirely
}

# Composio's `tools.execute()` in SDK 0.19.0 requires a toolkit version and
# rejects "latest" for manual/direct execution (verified live — raised
# ToolVersionRequiredError). The toolkit-versioning docs page 404'd during
# research, so this uses the SDK's documented escape hatch instead of a
# guessed version string. Flagged in README as a follow-up to tighten.
COMPOSIO_SKIP_VERSION_CHECK = True

# Both no-auth toolkits — verified live, no connected account needed beyond
# the COMPOSIO_API_KEY already in .env.
TOOLKIT_SEARCH = "COMPOSIO_SEARCH"
TOOLKIT_BROWSER = "BROWSER_TOOL"

# DECISIONS.md §5 assumed a dollar-metered account with a settable $10 cap.
# Real account (confirmed by the user from their Groq dashboard, not a paid/
# metered tier): no dollar cap exists to set — this tier is free and
# rate-limited instead: 8,000 TPM, 30 requests/minute, 1,000 requests/day,
# 200,000 tokens/day. Requests/day is not binding (100 apps is ~100-140
# Groq calls). Tokens/day IS binding: a real measured call (Stripe, with
# reasoning_effort=low) ran ~3,200 tokens, and about half of every call is
# the fixed AGENT_PROMPT.md system-prompt overhead repeated per app. 100
# apps x ~3,500 tokens (measured average, with margin) ~= 350,000 tokens —
# over the 200k/day cap. cost_tracker.py persists a daily token counter
# across runs and stops before crossing MAX_DAILY_TOKENS, so a full Pass 1
# run is expected to span 2 calendar days, resumed via the same checkpoint
# mechanism already used for interrupts.
GROQ_TPM_LIMIT = 8_000
GROQ_RPM_LIMIT = 30
GROQ_REQUESTS_PER_DAY = 1_000
GROQ_TOKENS_PER_DAY = 200_000
MAX_DAILY_TOKENS = 180_000  # safety margin under the real 200k/day cap
MAX_TOTAL_LLM_CALLS = 130  # 100 apps + slack for Pass 2 re-runs on ~30

# DECISIONS.md §5 planned 5 workers for a dry run, then 10 for the full
# run. Verified live during setup that this Groq account is on the free
# on-demand tier at 8000 tokens/minute for openai/gpt-oss-120b, and a
# single extraction call already runs ~3,200-4,800 tokens — several
# workers in parallel would blow the shared per-minute budget regardless
# of per-request size (reproduced once: "Limit 8000, Requested 8179" ->
# HTTP 413). Defaulting to sequential; raise this only if the Groq account
# is on a paid tier with a higher TPM ceiling.
DRY_RUN_CONCURRENCY = 1
DRY_RUN_SIZE = 10
FULL_RUN_CONCURRENCY = 1

DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output"
PASS1_DIR = OUTPUT_DIR / "pass1"
VERIFICATION_DIR = OUTPUT_DIR / "verification"
PASS2_DIR = OUTPUT_DIR / "pass2"

APPS_FILE = DATA_DIR / "apps.json"
AGENT_PROMPT_FILE = ROOT / "AGENT_PROMPT.md"
SAMPLE_FILE = OUTPUT_DIR / "sample_20.json"
