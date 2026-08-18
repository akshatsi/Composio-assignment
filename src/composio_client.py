"""
Thin wrapper around the Composio SDK (0.19.0), scoped to exactly the calls
this pipeline needs. Every call shape here was verified live against the
real API during setup, not copied from docs — the installed SDK requires a
toolkit version for `tools.execute()` and rejects "latest" for manual
execution (ToolVersionRequiredError), and the response is a plain dict
`{"data": ..., "error": ..., "successful": bool}`, not an object with
attributes, which several doc snippets imply.

Two no-auth toolkits cover everything Pass 1 and verification need —
COMPOSIO_SEARCH and BROWSER_TOOL — so no third-party account needs to be
connected in the Composio dashboard for this pipeline to run.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from composio import Composio

from src.config import (
    COMPOSIO_API_KEY,
    COMPOSIO_SKIP_VERSION_CHECK,
    COMPOSIO_USER_ID,
)

_client = Composio(api_key=COMPOSIO_API_KEY)


class ComposioCallError(RuntimeError):
    pass


def _execute(slug: str, arguments: dict) -> dict:
    res = _client.tools.execute(
        slug=slug,
        arguments=arguments,
        user_id=COMPOSIO_USER_ID,
        dangerously_skip_version_check=COMPOSIO_SKIP_VERSION_CHECK,
    )
    if not res.get("successful", True) or res.get("error"):
        raise ComposioCallError(f"{slug} failed: {res.get('error')}")
    return res.get("data", {})


@dataclass
class Citation:
    title: str
    url: str


@dataclass
class SearchResult:
    answer: str
    citations: list[Citation] = field(default_factory=list)


def search_web(query: str) -> SearchResult:
    """COMPOSIO_SEARCH_WEB — Exa-backed search with a synthesized answer + citations."""
    data = _execute("COMPOSIO_SEARCH_WEB", {"query": query})
    citations = [
        Citation(title=c.get("title", ""), url=c.get("url", ""))
        for c in data.get("citations", [])
        if c.get("url")
    ]
    return SearchResult(answer=data.get("answer", ""), citations=citations)


def fetch_url(url: str) -> str | None:
    """COMPOSIO_SEARCH_FETCH_URL_CONTENT — markdown text of a public page.

    Returns None (not a raised error) when the fetch itself fails, since a
    dead/blocked doc URL is an expected, recordable outcome for this
    pipeline (-> status "unknown" + a note), not a pipeline bug.
    """
    data = _execute("COMPOSIO_SEARCH_FETCH_URL_CONTENT", {"url": url})
    results = data.get("results") or []
    if not results:
        return None
    return results[0].get("text")


@dataclass
class ToolkitCandidate:
    name: str
    slug: str


def search_composio_toolkits(app_name: str, limit: int = 5) -> list[ToolkitCandidate]:
    """Real search over Composio's own toolkit catalog (c.toolkits, not
    c.tools) — semantic/fuzzy, not exact-slug. Returned as *candidates* for
    the LLM to judge, because slug conventions are inconsistent enough
    (e.g. "googleads" resolves, "google_ads" does not; a plain "twilio"
    search surfaces "Segment" before anything named Twilio) that a
    hardcoded exact-match heuristic would misclassify real apps.
    """
    items = _client.toolkits.get(query={"search": app_name})
    out = []
    for item in items[:limit]:
        name = getattr(item, "name", None)
        slug = getattr(item, "slug", None)
        if name and slug:
            out.append(ToolkitCandidate(name=name, slug=slug))
    return out


def browser_task(instruction: str, timeout_s: int = 120, poll_every_s: int = 5) -> str:
    """BROWSER_TOOL — AI-driven cloud browser, for the verification pass
    (DECISIONS.md §4: "human + browser-agent checks"). Distinct from
    fetch_url(): this can navigate JS-rendered pages and follow links,
    which a plain markdown fetch cannot.

    VERIFIED LIVE (2026-08-18) that this currently 403s on this account:
    "Execution of toolkit 'BROWSER_TOOL' is temporarily disabled by the
    administrator." Composio-side, not a bug here — kept implemented since
    the tool contract is real and this may be re-enabled later, but the
    verification pipeline does not depend on it: independent re-research
    (fresh web search + fetch, different query framing) is used instead.
    """
    created = _execute("BROWSER_TOOL_CREATE_TASK", {"task": instruction})
    task_id = created.get("id") or created.get("task_id")
    if not task_id:
        raise ComposioCallError(f"BROWSER_TOOL_CREATE_TASK returned no task id: {created}")

    waited = 0
    while waited < timeout_s:
        status = _execute("BROWSER_TOOL_WATCH_TASK", {"task_id": task_id})
        state = status.get("status")
        if state in ("finished", "completed", "stopped"):
            return status.get("output") or status.get("result") or str(status)
        time.sleep(poll_every_s)
        waited += poll_every_s

    _execute("BROWSER_TOOL_STOP_TASK", {"task_id": task_id})
    raise ComposioCallError(f"browser_task timed out after {timeout_s}s: {instruction!r}")
