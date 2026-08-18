"""
Resumability + a real, verified daily-token safety net — now per model.

The account has no dollar cap (confirmed on the real Groq dashboard) —
it's free-tier, rate-limited instead: 8,000 TPM, 30 req/min, 1,000 req/day,
200,000 tokens/day (src/config.py). A single model's daily budget can't fit
all 100 apps (~350k tokens needed vs 200k/day). The Groq 413 error text
scoped the limit "for model openai/gpt-oss-120b", which reads as per-model
rather than account-wide, so this tracker keeps a separate daily counter
per model (GROQ_MODEL_FALLBACKS) and picks the next available one instead
of stopping when the primary model's budget is used up — this is also how
the per-model-vs-shared question gets settled empirically: if a fallback
model's calls keep succeeding after the primary is exhausted, budgets are
confirmed per-model.
"""

from __future__ import annotations

import json
import threading
from datetime import date

from src.config import (
    GROQ_MODEL_FALLBACKS,
    MAX_DAILY_TOKENS,
    MAX_TOTAL_LLM_CALLS,
    OUTPUT_DIR,
    PASS1_DIR,
)
from src.schema import AppResult

DAILY_USAGE_FILE = OUTPUT_DIR / "daily_usage.json"


class CostCapExceeded(RuntimeError):
    pass


class CostTracker:
    def __init__(self, output_dir=PASS1_DIR):
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._llm_calls = 0
        self._daily = self._load_daily_usage()

    def _load_daily_usage(self) -> dict:
        today = date.today().isoformat()
        if DAILY_USAGE_FILE.exists():
            try:
                data = json.loads(DAILY_USAGE_FILE.read_text())
                if data.get("date") == today:
                    data.setdefault("models", {})
                    return data
            except json.JSONDecodeError:
                pass
        return {"date": today, "models": {}}

    def _save_daily_usage(self) -> None:
        DAILY_USAGE_FILE.write_text(json.dumps(self._daily, indent=2))

    def _model_usage(self, model: str) -> dict:
        return self._daily["models"].setdefault(model, {"tokens_used": 0, "requests_used": 0})

    def completed_app_ids(self) -> set[int]:
        done = set()
        for f in self.output_dir.glob("app_*.json"):
            try:
                data = json.loads(f.read_text())
                if data.get("status") == "ok":
                    done.add(data["app_id"])
            except (json.JSONDecodeError, KeyError):
                continue
        return done

    def check_budget(self):
        with self._lock:
            if self._llm_calls >= MAX_TOTAL_LLM_CALLS:
                raise CostCapExceeded(
                    f"Hit MAX_TOTAL_LLM_CALLS={MAX_TOTAL_LLM_CALLS}. "
                    "Raise the cap in src/config.py if this was expected."
                )

    def pick_model(self) -> str:
        """First model in GROQ_MODEL_FALLBACKS still under today's safety
        cap. Raises CostCapExceeded only when every fallback is exhausted.
        """
        with self._lock:
            for model in GROQ_MODEL_FALLBACKS:
                if self._model_usage(model)["tokens_used"] < MAX_DAILY_TOKENS:
                    return model
            raise CostCapExceeded(
                f"All models in GROQ_MODEL_FALLBACKS have hit today's "
                f"{MAX_DAILY_TOKENS}-token safety cap: "
                f"{ {m: self._model_usage(m)['tokens_used'] for m in GROQ_MODEL_FALLBACKS} }. "
                "Re-run tomorrow — completed apps are skipped automatically."
            )

    def record(self, result: AppResult) -> None:
        with self._lock:
            self._llm_calls += 1
            if result.llm_model:
                usage = self._model_usage(result.llm_model)
                usage["tokens_used"] += (result.llm_prompt_tokens or 0) + (
                    result.llm_completion_tokens or 0
                )
                usage["requests_used"] += 1
                self._save_daily_usage()

            path = self.output_dir / f"app_{result.app_id:03d}.json"
            path.write_text(result.model_dump_json(indent=2))

    def summary(self) -> dict:
        with self._lock:
            return {
                "llm_calls_this_run": self._llm_calls,
                "daily_cap_per_model": MAX_DAILY_TOKENS,
                "usage_today_by_model": dict(self._daily["models"]),
            }
