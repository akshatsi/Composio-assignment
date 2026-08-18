"""
Commits the category-baseline half of the verification sample (DECISIONS.md
§3) before Pass 1 runs. Run once, before scripts/run_pass1.py:

    python -m scripts.run_sampling

The override strata (lowest-confidence, blocked-verdict) are added later by
src.sampling.finalize_sample() once Pass 1 output exists — that part isn't
scriptable yet since it needs Pass 1 results as input (see src/sampling.py
docstring).
"""

from src.sampling import write_baseline_sample

if __name__ == "__main__":
    baseline = write_baseline_sample()
    print(f"Committed {len(baseline)} baseline app_ids (seed=42) -> output/sample_20.json")
    print(baseline)
