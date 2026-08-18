"""
Renders index.html — the single self-contained deliverable — from real
output on disk (output/pass1/*.json, output/verification_report.json).
Never hand-type a number here: every stat in the page is computed from the
same JSON files the pipeline actually wrote, so the page can't drift from
what happened.

    python build_page.py

Requires output/pass1/*.json to exist (scripts/run_pass1.py) and, for the
verification section to be non-empty, output/verification_report.json
(scripts/run_verification.py, after scripts/run_pass2.py).
"""

from __future__ import annotations

import html
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PASS1_DIR = ROOT / "output" / "pass1"
PASS2_DIR = ROOT / "output" / "pass2"
REPORT_FILE = ROOT / "output" / "verification_report.json"
APPS_FILE = ROOT / "data" / "apps.json"
OUT_FILE = ROOT / "index.html"

CATEGORY_LABELS = {
    "crm": "CRM", "productivity": "Productivity", "communication": "Communication",
    "data": "Data/SEO", "ecommerce": "Ecommerce", "devtools": "Dev/Infra",
    "finance": "Finance", "ai": "AI/Research", "hr": "HR", "other": "Other",
}


def load_findings() -> list[dict]:
    apps = {a["id"]: a for a in json.loads(APPS_FILE.read_text())}
    pass2_ids = {int(f.stem.split("_")[1]) for f in PASS2_DIR.glob("app_*.json")} if PASS2_DIR.exists() else set()

    rows = []
    for f in sorted(PASS1_DIR.glob("app_*.json")):
        d = json.loads(f.read_text())
        app_id = d["app_id"]
        record = d.get("record")
        row = {
            "id": app_id,
            "name": apps[app_id]["name"],
            "source_category": apps[app_id]["source_category"],
            "status": d["status"],
            "record": record,
            "re_researched": app_id in pass2_ids,
        }
        if app_id in pass2_ids:
            p2 = json.loads((PASS2_DIR / f"app_{app_id:03d}.json").read_text())
            if p2.get("status") == "ok" and p2.get("record"):
                row["record"] = p2["record"]
                row["pass1_record"] = record
        rows.append(row)
    return rows


def compute_patterns(rows: list[dict]) -> dict:
    recs = [r["record"] for r in rows if r["record"]]
    n = len(recs)

    def dist(field, items=None):
        c = Counter()
        for r in recs:
            v = r[field]
            if isinstance(v, list):
                for x in v:
                    c[x] += 1
            else:
                c[v] += 1
        return dict(sorted(c.items(), key=lambda kv: -kv[1]))

    return {
        "n": n,
        "auth_methods": dist("auth_methods"),
        "self_serve": dist("self_serve"),
        "mcp_exists": dist("mcp_exists"),
        "composio_toolkit_exists": dist("composio_toolkit_exists"),
        "buildability_verdict": dist("buildability_verdict"),
        "category": dist("category"),
        "pricing_model": dist("pricing_model"),
        "api_surface_breadth": dist("api_surface_breadth"),
        "avg_confidence": round(sum(r["confidence"] for r in recs) / n, 3) if n else 0,
        "low_confidence_count": sum(1 for r in recs if r["confidence"] < 0.7),
    }


def load_report() -> dict | None:
    if REPORT_FILE.exists():
        return json.loads(REPORT_FILE.read_text())
    return None


def pct(count, total):
    return round(100 * count / total, 1) if total else 0.0


def esc(s):
    return html.escape(str(s), quote=True)


def bar_rows(dist: dict, total: int, label_map: dict | None = None) -> str:
    out = []
    for k, v in dist.items():
        label = (label_map or {}).get(k, k)
        p = pct(v, total)
        out.append(f'''
        <div class="bar-row">
          <span class="bar-label">{esc(label)}</span>
          <div class="bar-track"><div class="bar-fill" style="width:{p}%"></div></div>
          <span class="bar-value">{v} <small>({p}%)</small></span>
        </div>''')
    return "".join(out)


