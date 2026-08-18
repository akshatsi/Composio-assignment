"""
Per-app orchestration, following AGENT_PROMPT.md's RESEARCH STEPS: search,
fetch, check Composio's toolkit catalog, extract, validate. One function,
one app in, one AppResult out — the concurrency layer (scripts/run_pass1.py)
just calls this per app on a thread pool.

Failure handling is graded, not binary:
- A Composio search/fetch/toolkit call can fail individually without
  failing the app — AGENT_PROMPT.md already treats missing evidence as a
  valid "unknown" answer, so this mirrors that at the tool-call level.
- If literally nothing could be gathered, the LLM is not called at all
  (status="fetch_failed") — there's no point spending a Groq call asking
  the model to extract facts from an empty context.
- If Groq/network itself errors, status="error".
- If the model's JSON never validates (even after groq_client's one retry),
  status="llm_json_invalid" — the raw text is preserved in error_message
  for manual inspection rather than silently dropped.
"""

from __future__ import annotations

from src import composio_client as cc
from src import groq_client as gc
from src.composio_client import ComposioCallError
from src.config import GROQ_MODEL
from src.schema import AppResult

FETCH_TOP_N = 2


def research_app(
    app: dict,
    pass_number: int = 1,
    extra_instruction: str = "",
    model: str = GROQ_MODEL,
) -> AppResult:
    app_id = app["id"]
    name = app["name"]
    hint = app["hint"]
    source_category = app["source_category"]

    search_queries: list[str] = []
    search_answer = ""
    citations: list[tuple[str, str]] = []
    fetched: list[tuple[str, str]] = []

    query = f"{name} API documentation developer docs"
    search_queries.append(query)
    try:
        sr = cc.search_web(query)
        search_answer = sr.answer
        citations = [(c.title, c.url) for c in sr.citations]
    except ComposioCallError:
        pass  # missing search evidence is a valid, recordable "unknown" — not a pipeline failure

    for _, url in citations[:FETCH_TOP_N]:
        try:
            text = cc.fetch_url(url)
        except ComposioCallError:
            text = None
        if text:
            fetched.append((url, text))

    toolkit_candidates: list[tuple[str, str]] = []
    try:
        toolkit_candidates = [(c.name, c.slug) for c in cc.search_composio_toolkits(name)]
    except ComposioCallError:
        pass

    if not search_answer and not fetched and not toolkit_candidates:
        return AppResult(
            app_id=app_id,
            requested_app_name=name,
            source_category=source_category,
            pass_number=pass_number,
            status="fetch_failed",
            error_message="No search answer, fetched pages, or toolkit candidates — Composio calls likely failed.",
            search_queries_used=search_queries,
        )

    try:
        outcome = gc.extract(
            app_name=name,
            hint=hint + (f"\n\n{extra_instruction}" if extra_instruction else ""),
            search_answer=search_answer,
            citations=citations,
            fetched_pages=fetched,
            toolkit_candidates=toolkit_candidates,
            model=model,
        )
    except Exception as e:  # Groq/network failure — distinct from a bad-JSON response
        return AppResult(
            app_id=app_id,
            requested_app_name=name,
            source_category=source_category,
            pass_number=pass_number,
            status="error",
            error_message=f"{type(e).__name__}: {e}",
            search_queries_used=search_queries,
            urls_fetched=[u for u, _ in fetched],
            llm_model=model,
        )

    status = "ok" if outcome.record else "llm_json_invalid"
    return AppResult(
        app_id=app_id,
        requested_app_name=name,
        source_category=source_category,
        pass_number=pass_number,
        status=status,
        record=outcome.record,
        error_message=outcome.error or (None if outcome.record else outcome.raw_text[:2000]),
        search_queries_used=search_queries,
        urls_fetched=[u for u, _ in fetched],
        llm_model=outcome.model,
        llm_prompt_tokens=outcome.prompt_tokens,
        llm_completion_tokens=outcome.completion_tokens,
        llm_reasoning_tokens=outcome.reasoning_tokens,
    )
