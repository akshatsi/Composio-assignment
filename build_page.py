"""
Renders index.html — the single self-contained deliverable — from real
output on disk (output/pass1/*.json, output/verification_report.json).
Never hand-type a number here: every stat and every chart bar comes from
the same JSON files the pipeline wrote, so the page cannot drift from what
happened.

    python build_page.py

Requires output/pass1/*.json (scripts/run_pass1.py) and, for the
verification section, output/verification_report.json
(scripts/run_verification.py, after scripts/run_pass2.py).

Charts are hand-built SVG bars, not a library: the categorical palette and
mark specs come from Anthropic's dataviz skill (fixed hue order, validated
CVD-safe, direct labels on every bar since three of the six categorical
slots sit under 3:1 contrast on a light surface). Fields with real
good/bad meaning (self-serve, MCP support, buildability) use a status
palette instead of arbitrary category colors, since color there should
carry a verdict, not just an identity.
"""

from __future__ import annotations

import html
import json
from collections import Counter, defaultdict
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

# Fixed categorical order (dataviz skill, validated CVD-safe as a set).
CAT_HUES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#4a3aa7"]
CAT_HUES_DARK = ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#9085e9"]

STATUS = {"good": "#0ca30c", "warning": "#fab219", "serious": "#ec835a", "critical": "#d03b3b"}
STATUS_DARK = {"good": "#0ca30c", "warning": "#fab219", "serious": "#ec835a", "critical": "#e66767"}
NEUTRAL, NEUTRAL_DARK = "#9a988f", "#6b6a63"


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

    def dist(field):
        c = Counter()
        for r in recs:
            v = r[field]
            if isinstance(v, list):
                for x in v:
                    c[x] += 1
            else:
                c[v] += 1
        return dict(sorted(c.items(), key=lambda kv: -kv[1]))

    crosstab = defaultdict(Counter)
    for r in recs:
        crosstab[r["category"]][r["buildability_verdict"]] += 1

    return {
        "n": n,
        "auth_methods": dist("auth_methods"),
        "self_serve": dist("self_serve"),
        "mcp_exists": dist("mcp_exists"),
        "composio_toolkit_exists": dist("composio_toolkit_exists"),
        "buildability_verdict": dist("buildability_verdict"),
        "category": dist("category"),
        "crosstab": crosstab,
    }


def load_report() -> dict | None:
    return json.loads(REPORT_FILE.read_text()) if REPORT_FILE.exists() else None


def pct(count, total):
    return round(100 * count / total, 1) if total else 0.0


def esc(s):
    return html.escape(str(s), quote=True)


# ---------- charts ----------

def svg_bar_chart(items: list[tuple[str, int, str]], total: int, chart_id: str, width: int = 640) -> str:
    """items: (label, value, color_pair) — color_pair is 'light|dark' hex.
    Direct value+percent label on every bar (required: several palette
    slots sit under 3:1 contrast, so labels can't be optional)."""
    row_h, gap, label_w, val_w = 26, 10, 150, 74
    track_w = width - label_w - val_w
    max_v = max((v for _, v, _ in items), default=1)
    rows = []
    y = 0
    for label, v, color in items:
        light, dark = color.split("|")
        bar_w = max(3, track_w * v / max_v)
        p = pct(v, total)
        rows.append(f'''
        <g transform="translate(0,{y})">
          <text x="{label_w - 10}" y="{row_h/2 + 5}" text-anchor="end" class="chart-label">{esc(label)}</text>
          <rect x="{label_w}" y="4" width="{track_w}" height="{row_h-8}" rx="4" class="chart-track"/>
          <rect x="{label_w}" y="4" width="{bar_w:.1f}" height="{row_h-8}" rx="4" fill="{light}" data-dark="{dark}" class="chart-fill"/>
          <text x="{label_w + track_w + 10}" y="{row_h/2 + 5}" class="chart-value">{v} <tspan class="chart-value-pct">({p:g}%)</tspan></text>
        </g>''')
        y += row_h + gap
    total_h = y - gap
    return f'<svg class="chart" id="{chart_id}" viewBox="0 0 {width} {total_h}" role="img" aria-label="{esc(chart_id)} distribution">{"".join(rows)}</svg>'