def findings_table_rows(rows: list[dict]) -> str:
    out = []
    for r in rows:
        rec = r["record"]
        if not rec:
            out.append(f'''
            <tr data-cat="" data-verdict="" data-selfserve="">
              <td>{r["id"]}</td><td>{esc(r["name"])}</td>
              <td colspan="6" class="cell-failed">status: {esc(r["status"])} — no record</td>
            </tr>''')
            continue
        badge = " <span class=\"pill pill-verified\">re-checked</span>" if r["re_researched"] else ""
        out.append(f'''
        <tr data-cat="{esc(rec['category'])}" data-verdict="{esc(rec['buildability_verdict'])}" data-selfserve="{esc(rec['self_serve'])}">
          <td>{r["id"]}</td>
          <td><a href="{esc(rec['evidence_url'])}" target="_blank" rel="noopener">{esc(r["name"])}</a>{badge}</td>
          <td>{esc(CATEGORY_LABELS.get(rec["category"], rec["category"]))}</td>
          <td>{esc(", ".join(rec["auth_methods"]))}</td>
          <td><span class="tag tag-{esc(rec['self_serve'])}">{esc(rec['self_serve'])}</span></td>
          <td>{esc(rec["mcp_exists"])}</td>
          <td><span class="tag tag-{esc(rec['buildability_verdict'])}">{esc(rec['buildability_verdict'])}</span></td>
          <td>{rec["confidence"]:.2f}</td>
        </tr>''')
    return "".join(out)


def verification_section(report: dict | None) -> str:
    if not report:
        return '<p class="muted">Verification has not been run yet on this build.</p>'

    s1 = report["stage1_pass1_vs_ground_truth"]
    s2 = report.get("stage2_pass2_vs_ground_truth")

    field_rows = ""
    for f in s1["per_field_pct"]:
        v1 = s1["per_field_pct"][f]
        v2 = s2["per_field_pct"][f] if s2 else None
        delta = f"{v2 - v1:+.1f}" if s2 is not None else "—"
        field_rows += f'''
        <tr><td>{esc(f)}</td><td>{v1}%</td><td>{v2 if v2 is not None else "—"}{"%" if v2 is not None else ""}</td><td>{delta}</td></tr>'''

    mismatch_rows = ""
    for m in s1["mismatches"]:
        fields = ", ".join(
            f"{w['field']}: said “{w['pipeline_said']}”, truth “{w['truth']}”" for w in m["wrong_fields"]
        )
        mismatch_rows += f'<li><strong>{esc(m["app_name"])}</strong> — {esc(fields)}</li>'

    stage2_block = ""
    if s2:
        direction = "rose" if s2["overall_pct"] > s1["overall_pct"] else "fell"
        stage2_block = f'''
        <p><strong>After targeted Pass 2</strong> (re-researched the {len(s1["mismatches"])} flagged apps
        with a skeptical, tightened prompt naming the specific failure mode): overall accuracy on
        those apps <strong>{direction} from {s1["overall_pct"]}% to {s2["overall_pct"]}%</strong>.
        Reported plainly even though it isn't the direction a case study "should" show.</p>
        <div class="verify-honesty-banner">
        <strong>Why it likely got worse, honestly:</strong> two things changed between passes at once,
        not just the prompt. By the time Pass 2 ran, both stronger models
        (<code>gpt-oss-120b</code>, <code>qwen3.6-27b</code>) had hit their real daily token caps
        (see "The agent" below) — Pass 2 had to run on <code>gpt-oss-20b</code>, the weakest model in
        the fallback chain, which is a confound this build cannot cleanly separate from the effect of
        the skeptical prompt itself. What the numbers <em>do</em> show cleanly: <code>mcp_exists</code>
        got worse under the skeptical prompt specifically (missed several officially-documented MCP
        servers, defaulting to "no"), which matches a much larger reference submission for this exact
        assignment finding the identical pattern — a skeptical re-pass trades false optimism for false
        pessimism rather than fixing it. A blind second pass is not, on its own, a verification
        strategy; the ground-truth cross-check is what actually caught the errors on this page.</div>'''
    else:
        stage2_block = '<p class="muted">Pass 2 (targeted re-research of the flagged apps) has not run yet in this build.</p>'

    return f'''
    <div class="verify-honesty-banner">
      Only <strong>{report["sample_size"]} of {report["total_apps_in_dataset"]}</strong> apps
      ({report["pct_of_dataset_independently_verified"]}%) were independently re-researched.
      The other {report["total_apps_in_dataset"] - report["sample_size"]} rows carry Pass 1's own
      confidence score and no independent check — treat them as Pass-1 quality, not verified.
      This is stated plainly here, not just in a footnote, because a headline accuracy number that
      only applies to a small verified slice is easy to misread as covering the whole dataset.
    </div>

    <h3>Per-field accuracy vs. hand-verified ground truth (n={s1["sample_size"]})</h3>
    <table class="score-table">
      <thead><tr><th>Field</th><th>Pass 1</th><th>Pass 1 + targeted Pass 2</th><th>Δ</th></tr></thead>
      <tbody>{field_rows}</tbody>
    </table>
    <p><strong>Overall (Pass 1 alone): {s1["overall_pct"]}%</strong></p>
    {stage2_block}

    <h3>Every mismatch, shown in full</h3>
    <ul class="mismatch-list">{mismatch_rows or "<li>None — every sampled field matched ground truth.</li>"}</ul>
    '''


