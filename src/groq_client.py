"""
Extraction call: AGENT_PROMPT.md loaded verbatim as the system prompt (the
prompt file is the single source of truth for the contract — this module
does not restate or paraphrase it, so editing AGENT_PROMPT.md is enough to
change agent behavior). User content is the evidence gathered for one app:
search answer + citations, fetched doc text, and Composio toolkit search
candidates.

openai/gpt-oss-120b is a reasoning model — verified live to consume ~60+
reasoning tokens before its visible JSON answer, so GROQ_MAX_TOKENS is
generous (src/config.py) and this module retries once with the validation
error fed back to the model if the first reply doesn't parse against
ResearchRecord, rather than discarding the whole app on one bad response.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass

import groq
from groq import Groq
from pydantic import ValidationError

from src.config import (
    AGENT_PROMPT_FILE,
    GROQ_API_KEY,
    GROQ_MAX_TOKENS,
    GROQ_MODEL,
    GROQ_MODEL_REASONING_EFFORT,
)
from src.schema import ResearchRecord

_client = Groq(api_key=GROQ_API_KEY)
_SYSTEM_PROMPT = AGENT_PROMPT_FILE.read_text()

# Verified live: this Groq account is on the free on-demand tier, capped at
# 8000 tokens/minute for openai/gpt-oss-120b — a single request near that
# size (system prompt + 2 fetched pages) can trip it on its own (seen live:
# "Limit 8000, Requested 8179" -> HTTP 413). That makes DECISIONS.md §5's
# planned 5->10 parallel workers unsafe on this tier: several concurrent
# calls blow the per-minute budget regardless of individual request size.
# This backoff is the mitigation; scripts/run_pass1.py additionally caps
# default concurrency well below what DECISIONS.md assumed. See README.
_RATE_LIMIT_MAX_RETRIES = 4
_RATE_LIMIT_FALLBACK_WAIT_S = 65  # the limit window is 60s; pad it


# Verified live separately: Groq's own server-side JSON-mode validator can
# reject a generation as json_validate_failed (HTTP 400) even when the
# model's `failed_generation` text is well-formed JSON matching the schema
# — reproduced once on Stripe, then succeeded immediately on an identical
# retry with no prompt change. Treated as transient, not a signal to change
# the prompt: short retry, no long backoff (it isn't a rate limit).
_JSON_VALIDATE_MAX_RETRIES = 2


def _call_with_backoff(messages: list[dict], model: str):
    kwargs = dict(
        model=model,
        messages=messages,
        response_format={"type": "json_object"},
        max_tokens=GROQ_MAX_TOKENS,
    )
    effort = GROQ_MODEL_REASONING_EFFORT.get(model)
    if effort is not None:
        kwargs["reasoning_effort"] = effort

    for attempt in range(_RATE_LIMIT_MAX_RETRIES):
        try:
            for json_attempt in range(_JSON_VALIDATE_MAX_RETRIES):
                try:
                    return _client.chat.completions.create(**kwargs)
                except groq.BadRequestError as e:
                    code = (e.body or {}).get("error", {}).get("code") if e.body else None
                    if code != "json_validate_failed" or json_attempt == _JSON_VALIDATE_MAX_RETRIES - 1:
                        raise
        except (groq.RateLimitError, groq.APIStatusError) as e:
            is_rate_limit = isinstance(e, groq.RateLimitError) or getattr(
                e, "status_code", None
            ) in (413, 429)
            if not is_rate_limit or attempt == _RATE_LIMIT_MAX_RETRIES - 1:
                raise
            wait_s = _RATE_LIMIT_FALLBACK_WAIT_S
            retry_after = getattr(getattr(e, "response", None), "headers", {}).get(
                "retry-after"
            )
            if retry_after:
                try:
                    wait_s = float(retry_after)
                except ValueError:
                    pass
            time.sleep(wait_s)
    raise AssertionError("unreachable")


@dataclass
class ExtractionOutcome:
    record: ResearchRecord | None
    raw_text: str
    prompt_tokens: int
    completion_tokens: int
    reasoning_tokens: int
    model: str
    error: str | None = None


def _build_user_message(
    app_name: str,
    hint: str,
    search_answer: str,
    citations: list[tuple[str, str]],
    fetched_pages: list[tuple[str, str]],
    toolkit_candidates: list[tuple[str, str]],
) -> str:
    citation_lines = "\n".join(f"- {t}: {u}" for t, u in citations) or "(none)"
    toolkit_lines = (
        "\n".join(f"- {name} (slug: {slug})" for name, slug in toolkit_candidates)
        or "(no matching Composio toolkit found in search)"
    )
    pages = "\n\n".join(
        f"### Fetched page: {u}\n{text[:2500]}" for u, text in fetched_pages if text
    ) or "(no page content could be fetched)"

    return f"""Research this app: {app_name}
Hint / homepage: {hint}

## Web search summary
{search_answer or "(no answer returned)"}

## Search citations
{citation_lines}

## Composio toolkit catalog search (candidates only — confirm relevance before setting composio_toolkit_exists)
{toolkit_lines}

## Fetched documentation content
{pages}

Emit the JSON object now, per the schema and rules in the system prompt."""


def extract(
    app_name: str,
    hint: str,
    search_answer: str,
    citations: list[tuple[str, str]],
    fetched_pages: list[tuple[str, str]],
    toolkit_candidates: list[tuple[str, str]],
    model: str = GROQ_MODEL,
) -> ExtractionOutcome:
    user_msg = _build_user_message(
        app_name, hint, search_answer, citations, fetched_pages, toolkit_candidates
    )
    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]

    prompt_tok = completion_tok = reasoning_tok = 0
    raw_text = ""

    for attempt in range(2):  # one retry with the validation error fed back
        resp = _call_with_backoff(messages, model)
        choice = resp.choices[0].message.content or ""
        raw_text = choice
        usage = resp.usage
        prompt_tok += usage.prompt_tokens or 0
        completion_tok += usage.completion_tokens or 0
        reasoning_tok += (
            getattr(usage.completion_tokens_details, "reasoning_tokens", 0) or 0
            if usage.completion_tokens_details
            else 0
        )

        try:
            parsed = json.loads(choice)
            record = ResearchRecord.model_validate(parsed)
            return ExtractionOutcome(
                record=record,
                raw_text=raw_text,
                prompt_tokens=prompt_tok,
                completion_tokens=completion_tok,
                reasoning_tokens=reasoning_tok,
                model=model,
            )
        except (json.JSONDecodeError, ValidationError) as e:
            if attempt == 0:
                messages.append({"role": "assistant", "content": choice})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "That response did not validate against the schema. "
                            f"Error: {e}\n\nRe-emit a corrected JSON object only."
                        ),
                    }
                )
                continue
            return ExtractionOutcome(
                record=None,
                raw_text=raw_text,
                prompt_tokens=prompt_tok,
                completion_tokens=completion_tok,
                reasoning_tokens=reasoning_tok,
                model=model,
                error=str(e),
            )

    raise AssertionError("unreachable")