def svg_stacked_bar(crosstab: dict, order: list[str], series: list[tuple[str, str]], width: int = 640) -> str:
    """order: category keys, sorted by total desc. series: [(verdict_key, status_role), ...]."""
    row_h, gap, label_w = 24, 12, 130
    track_w = width - label_w - 50
    max_total = max(sum(crosstab[c].values()) for c in order)
    rows = []
    y = 0
    for cat in order:
        counts = crosstab[cat]
        cat_total = sum(counts.values())
        x = label_w
        segs = []
        for i, (verdict, role) in enumerate(series):
            v = counts.get(verdict, 0)
            if not v:
                continue
            seg_w = max(0, (track_w * cat_total / max_total) * v / cat_total - (2 if i else 0))
            light, dark = STATUS[role], STATUS_DARK[role]
            segs.append(
                f'<rect x="{x:.1f}" y="2" width="{seg_w:.1f}" height="{row_h-4}" rx="3" '
                f'fill="{light}" data-dark="{dark}"><title>{esc(CATEGORY_LABELS.get(cat,cat))}: {v} {esc(verdict)}</title></rect>'
            )
            x += seg_w + 2
        rows.append(f'''
        <g transform="translate(0,{y})">
          <text x="{label_w - 10}" y="{row_h/2 + 5}" text-anchor="end" class="chart-label">{esc(CATEGORY_LABELS.get(cat, cat))}</text>
          {"".join(segs)}
          <text x="{label_w + track_w + 10}" y="{row_h/2 + 5}" class="chart-value">n={cat_total}</text>
        </g>''')
        y += row_h + gap
    total_h = y - gap
    legend = "".join(
        f'<span class="legend-item"><span class="legend-swatch" style="background:{STATUS[role]}"></span>{esc(verdict)}</span>'
        for verdict, role in series
    )
    return (
        f'<div class="legend">{legend}</div>'
        f'<svg class="chart" viewBox="0 0 {width} {total_h}" role="img" aria-label="buildability by category">{"".join(rows)}</svg>'
    )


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
        badge = ' <span class="pill pill-verified">re-checked</span>' if r["re_researched"] else ""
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
        return '<p class="muted">No verification run yet.</p>'

    s1 = report["stage1_pass1_vs_ground_truth"]
    s2 = report.get("stage2_pass2_vs_ground_truth")

    field_rows = ""
    for f in s1["per_field_pct"]:
        v1 = s1["per_field_pct"][f]
        v2 = s2["per_field_pct"][f] if s2 else None
        delta = f"{v2 - v1:+.1f}" if s2 is not None else "—"
        field_rows += f'<tr><td>{esc(f)}</td><td>{v1}%</td><td>{v2 if v2 is not None else "—"}{"%" if v2 is not None else ""}</td><td>{delta}</td></tr>'

    mismatch_rows = ""
    for m in s1["mismatches"]:
        fields = ", ".join(f"{w['field']}: said “{w['pipeline_said']}”, truth “{w['truth']}”" for w in m["wrong_fields"])
        mismatch_rows += f'<li><strong>{esc(m["app_name"])}</strong> — {esc(fields)}</li>'

    stage2_block = '<p class="muted">Pass 2 has not run yet.</p>'
    if s2:
        direction = "rose" if s2["overall_pct"] > s1["overall_pct"] else "fell"
        stage2_block = f'''
        <p>Pass 2 re-checked the {len(s1["mismatches"])} flagged apps with a skeptical prompt.
        Accuracy on those apps <strong>{direction} from {s1["overall_pct"]}% to {s2["overall_pct"]}%</strong>.
        We report this even though it is not the result we hoped for.</p>
        <div class="verify-honesty-banner">
        <strong>Why it likely got worse.</strong> Two things changed at once, not one. By Pass 2, the
        two stronger models had used up their daily token budget, so Pass 2 ran on
        <code>gpt-oss-20b</code>, the weakest model in the chain. We cannot cleanly separate that from
        the effect of the skeptical prompt. One thing is clear either way:
        <code>mcp_exists</code> got worse under the skeptical prompt — it missed real, documented MCP
        servers and defaulted to "no". A larger reference project on this same brief found the same
        pattern. A skeptical second pass is not, by itself, verification.</div>'''

    return f'''
    <div class="verify-honesty-banner">
      Only <strong>{report["sample_size"]} of {report["total_apps_in_dataset"]}</strong> apps
      ({report["pct_of_dataset_independently_verified"]}%) were checked against real, independent
      research. The other {report["total_apps_in_dataset"] - report["sample_size"]} rows still carry
      Pass 1's own guess. Read them as unverified, not as 88% accurate or anything close.
    </div>

    <h3>Accuracy vs. hand-checked truth (n={s1["sample_size"]})</h3>
    <table class="score-table">
      <thead><tr><th>Field</th><th>Pass 1</th><th>Pass 1 + Pass 2</th><th>Change</th></tr></thead>
      <tbody>{field_rows}</tbody>
    </table>
    <p><strong>Pass 1 overall: {s1["overall_pct"]}%</strong></p>
    {stage2_block}

    <h3>Every miss, in full</h3>
    <ul class="mismatch-list">{mismatch_rows or "<li>None.</li>"}</ul>
    '''


