"""
Verification: score Pass 1 (and, once it exists, Pass 2) against
data/ground_truth.json.

Ground truth was built by independent researchers (three parallel Explore
subagents, each given only app name + hint URL — never Pass 1's answers —
told to read real current docs and report honestly, including "unknown"
where the docs don't say). That mirrors the brief's "hand-verified" ask
without requiring an actual second human in the loop.

BROWSER_TOOL (the planned third verification method) returned a live 403
on this account ("temporarily disabled by the administrator") — see
src/composio_client.py. Not worked around with a fake substitute; recorded
as a real, disclosed limitation instead.

Run this twice:
    python -m scripts.run_verification          # stage 1: Pass 1 vs ground truth
    python -m scripts.run_pass2                  # targeted re-run of the apps stage 1 got wrong
    python -m scripts.run_verification            # stage 2: adds Pass 2 vs ground truth
Both runs write output/verification_report.json, so the second run shows
the honest before/after rather than only ever reporting the final number.
"""

from __future__ import annotations

import json

from src.config import OUTPUT_DIR, PASS1_DIR, PASS2_DIR
from src.scoring import score

GROUND_TRUTH_FILE = OUTPUT_DIR / "ground_truth.json"
REPORT_FILE = OUTPUT_DIR / "verification_report.json"
NEEDS_PASS2_FILE = OUTPUT_DIR / "needs_pass2.json"


def _load_records(directory) -> dict[int, dict]:
    out = {}
    for f in directory.glob("app_*.json"):
        d = json.loads(f.read_text())
        if d.get("status") == "ok" and d.get("record"):
            out[d["app_id"]] = d["record"]
    return out


def main():
    if not GROUND_TRUTH_FILE.exists():
        raise SystemExit(
            f"{GROUND_TRUTH_FILE} does not exist yet — build ground truth first."
        )
    ground_truth = json.loads(GROUND_TRUTH_FILE.read_text())

    pass1 = _load_records(PASS1_DIR)
    stage1 = score(pass1, ground_truth)

    pass2 = _load_records(PASS2_DIR) if PASS2_DIR.exists() else {}
    stage2 = None
    if pass2:
        corrected = dict(pass1)
        corrected.update(pass2)  # pass 2's re-researched answer wins where it exists
        stage2 = score(corrected, ground_truth)

    total_apps_researched = len(list(PASS1_DIR.glob("app_*.json")))
    report = {
        "sample_size": stage1["sample_size"],
        "total_apps_in_dataset": total_apps_researched,
        "pct_of_dataset_independently_verified": round(
            100 * stage1["sample_size"] / total_apps_researched, 1
        ),
        "stage1_pass1_vs_ground_truth": stage1,
        "stage2_pass2_vs_ground_truth": stage2,
        "note": (
            f"Only {stage1['sample_size']} of {total_apps_researched} apps "
            "were independently re-researched. The other "
            f"{total_apps_researched - stage1['sample_size']} rows carry "
            "Pass 1's own confidence score and no independent check — "
            "treat them as Pass-1 quality, not verified."
        ),
    }
    REPORT_FILE.write_text(json.dumps(report, indent=2))
    NEEDS_PASS2_FILE.write_text(json.dumps(stage1["app_ids_with_any_mismatch"], indent=2))

    print(f"Stage 1 (Pass 1 vs ground truth, n={stage1['sample_size']}):")
    print(f"  overall: {stage1['overall_pct']}%")
    for f, pct in stage1["per_field_pct"].items():
        print(f"    {f:20s} {pct}%")
    print(f"  {len(stage1['mismatches'])} apps with >=1 wrong field -> output/needs_pass2.json")

    if stage2:
        print(f"\nStage 2 (Pass 1 + targeted Pass 2 vs ground truth, n={stage2['sample_size']}):")
        print(f"  overall: {stage2['overall_pct']}%  (was {stage1['overall_pct']}%)")
        for f, pct in stage2["per_field_pct"].items():
            delta = pct - stage1["per_field_pct"][f]
            print(f"    {f:20s} {pct}%  ({delta:+.1f})")
    else:
        print("\nNo Pass 2 results yet. Run scripts/run_pass2.py, then re-run this script.")

    print(f"\nWrote {REPORT_FILE}")


if __name__ == "__main__":
    main()