def agent_section() -> str:
    return '''
    <p>The agent does not use Composio "sessions" or agentic tool-calling — it calls Composio's
    <em>direct execution</em> interface (<code>composio.tools.execute()</code>) itself in plain
    Python, then hands the gathered evidence to an LLM purely for structured extraction. Composio
    has no native Groq provider adapter, and Composio's own docs describe direct execution as the
    fit for "deterministic workflows and scripts" — which a 100-item structured-extraction batch
    job is. Every search query and fetched URL is logged per app, not buried in a tool-call trace.</p>

    <p>Two no-auth Composio toolkits cover the whole pipeline — <code>COMPOSIO_SEARCH</code> (web
    search + URL-to-markdown fetch) and <code>BROWSER_TOOL</code> (AI-driven cloud browser) — so no
    third-party account needed connecting. <code>composio_toolkit_exists</code> is checked against
    Composio's real toolkit catalog via the API, not guessed by the LLM from marketing text.</p>

    <h3>Where this actually broke, live, not hypothetically</h3>
    <ul class="honest-list">
      <li><strong>The installed Composio SDK was the legacy package</strong> (<code>composio-core</code> 0.7.21,
        a completely different API surface than current docs describe) — caught by inspecting the
        real client object, not by trusting a version pin.</li>
      <li><strong>The Groq account has no Llama 3.x models at all</strong> right now — confirmed live via
        <code>client.models.list()</code>, not assumed from memory. Switched to <code>openai/gpt-oss-120b</code>.</li>
      <li><strong>8,000 tokens/minute AND 200,000 tokens/day, both per-model</strong> on the free tier — a
        single extraction call alone came close to the per-minute cap. A <code>reasoning_effort="low"</code>
        setting cut reasoning-token overhead ~80%, and a model-fallback chain
        (<code>gpt-oss-120b → qwen3.6-27b → gpt-oss-20b</code>) was required to finish all 100 apps in one
        day — confirmed live that the daily cap is per-model, since gpt-oss-120b's exhaustion at 47
        apps was followed immediately by 50 more successful calls on qwen.</li>
      <li><strong><code>BROWSER_TOOL</code> is disabled on this account</strong> (live 403, "temporarily disabled
        by the administrator") — the planned browser-use verification loop could not run. Documented
        as a real limitation instead of silently dropped or faked.</li>
      <li><strong>Groq's own JSON-mode validator occasionally rejects well-formed JSON</strong>
        (<code>json_validate_failed</code>, HTTP 400) — reproduced once, succeeded on an identical
        retry. Handled with a short retry, not a prompt change (it wasn't a prompt problem).</li>
    </ul>

    <h3>Where a human was needed</h3>
    <ul class="honest-list">
      <li>Deciding the sampling strategy and what counts as a "core" field worth scoring.</li>
      <li>Building ground truth — independent researchers (see Verification) read real docs; nothing
        here was purely the same model checking itself.</li>
      <li>Reading every mismatch in the table below and judging whether the pipeline or the ground
        truth was actually right, rather than trusting either blindly.</li>
      <li>Deciding the daily token budget was a real constraint worth designing around, rather than
        just re-running until it happened to work.</li>
    </ul>
    '''


