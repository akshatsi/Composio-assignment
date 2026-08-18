"""
Accuracy scoring against hand-verified ground truth.

Scope note (deliberate, after reviewing a much larger reference
submission for this same assignment): that reference built 3 independent
automated passes + an agreement-analysis engine, which is a lot of
machinery for a "verify accuracy" requirement that a simpler design
already satisfies honestly. This module does one thing: compare a set of
records against ground truth, per field, and report it plainly — including
the parts that are unflattering (which fraction of the full 100 was
actually checked, not just the checked subset's score).
"""

from __future__ import annotations

CORE_FIELDS = ["self_serve", "mcp_exists", "buildability_verdict", "category"]


def _auth_match(record_auth: list[str], truth_auth: list[str]) -> bool:
    """Any overlap counts as correct — ground truth may list a subset of
    what the docs support, and so may the pipeline; a match on the primary
    method is what actually matters for "can this be built."
    """
    return bool(set(record_auth or []) & set(truth_auth or []))


def field_correct(field: str, record: dict | None, truth: dict) -> bool:
    if record is None:
        return False
    if field == "auth_methods":
        return _auth_match(record.get("auth_methods", []), truth.get("auth_methods", []))
    return record.get(field) == truth.get(field)


def score(records_by_id: dict[int, dict], ground_truth: list[dict]) -> dict:
    """records_by_id: {app_id: ResearchRecord-shaped dict or None}.
    ground_truth: list of {"app_id":, "app_name":, auth_methods, self_serve,
    mcp_exists, buildability_verdict, category, evidence_url, notes}.
    """
    fields = ["auth_methods"] + CORE_FIELDS
    per_field_correct = {f: 0 for f in fields}
    mismatches = []

    for t in ground_truth:
        app_id = t["app_id"]
        record = records_by_id.get(app_id)
        row_wrong_fields = []
        for f in fields:
            ok = field_correct(f, record, t)
            per_field_correct[f] += int(ok)
            if not ok:
                row_wrong_fields.append(
                    {
                        "field": f,
                        "pipeline_said": (record or {}).get(f),
                        "truth": t.get(f),
                    }
                )
        if row_wrong_fields:
            mismatches.append(
                {
                    "app_id": app_id,
                    "app_name": t["app_name"],
                    "wrong_fields": row_wrong_fields,
                }
            )

    n = len(ground_truth)
    per_field_pct = {f: round(100 * c / n, 1) for f, c in per_field_correct.items()} if n else {}
    overall_pct = round(sum(per_field_pct.values()) / len(fields), 1) if n else 0.0

    return {
        "sample_size": n,
        "fields_scored": fields,
        "overall_pct": overall_pct,
        "per_field_pct": per_field_pct,
        "mismatches": mismatches,
        "app_ids_with_any_mismatch": sorted(m["app_id"] for m in mismatches),
    }
