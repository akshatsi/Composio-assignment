"""
Two schemas, deliberately separate:

- ResearchRecord: exactly the LLM output contract from AGENT_PROMPT.md /
  DECISIONS.md §1. Enum values are locked per DECISIONS.md ("Any value
  outside the allowed enum is a bug in the extraction step, not a valid
  output") — Pydantic enforces that at parse time instead of trusting the
  model to have followed the prompt.
- AppResult: pipeline provenance wrapped around a ResearchRecord (or around
  a failure) — which input app it was for, what evidence was actually
  fetched, which pass produced it, and whether extraction succeeded at all.
  This is what actually gets written to output/pass1/*.json.
"""

from __future__ import annotations

import datetime as _dt
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

Category = Literal[
    "productivity", "crm", "devtools", "communication", "data",
    "ecommerce", "finance", "hr", "ai", "other",
]
AuthMethod = Literal["oauth2", "api_key", "basic_auth", "jwt", "none", "unknown"]
SelfServe = Literal["yes", "no_gated", "freemium", "unknown"]
ApiSurfaceBreadth = Literal["narrow_<10", "medium_10-50", "broad_50+", "unknown"]
YesNoUnknown = Literal["yes", "no", "unknown"]
BuildabilityVerdict = Literal["easy", "moderate", "hard", "blocked"]
PricingModel = Literal["free", "freemium", "paid_only", "enterprise_only", "unknown"]
RateLimitTier = Literal["generous", "moderate", "strict", "unknown"]


class ResearchRecord(BaseModel):
    app_name: str
    canonical_url: str
    category: Category
    one_liner: str = Field(max_length=160)
    auth_methods: list[AuthMethod] = Field(min_length=1)
    self_serve: SelfServe
    api_surface_breadth: ApiSurfaceBreadth
    mcp_exists: YesNoUnknown
    composio_toolkit_exists: YesNoUnknown
    buildability_verdict: BuildabilityVerdict
    pricing_model: PricingModel
    rate_limit_tier: RateLimitTier
    evidence_url: str
    confidence: float = Field(ge=0.0, le=1.0)
    notes: str = ""

    @field_validator("one_liner")
    @classmethod
    def _truncate_one_liner(cls, v: str) -> str:
        v = v.strip()
        if len(v) > 120:
            return v[:117].rstrip() + "..."
        return v

    @field_validator("canonical_url", "evidence_url")
    @classmethod
    def _url_or_unknown(cls, v: str) -> str:
        v = v.strip()
        if v == "unknown" or v.startswith("http://") or v.startswith("https://"):
            return v
        raise ValueError(f"expected 'unknown' or an http(s) URL, got: {v!r}")


ResultStatus = Literal["ok", "llm_json_invalid", "fetch_failed", "error"]


class AppResult(BaseModel):
    app_id: int
    requested_app_name: str
    source_category: str
    pass_number: int
    status: ResultStatus
    record: Optional[ResearchRecord] = None
    error_message: Optional[str] = None
    search_queries_used: list[str] = Field(default_factory=list)
    urls_fetched: list[str] = Field(default_factory=list)
    llm_model: Optional[str] = None
    llm_prompt_tokens: Optional[int] = None
    llm_completion_tokens: Optional[int] = None
    llm_reasoning_tokens: Optional[int] = None
    generated_at: str = Field(
        default_factory=lambda: _dt.datetime.now(_dt.timezone.utc).isoformat()
    )
