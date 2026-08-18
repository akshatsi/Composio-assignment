"""
Pass 2: targeted re-research of only the apps scripts/run_verification.py
flagged as wrong against ground truth (output/needs_pass2.json) — not a
blind full re-run. Uses research_agent.research_app()'s `extra_instruction`
hook to push back on the specific failure modes Pass 1 showed: treating
marketing "get started free" copy as self-serve, and guessing MCP
existence without a real citation.

    python -m scripts.run_pass2

Run scripts/run_verification.py before (to produce needs_pass2.json) and
after (to see the accuracy delta).
"""

from __future__ import annotations

import json

from src.config import APPS_FILE, OUTPUT_DIR
from src.cost_tracker import CostTracker
from src.research_agent import research_app

NEEDS_PASS2_FILE = OUTPUT_DIR / "needs_pass2.json"

EXTRA_INSTRUCTION = """SECOND-PASS RE-CHECK: an earlier pass on this app was flagged as possibly wrong
against hand-verified ground truth. Re-research it with more skepticism:
- "self_serve" = yes ONLY if a developer can get real, working API credentials themselves,
  free or on a trial, with NO human approval, sales contact, partner application, or business
  verification step. A page that says "get started free" for the PRODUCT is not evidence the
  API is self-serve -- find the actual API-key/developer-credential signup flow. If you cannot
  find that specific flow, prefer "unknown" or "no_gated" over "yes".
- "mcp_exists" = "yes" ONLY if you can cite a specific URL for an official or well-known
  community MCP server. Do not infer "yes" from the app being popular or from general MCP
  ecosystem trends -- if you searched and found nothing concrete, say "no" or "unknown", not "yes".
- Re-derive "buildability_verdict" from what you actually found this pass, don't anchor on what
  a prior pass might have said."""


def main():
    if not NEEDS_PASS2_FILE.exists():
        raise SystemExit(f"{NEEDS_PASS2_FILE} missing — run scripts/run_verification.py first.")
    needs = json.loads(NEEDS_PASS2_FILE.read_text())
    if not needs:
        print("Nothing flagged for re-research. Nothing to do.")
        return

    apps_by_id = {a["id"]: a for a in json.loads(APPS_FILE.read_text())}
    tracker = CostTracker(output_dir=OUTPUT_DIR / "pass2")

    print(f"Re-researching {len(needs)} flagged apps: {needs}")
    for app_id in needs:
        app = apps_by_id[app_id]
        tracker.check_budget()
        model = tracker.pick_model()
        result = research_app(app, pass_number=2, extra_instruction=EXTRA_INSTRUCTION, model=model)
        tracker.record(result)
        print(f"[{app_id:3d}] {app['name']:30s} -> {result.status:16s} ({model})")

    print(f"\nDone. {tracker.summary()}")


if __name__ == "__main__":
    main()
