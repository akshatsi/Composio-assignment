"""
Pass 1: fast, wide coverage over all 100 apps (DECISIONS.md §4 — "goal is
coverage, not perfection"). Checkpointed via src.cost_tracker: safe to
Ctrl-C and re-run, already-completed apps (output/pass1/app_NNN.json with
status "ok") are skipped.

    python -m scripts.run_pass1 --dry-run   # first 10 apps only
    python -m scripts.run_pass1             # all 100 (minus whatever's done)
    python -m scripts.run_pass1 --concurrency 2   # override the default

Concurrency defaults to 1 (src/config.py) because this Groq account is
verified live to be on the free 8000-tokens/minute tier for
openai/gpt-oss-120b, and a single extraction call already uses roughly half
that budget — see src/config.py and src/groq_client.py for the reproduced
error and the reasoning. Only raise --concurrency if the account is on a
higher-TPM tier.

To finish all 100 apps in one day despite the 200k-tokens/day-per-model
cap, each call asks CostTracker.pick_model() for the first model in
GROQ_MODEL_FALLBACKS still under today's budget — once the primary model
(openai/gpt-oss-120b) is exhausted, later apps automatically fall through
to qwen/qwen3.6-27b, then openai/gpt-oss-20b. Which model actually produced
each record is stored in AppResult.llm_model, so quality can be checked
per model during verification rather than assumed uniform.
"""

from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from src.config import APPS_FILE, DRY_RUN_CONCURRENCY, DRY_RUN_SIZE, FULL_RUN_CONCURRENCY
from src.cost_tracker import CostCapExceeded, CostTracker
from src.research_agent import research_app


def run_one(app: dict, tracker: CostTracker, pace_s: float) -> tuple[int, str, str | None]:
    tracker.check_budget()
    model = tracker.pick_model()
    result = research_app(app, model=model)
    tracker.record(result)
    if pace_s:
        time.sleep(pace_s)
    return app["id"], result.status, result.llm_model


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dry-run", action="store_true", help=f"only process the first {DRY_RUN_SIZE} apps"
    )
    parser.add_argument("--concurrency", type=int, default=None)
    args = parser.parse_args()

    apps = json.loads(APPS_FILE.read_text())
    if args.dry_run:
        apps = apps[:DRY_RUN_SIZE]

    concurrency = args.concurrency or (
        DRY_RUN_CONCURRENCY if args.dry_run else FULL_RUN_CONCURRENCY
    )
    pace_s = 2.0 if concurrency == 1 else 0.0

    tracker = CostTracker()
    done = tracker.completed_app_ids()
    todo = [a for a in apps if a["id"] not in done]
    print(f"{len(done)} already done, {len(todo)} remaining (concurrency={concurrency})")

    if not todo:
        print("Nothing to do.")
        return

    stopped = False
    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        futures = {ex.submit(run_one, app, tracker, pace_s): app for app in todo}
        for fut in as_completed(futures):
            app = futures[fut]
            if stopped:
                continue
            try:
                app_id, status, model = fut.result()
                print(f"[{app_id:3d}] {app['name']:30s} -> {status:16s} ({model})")
            except CostCapExceeded as e:
                print(f"STOPPED: {e}")
                stopped = True
            except Exception as e:  # noqa: BLE001 — keep the batch alive on a single-app failure
                print(f"[{app['id']:3d}] {app['name']:30s} -> unhandled error: {e}")

    print(f"\nDone. {tracker.summary()}")


if __name__ == "__main__":
    main()