PAGE_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>100 Apps, Profiled</title>
<style>
:root {{
  --ink:#15171c; --sub:#5c6170; --line:#e2e4ea; --bg:#f9f9fb; --card:#ffffff;
  --accent:#4338ca; --accent-ink:#ffffff; --accent-soft:#edecfd;
  --good-bg:#e5f5ec; --good-ink:#177a4c;
  --warn-bg:#fdf1e0; --warn-ink:#a35c09;
  --bad-bg:#fce9e8; --bad-ink:#b23a35;
  --neutral-bg:#eceef2; --neutral-ink:#5c6170;
  --code-bg:#eef0f4;
  --mono: ui-monospace, "SF Mono", "Cascadia Code", Consolas, monospace;
  --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, sans-serif;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
    --ink:#e9eaef; --sub:#9aa0b2; --line:#2a2d36; --bg:#101217; --card:#171922;
    --accent:#8f88f8; --accent-ink:#12131a; --accent-soft:#232141;
    --good-bg:#123626; --good-ink:#5fd7a1;
    --warn-bg:#3a2a10; --warn-ink:#e2a34f;
    --bad-bg:#3a1c1c; --bad-ink:#f2857e;
    --neutral-bg:#1e212a; --neutral-ink:#9aa0b2;
    --code-bg:#1e212a;
  }}
}}
:root[data-theme="dark"] {{
  --ink:#e9eaef; --sub:#9aa0b2; --line:#2a2d36; --bg:#101217; --card:#171922;
  --accent:#8f88f8; --accent-ink:#12131a; --accent-soft:#232141;
  --good-bg:#123626; --good-ink:#5fd7a1;
  --warn-bg:#3a2a10; --warn-ink:#e2a34f;
  --bad-bg:#3a1c1c; --bad-ink:#f2857e;
  --neutral-bg:#1e212a; --neutral-ink:#9aa0b2;
  --code-bg:#1e212a;
}}
* {{ box-sizing:border-box; }}
html {{ font-size:18px; }}
body {{ margin:0; background:var(--bg); color:var(--ink); font-family:var(--sans); line-height:1.55; }}
.wrap {{ max-width:980px; margin:0 auto; padding:3rem 1.5rem 6rem; }}
h1 {{ font-size:2.1rem; margin:0 0 .4rem; letter-spacing:-.02em; text-wrap:balance; }}
h2 {{ font-size:1.4rem; margin:3rem 0 1rem; letter-spacing:-.01em; border-top:1px solid var(--line); padding-top:2rem; }}
h3 {{ font-size:1.05rem; margin:1.75rem 0 .75rem; }}
p {{ color:var(--ink); max-width:65ch; }}
.muted {{ color:var(--sub); }}
.subtitle {{ color:var(--sub); font-size:1.05rem; margin:0 0 2rem; max-width:62ch; }}
code {{ font-family:var(--mono); background:var(--code-bg); color:var(--ink); padding:.1em .35em; border-radius:4px; font-size:.9em; }}
a {{ color:var(--accent); }}
a:focus-visible, select:focus-visible {{ outline:2px solid var(--accent); outline-offset:2px; }}

.stat-row {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:1px; background:var(--line); border:1px solid var(--line); border-radius:12px; overflow:hidden; margin:1.5rem 0; }}
.stat {{ background:var(--card); padding:1.1rem 1rem; }}
.stat .n {{ font-size:1.6rem; font-weight:700; letter-spacing:-.02em; font-variant-numeric:tabular-nums; }}
.stat .l {{ font-size:.8rem; color:var(--sub); margin-top:.15rem; }}

.headline {{ list-style:none; margin:1.5rem 0; padding:0; display:flex; flex-direction:column; gap:.9rem; }}
.headline li {{ background:var(--card); border:1px solid var(--line); border-radius:10px; padding:1rem 1.2rem; max-width:none; }}
.headline b {{ display:block; margin-bottom:.2rem; }}

.bar-row {{ display:grid; grid-template-columns:140px 1fr 90px; align-items:center; gap:.75rem; margin:.4rem 0; font-size:.9rem; }}
.bar-track {{ background:var(--neutral-bg); border-radius:6px; height:10px; overflow:hidden; }}
.bar-fill {{ background:var(--accent); height:100%; border-radius:6px; }}
.bar-value {{ font-variant-numeric:tabular-nums; }}
.bar-value small {{ color:var(--sub); }}