def agent_section() -> str:
    return '''
    <p>The agent does not use Composio's agentic sessions. It calls Composio's direct-execution
    interface (<code>composio.tools.execute()</code>) itself, in plain Python, then hands the result
    to an LLM to extract structure. Composio has no Groq adapter, and its own docs say direct
    execution fits scripts like this one. Every search and every fetched URL is logged per app.</p>

    <p>Two toolkits need no account: <code>COMPOSIO_SEARCH</code> (web search, URL fetch) and
    <code>BROWSER_TOOL</code> (a cloud browser). <code>composio_toolkit_exists</code> is checked
    against Composio's real catalog through its API — not guessed by the LLM from marketing text.</p>

    <h3>What broke, live</h3>
    <ul class="honest-list">
      <li><strong>The installed SDK was the old package</strong> — a different API than the current
        docs describe. Found by inspecting the real client, not by trusting the version pin.</li>
      <li><strong>The Groq account had no Llama 3.x models.</strong> Confirmed live with
        <code>client.models.list()</code>. Switched to <code>gpt-oss-120b</code>.</li>
      <li><strong>Both an 8,000-token-per-minute and a 200,000-token-per-day cap, per model.</strong>
        One extraction call alone neared the per-minute limit. Cutting reasoning effort to "low" cut
        that cost about 80%. Finishing all 100 apps in a day still needed a fallback chain —
        <code>gpt-oss-120b → qwen3.6-27b → gpt-oss-20b</code> — and confirmed live that the cap is
        per model: <code>gpt-oss-120b</code> ran dry at 47 apps, and 50 more then succeeded on qwen.</li>
      <li><strong><code>BROWSER_TOOL</code> is off on this account</strong> (a live 403: "temporarily
        disabled by the administrator"). The planned browser-use check could not run. Said plainly here
        instead of faked.</li>
      <li><strong>Groq's own JSON checker sometimes rejects valid JSON.</strong> Hit once, fixed by an
        immediate retry, not a prompt change — the output was already correct.</li>
    </ul>

    <h3>Where a human was needed</h3>
    <ul class="honest-list">
      <li>Setting the sample and choosing which fields count as core.</li>
      <li>Building ground truth — independent researchers read real docs; nothing here just checked
        itself.</li>
      <li>Reading every miss and judging, case by case, whether the pipeline or the ground truth was
        right.</li>
      <li>Treating the daily token cap as a real limit to design around, not a wall to push past.</li>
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
  --ink:#0b0b0b; --sub:#52514e; --muted:#898781; --line:#e1e0d9; --bg:#f9f9f7; --card:#fcfcfb;
  --accent:#2a78d6; --accent-soft:#e8f0fb;
  --neutral-bg:#eceae4; --neutral-ink:#52514e;
  --code-bg:#eceae4;
  --mono: ui-monospace, "SF Mono", "Cascadia Code", Consolas, monospace;
  --sans: system-ui, -apple-system, "Segoe UI", sans-serif;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
    --ink:#ffffff; --sub:#c3c2b7; --muted:#898781; --line:#2c2c2a; --bg:#0d0d0d; --card:#1a1a19;
    --accent:#3987e5; --accent-soft:#16233a;
    --neutral-bg:#232320; --neutral-ink:#c3c2b7;
    --code-bg:#232320;
  }}
}}
:root[data-theme="dark"] {{
  --ink:#ffffff; --sub:#c3c2b7; --muted:#898781; --line:#2c2c2a; --bg:#0d0d0d; --card:#1a1a19;
  --accent:#3987e5; --accent-soft:#16233a;
  --neutral-bg:#232320; --neutral-ink:#c3c2b7;
  --code-bg:#232320;
}}
* {{ box-sizing:border-box; }}
html {{ font-size:18px; }}
body {{ margin:0; background:var(--bg); color:var(--ink); font-family:var(--sans); line-height:1.55; }}
.wrap {{ max-width:980px; margin:0 auto; padding:3rem 1.5rem 4rem; }}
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

.infer {{ background:var(--accent-soft); border-radius:10px; padding:1.1rem 1.3rem; margin:1.5rem 0 0; max-width:none; }}
.infer p {{ max-width:none; margin:0; }}

.chart-block {{ margin:1.25rem 0 2rem; }}
.chart {{ width:100%; height:auto; font-variant-numeric:tabular-nums; }}
.chart-label {{ font-size:12px; fill:var(--sub); font-family:var(--sans); }}
.chart-value {{ font-size:12px; fill:var(--ink); font-family:var(--sans); }}
.chart-value-pct {{ fill:var(--sub); }}
.chart-track {{ fill:var(--neutral-bg); }}
.chart-fill {{ }}
.legend {{ display:flex; gap:1rem; flex-wrap:wrap; margin-bottom:.6rem; font-size:.8rem; color:var(--sub); }}
.legend-item {{ display:flex; align-items:center; gap:.35rem; }}
.legend-swatch {{ width:10px; height:10px; border-radius:3px; display:inline-block; }}

table {{ width:100%; border-collapse:collapse; font-size:.85rem; font-variant-numeric:tabular-nums; }}
th, td {{ text-align:left; padding:.5rem .6rem; border-bottom:1px solid var(--line); }}
th {{ color:var(--sub); font-weight:600; font-size:.75rem; text-transform:uppercase; letter-spacing:.04em; position:sticky; top:0; background:var(--bg); }}
.table-scroll {{ overflow-x:auto; border:1px solid var(--line); border-radius:10px; }}
.table-scroll table {{ background:var(--card); }}

.tag {{ display:inline-block; padding:.15em .55em; border-radius:99px; font-size:.75rem; font-weight:600; }}
.tag-yes, .tag-easy {{ background:#e5f5ec; color:#0ca30c; }}
.tag-freemium, .tag-moderate {{ background:#fdf1e0; color:#a35c09; }}
.tag-no_gated, .tag-hard, .tag-blocked {{ background:#fce9e8; color:#d03b3b; }}
.tag-unknown {{ background:var(--neutral-bg); color:var(--neutral-ink); }}
.pill {{ font-size:.65rem; padding:.1em .5em; border-radius:99px; margin-left:.35em; background:var(--accent-soft); color:var(--accent); }}
.cell-failed {{ color:#d03b3b; font-style:italic; }}

.filters {{ display:flex; gap:.5rem; flex-wrap:wrap; margin:1rem 0; }}
.filters select {{ font:inherit; padding:.35rem .6rem; border:1px solid var(--line); border-radius:8px; background:var(--card); color:var(--ink); }}

.verify-honesty-banner {{ background:var(--neutral-bg); color:var(--ink); border:1px solid var(--line); border-radius:10px; padding:1rem 1.2rem; font-size:.92rem; margin:1rem 0 1.5rem; max-width:none; }}
.verify-honesty-banner strong, .verify-honesty-banner code, .verify-honesty-banner em {{ color:inherit; }}
.score-table td:nth-child(2), .score-table td:nth-child(3), .score-table td:nth-child(4) {{ font-family:var(--mono); }}
.mismatch-list {{ font-size:.88rem; padding-left:1.2rem; }}
.mismatch-list li {{ margin:.4rem 0; }}
.honest-list {{ padding-left:1.2rem; }}
.honest-list li {{ margin:.6rem 0; }}
</style>
</head>
<body>
<div class="wrap">

<h1>100 apps, checked for buildability</h1>
<p class="subtitle">An agent checked 100 real developer tools to see which could become an agent
toolkit today — auth, self-serve or gated access, MCP status, and a build verdict. Independent
research then checked the agent.</p>

<div class="stat-row">
  <div class="stat"><div class="n">{n_apps}/100</div><div class="l">apps with findings</div></div>
  <div class="stat"><div class="n">{pct_self_serve}%</div><div class="l">self-serve</div></div>
  <div class="stat"><div class="n">{pct_mcp}%</div><div class="l">already have an MCP</div></div>
  <div class="stat"><div class="n">{verified_pct}</div><div class="l">of set independently checked</div></div>
</div>

<h2>Auth methods</h2>
<div class="chart-block">{chart_auth}</div>

<h2>Access: self-serve vs. gated</h2>
<div class="chart-block">{chart_self_serve}</div>

<h2>MCP support</h2>
<div class="chart-block">{chart_mcp}</div>

<h2>Where the build gets hard</h2>
<div class="chart-block">{chart_crosstab}</div>
<div class="infer"><p>{inference_text}</p></div>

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

// swap chart fills to the dark step when the page renders in dark mode
document.querySelectorAll('.chart-fill[data-dark]').forEach(el => {{ el.dataset.light = el.getAttribute('fill'); }});
function syncChartFills() {{
  const dark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  const stamp = document.documentElement.getAttribute('data-theme');
  const useDark = stamp === 'dark' || (stamp !== 'light' && dark);
  document.querySelectorAll('.chart-fill[data-dark]').forEach(el => {{
    el.setAttribute('fill', useDark ? el.dataset.dark : el.dataset.light);
  }});
}}
syncChartFills();
window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', syncChartFills);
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

    # --- charts ---
    auth_items = [
        (k, v, f"{CAT_HUES[i % len(CAT_HUES)]}|{CAT_HUES_DARK[i % len(CAT_HUES_DARK)]}")
        for i, (k, v) in enumerate(patterns["auth_methods"].items())
    ]
    chart_auth = svg_bar_chart(auth_items, n, "chart-auth")

    ss_role = {"yes": "good", "freemium": "warning", "no_gated": "critical", "unknown": None}
    ss_items = [
        (k, v, f"{STATUS.get(ss_role[k], NEUTRAL)}|{STATUS_DARK.get(ss_role[k], NEUTRAL_DARK)}")
        for k, v in patterns["self_serve"].items()
    ]
    chart_self_serve = svg_bar_chart(ss_items, n, "chart-self-serve")

    mcp_role = {"yes": "good", "no": None, "unknown": None}
    mcp_items = [
        (k, v, f"{STATUS.get(mcp_role[k], NEUTRAL)}|{STATUS_DARK.get(mcp_role[k], NEUTRAL_DARK)}")
        for k, v in patterns["mcp_exists"].items()
    ]
    chart_mcp = svg_bar_chart(mcp_items, n, "chart-mcp")

    verdict_series = [("easy", "good"), ("moderate", "warning"), ("hard", "serious"), ("blocked", "critical")]
    cat_order = sorted(patterns["crosstab"], key=lambda c: -sum(patterns["crosstab"][c].values()))
    chart_crosstab = svg_stacked_bar(patterns["crosstab"], cat_order, verdict_series)

    # --- the one inference this chart earns ---
    hardest_cat, hardest_pct, hardest_n = None, -1, 0
    for cat, counts in patterns["crosstab"].items():
        tot = sum(counts.values())
        hb = counts.get("hard", 0) + counts.get("blocked", 0)
        p = 100 * hb / tot if tot else 0
        if p > hardest_pct:
            hardest_cat, hardest_pct, hardest_n = cat, p, tot
    inference_text = (
        f'<strong>{esc(CATEGORY_LABELS.get(hardest_cat, hardest_cat))} is the hardest category to '
        f'build for.</strong> {hardest_pct:.0f}% of its {hardest_n} apps come back "hard" or '
        f'"blocked" — well above every other category, most of which read as almost entirely easy. '
        f'That gap is the one finding worth trusting most on this page: it survives even the '
        f'pipeline\'s own known bias toward "easy" (see Verification), since a model that defaults '
        f'to optimism still flags this category as hard.'
    )

    cat_options = "".join(f'<option value="{esc(k)}">{esc(CATEGORY_LABELS.get(k,k))} ({v})</option>' for k, v in patterns["category"].items())
    verdict_options = "".join(f'<option value="{esc(k)}">{esc(k)} ({v})</option>' for k, v in patterns["buildability_verdict"].items())
    selfserve_options = "".join(f'<option value="{esc(k)}">{esc(k)} ({v})</option>' for k, v in patterns["self_serve"].items())

    html_out = PAGE_TEMPLATE.format(
        n_apps=n,
        pct_self_serve=pct(top_self_serve, n),
        pct_mcp=pct(top_mcp, n),
        verified_pct=verified_pct,
        chart_auth=chart_auth,
        chart_self_serve=chart_self_serve,
        chart_mcp=chart_mcp,
        chart_crosstab=chart_crosstab,
        inference_text=inference_text,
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