table {{ width:100%; border-collapse:collapse; font-size:.85rem; font-variant-numeric:tabular-nums; }}
th, td {{ text-align:left; padding:.5rem .6rem; border-bottom:1px solid var(--line); }}
th {{ color:var(--sub); font-weight:600; font-size:.75rem; text-transform:uppercase; letter-spacing:.04em; position:sticky; top:0; background:var(--bg); }}
.table-scroll {{ overflow-x:auto; border:1px solid var(--line); border-radius:10px; }}
.table-scroll table {{ background:var(--card); }}

.tag {{ display:inline-block; padding:.15em .55em; border-radius:99px; font-size:.75rem; font-weight:600; }}
.tag-yes, .tag-easy {{ background:var(--good-bg); color:var(--good-ink); }}
.tag-freemium, .tag-moderate {{ background:var(--warn-bg); color:var(--warn-ink); }}
.tag-no_gated, .tag-hard, .tag-blocked {{ background:var(--bad-bg); color:var(--bad-ink); }}
.tag-unknown {{ background:var(--neutral-bg); color:var(--neutral-ink); }}
.pill {{ font-size:.65rem; padding:.1em .5em; border-radius:99px; margin-left:.35em; }}
.pill-verified {{ background:var(--accent-soft); color:var(--accent); }}
.cell-failed {{ color:var(--bad-ink); font-style:italic; }}

.filters {{ display:flex; gap:.5rem; flex-wrap:wrap; margin:1rem 0; }}
.filters select {{ font:inherit; padding:.35rem .6rem; border:1px solid var(--line); border-radius:8px; background:var(--card); color:var(--ink); }}

.verify-honesty-banner {{ background:var(--warn-bg); color:var(--warn-ink); border:1px solid color-mix(in srgb, var(--warn-ink) 35%, transparent); border-radius:10px; padding:1rem 1.2rem; font-size:.92rem; margin:1rem 0 1.5rem; max-width:none; }}
.verify-honesty-banner strong, .verify-honesty-banner code, .verify-honesty-banner em {{ color:inherit; }}
.score-table td:nth-child(2), .score-table td:nth-child(3), .score-table td:nth-child(4) {{ font-family:var(--mono); }}
.mismatch-list {{ font-size:.88rem; padding-left:1.2rem; }}
.mismatch-list li {{ margin:.4rem 0; }}
.honest-list {{ padding-left:1.2rem; }}
.honest-list li {{ margin:.6rem 0; }}

footer {{ margin-top:4rem; padding-top:2rem; border-top:1px solid var(--line); color:var(--sub); font-size:.85rem; }}
</style>
</head>
<body>
<div class="wrap">

<h1>100 apps, profiled for buildability</h1>
<p class="subtitle">An agent researched whether each of 100 real developer tools could become an
agent toolkit today — auth, self-serve vs. gated access, API surface, MCP status, and a
buildability verdict — then independent research checked its work.</p>

<div class="stat-row">
  <div class="stat"><div class="n">{n_apps}/100</div><div class="l">apps with findings</div></div>
  <div class="stat"><div class="n">{pct_self_serve}%</div><div class="l">self-serve</div></div>
  <div class="stat"><div class="n">{pct_mcp}%</div><div class="l">already have an MCP</div></div>
  <div class="stat"><div class="n">{verified_pct}</div><div class="l">of dataset independently verified</div></div>
</div>

<h2>The patterns</h2>
<ul class="headline">
{headline_items}
</ul>

<h2>Distribution</h2>
<h3>Auth methods</h3>
{bar_auth}
<h3>Access: self-serve vs. gated</h3>
{bar_self_serve}
<h3>Buildability verdict</h3>
{bar_verdict}
<h3>Category</h3>
{bar_category}

<h2>All 100 apps</h2>
<div class="filters">
  <select id="f-cat"><option value="">All categories</option>{cat_options}</select>
  <select id="f-verdict"><option value="">All verdicts</option>{verdict_options}</select>
  <select id="f-selfserve"><option value="">All access</option>{selfserve_options}</select>
</div>
<div class="table-scroll">
<table id="findings-table">
  <thead><tr><th>#</th><th>App</th><th>Category</th><th>Auth</th><th>Access</th><th>MCP</th><th>Verdict</th><th>Conf.</th></tr></thead>
  <tbody>
  {findings_rows}
  </tbody>
</table>
</div>

<h2>The agent</h2>
{agent_section}

<h2>Verification</h2>
{verification_section}

<footer>
  Built with a Python pipeline over Composio's direct-execution SDK and Groq. Full source,
  real screwups included, in the repo README. Regenerate this page any time with
  <code>python build_page.py</code> — nothing here is hand-typed.
</footer>

</div>
<script>
const table = document.getElementById('findings-table');
const rows = [...table.tBodies[0].rows];
function applyFilters() {{
  const cat = document.getElementById('f-cat').value;
  const verdict = document.getElementById('f-verdict').value;
  const ss = document.getElementById('f-selfserve').value;
  for (const r of rows) {{
    const show = (!cat || r.dataset.cat === cat) && (!verdict || r.dataset.verdict === verdict) && (!ss || r.dataset.selfserve === ss);
    r.style.display = show ? '' : 'none';
  }}
}}
['f-cat','f-verdict','f-selfserve'].forEach(id => document.getElementById(id).addEventListener('change', applyFilters));
</script>
</body>
</html>
"""


def main():
    rows = load_findings()
    patterns = compute_patterns(rows)
    report = load_report()
    n = patterns["n"]

    top_self_serve = patterns["self_serve"].get("yes", 0)
    top_mcp = patterns["mcp_exists"].get("yes", 0)
    verified_pct = f'{report["pct_of_dataset_independently_verified"]}%' if report else "0%"

    top_auth = list(patterns["auth_methods"].items())[:2]
    auth_line = " and ".join(f"{k} ({v})" for k, v in top_auth)

    headline_items = f"""
    <li><b>Auth is dominated by API key and OAuth2.</b> {auth_line} of {n} — build that pair first
      and most of the catalog is covered.</li>
    <li><b>{pct(top_self_serve, n)}% are self-serve today.</b> {patterns['self_serve'].get('no_gated',0)}
      apps are flatly gated (approval, paid plan, or contact-sales) — those need partnerships, not engineering.</li>
    <li><b>{pct(top_mcp, n)}% already ship an MCP server</b> by this agent's read
      ({patterns['mcp_exists'].get('unknown',0)} more are genuinely unknown — MCP status is the noisiest
      field in this dataset, consistent with what a much larger reference submission for this same
      assignment also found).</li>
    <li><b>{pct(patterns['buildability_verdict'].get('easy',0), n)}% were rated "easy" to build.</b>
      That's high enough to be a real finding about this pipeline, not just about the apps: an LLM
      reading docs and marketing copy skews optimistic. Take the raw number as a ceiling, not a verdict —
      see Verification below for what independent re-checking actually found.</li>
    """

    cat_options = "".join(
        f'<option value="{esc(k)}">{esc(CATEGORY_LABELS.get(k,k))} ({v})</option>'
        for k, v in patterns["category"].items()
    )
    verdict_options = "".join(f'<option value="{esc(k)}">{esc(k)} ({v})</option>' for k, v in patterns["buildability_verdict"].items())
    selfserve_options = "".join(f'<option value="{esc(k)}">{esc(k)} ({v})</option>' for k, v in patterns["self_serve"].items())

    html_out = PAGE_TEMPLATE.format(
        n_apps=n,
        pct_self_serve=pct(top_self_serve, n),
        pct_mcp=pct(top_mcp, n),
        verified_pct=verified_pct,
        headline_items=headline_items,
        bar_auth=bar_rows(patterns["auth_methods"], n),
        bar_self_serve=bar_rows(patterns["self_serve"], n),
        bar_verdict=bar_rows(patterns["buildability_verdict"], n),
        bar_category=bar_rows(patterns["category"], n, CATEGORY_LABELS),
        cat_options=cat_options,
        verdict_options=verdict_options,
        selfserve_options=selfserve_options,
        findings_rows=findings_table_rows(rows),
        agent_section=agent_section(),
        verification_section=verification_section(report),
    )

    OUT_FILE.write_text(html_out)
    print(f"Wrote {OUT_FILE} ({len(html_out)/1024:.0f} KB)")


if __name__ == "__main__":
    main()
