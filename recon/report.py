"""Render results as JSON, Markdown (for pull requests and CI logs) and HTML."""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone

import pandas as pd

from .compare import ReconResult
from .contract import ValidationResult


def to_json(recon: ReconResult | None = None, validation: list[ValidationResult] | None = None,
            evolution: dict | None = None) -> str:
    out: dict = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if validation:
        out["validation"] = [v.as_dict() for v in validation]
    if recon is not None:
        out["reconciliation"] = recon.summary()
        out["reconciliation"]["sample_differences"] = (
            recon.mismatches.drop(columns="_key").head(50).astype(object)
            .where(recon.mismatches.drop(columns="_key").head(50).notna(), None).to_dict(orient="records"))
    if evolution is not None:
        out["contract_change"] = evolution
    return json.dumps(out, indent=2, default=str)


def _md_table(df: pd.DataFrame) -> str:
    def fmt(v):
        if v is None or (isinstance(v, float) and pd.isna(v)):
            return ""
        return f"{v:,.2f}" if isinstance(v, float) else str(v)
    rows = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + "---|" * len(df.columns)]
    rows += ["| " + " | ".join(fmt(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(rows)


def _pct(x: float) -> str:
    return f"{x:.2%}"


def recon_markdown(r: ReconResult, examples: int = 10) -> str:
    status = "PASS" if r.ok else "FAIL"
    lines = [
        f"## Reconciliation: {r.left_name} vs {r.right_name} ({status})",
        "",
        "| Check | Result |",
        "|---|---|",
        f"| Rows | {r.left_rows:,} vs {r.right_rows:,} |",
        f"| Matched on key ({', '.join(r.key)}) | {r.matched_rows:,} |",
        f"| Only in {r.left_name} | {len(r.only_left):,} |",
        f"| Only in {r.right_name} | {len(r.only_right):,} |",
        f"| Duplicate keys | {r.duplicate_keys[r.left_name]:,} / {r.duplicate_keys[r.right_name]:,} |",
        f"| Matched rows with differences | {r.mismatched_rows:,} |",
        f"| Clean match rate | {_pct(r.match_rate)} |",
        "",
    ]
    diffs = {c: n for c, n in r.column_mismatches.items() if n}
    if diffs:
        lines += ["**Differences by column**", "", "| Column | Rows |", "|---|---|"]
        lines += [f"| {c} | {n:,} |" for c, n in sorted(diffs.items(), key=lambda kv: -kv[1])]
        lines.append("")
    if len(r.control_totals):
        lines += ["**Control totals**", "",
                  f"| Column | {r.left_name} | {r.right_name} | Difference | Ties out |", "|---|---|---|---|---|"]
        for t in r.control_totals.to_dict(orient="records"):
            lines.append(f"| {t['column']} | {t[r.left_name]:,.2f} | {t[r.right_name]:,.2f} | "
                         f"{t['difference']:,.2f} | {'yes' if t['within_tolerance'] else 'no'} |")
        lines.append("")
    if len(r.mismatches):
        per_col = max(1, examples // max(1, r.mismatches["column"].nunique()))
        sample = r.mismatches.groupby("column", sort=False).head(per_col).drop(columns="_key")
        lines += ["**Sample differences**", "", _md_table(sample), ""]
    return "\n".join(lines)


def validation_markdown(v: ValidationResult) -> str:
    status = "PASS" if v.ok else "FAIL"
    lines = [f"## Contract {v.contract} v{v.version}: {v.rows:,} rows ({status})", ""]
    if v.violations:
        lines += ["| Column | Rule | Rows | Examples |", "|---|---|---|---|"]
        for x in v.violations:
            ex = ", ".join(map(str, x.examples[:3]))
            lines.append(f"| {x.column} | {x.rule} | {x.count:,} | {ex} |")
        lines.append("")
    return "\n".join(lines)


def evolution_markdown(e: dict) -> str:
    verdict = "OK" if e["version_ok"] else "VERSION BUMP TOO SMALL"
    lines = [f"## Contract change {e['old_version']} -> {e['new_version']} ({verdict})", "",
             f"Required bump: **{e['required_bump']}**, declared bump: **{e['declared_bump']}**", ""]
    if e["changes"]:
        lines += ["| Column | Kind | Change |", "|---|---|---|"]
        lines += [f"| {c['column']} | {c['kind']} | {c['detail']} |" for c in e["changes"]]
        lines.append("")
    return "\n".join(lines)


_CSS = """
:root{color-scheme:light;--bg:#fff;--panel:#f6f7f9;--border:#e3e5e8;--text:#191919;--muted:#666;
--good:#0a7d32;--bad:#c62828;--accent:#257de0}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#141414;--panel:#1e1e1e;--border:#2e2e2e;
--text:#efefef;--muted:#9c9c9c;--good:#3fb950;--bad:#f85149;--accent:#338ced}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);
font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
main{max-width:1100px;margin:0 auto;padding:28px 20px 48px}h1{font-size:22px;margin:0 0 4px}
h2{font-size:15px;margin:28px 0 10px}.sub{color:var(--muted);margin:0 0 20px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px}
.tile{background:var(--panel);border:1px solid var(--border);border-radius:10px;padding:12px 14px}
.tile .k{font-size:12px;color:var(--muted)}.tile .v{font-size:24px;font-weight:700;font-variant-numeric:tabular-nums}
.badge{display:inline-block;padding:2px 10px;border-radius:999px;font-weight:700;font-size:12px;color:#fff}
.pass{background:var(--good)}.fail{background:var(--bad)}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th{text-align:left;color:var(--muted);font-weight:500;font-size:12px;border-bottom:1px solid var(--border);padding:6px}
td{border-bottom:1px solid var(--border);padding:6px}td.n{text-align:right}
.bar{height:8px;border-radius:4px;background:var(--accent)}
"""


def _table(df: pd.DataFrame) -> str:
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    body = []
    for row in df.itertuples(index=False):
        cells = []
        for v in row:
            num = isinstance(v, (int, float)) and not isinstance(v, bool)
            if v is None or (isinstance(v, float) and pd.isna(v)):
                txt = ""
            else:
                txt = f"{v:,.2f}" if isinstance(v, float) else str(v)
            cells.append(f'<td class="{"n" if num else ""}">{html.escape(txt)}</td>')
        body.append("<tr>" + "".join(cells) + "</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def to_html(recon: ReconResult | None = None, validation: list[ValidationResult] | None = None,
            evolution: dict | None = None, title: str = "Data reconciliation report") -> str:
    parts = [f"<h1>{html.escape(title)}</h1>",
             f'<p class="sub">Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC</p>']

    if recon is not None:
        badge = '<span class="badge pass">PASS</span>' if recon.ok else '<span class="badge fail">FAIL</span>'
        tiles = [("Clean match rate", _pct(recon.match_rate)),
                 ("Matched on key", f"{recon.matched_rows:,}"),
                 ("Rows with differences", f"{recon.mismatched_rows:,}"),
                 (f"Only in {recon.left_name}", f"{len(recon.only_left):,}"),
                 (f"Only in {recon.right_name}", f"{len(recon.only_right):,}"),
                 ("Duplicate keys", f"{sum(recon.duplicate_keys.values()):,}")]
        parts.append(f"<h2>{html.escape(recon.left_name)} vs {html.escape(recon.right_name)} {badge}</h2>")
        parts.append('<div class="tiles">' + "".join(
            f'<div class="tile"><div class="k">{html.escape(k)}</div><div class="v">{v}</div></div>'
            for k, v in tiles) + "</div>")
        diffs = sorted(((c, n) for c, n in recon.column_mismatches.items() if n), key=lambda kv: -kv[1])
        if diffs:
            top = max(n for _, n in diffs)
            rows = "".join(f'<tr><td>{html.escape(c)}</td><td class="n">{n:,}</td>'
                           f'<td style="width:50%"><div class="bar" style="width:{n / top * 100:.1f}%"></div></td></tr>'
                           for c, n in diffs)
            parts.append("<h2>Differences by column</h2><table><thead><tr><th>Column</th><th>Rows</th><th></th>"
                         f"</tr></thead><tbody>{rows}</tbody></table>")
        if len(recon.control_totals):
            ct = recon.control_totals.copy()
            ct["within_tolerance"] = ct["within_tolerance"].map({True: "yes", False: "no"})
            parts.append("<h2>Control totals</h2>" + _table(ct.rename(columns={"within_tolerance": "ties out"})))
        if len(recon.mismatches):
            per_col = max(1, 24 // max(1, recon.mismatches["column"].nunique()))
            sample = recon.mismatches.groupby("column", sort=False).head(per_col).drop(columns="_key")
            parts.append("<h2>Sample differences</h2>" + _table(sample))
        for label, frame in ((f"Only in {recon.left_name}", recon.only_left),
                             (f"Only in {recon.right_name}", recon.only_right)):
            if len(frame):
                parts.append(f"<h2>{html.escape(label)}</h2>" + _table(frame.head(15)))

    for v in validation or []:
        badge = '<span class="badge pass">PASS</span>' if v.ok else '<span class="badge fail">FAIL</span>'
        parts.append(f"<h2>Contract {html.escape(v.contract)} v{html.escape(v.version)}: "
                     f"{v.rows:,} rows {badge}</h2>")
        if v.violations:
            vt = pd.DataFrame([{"column": x.column, "rule": x.rule, "rows": x.count,
                                "examples": ", ".join(map(str, x.examples[:3]))} for x in v.violations])
            parts.append(_table(vt))

    if evolution is not None:
        badge = ('<span class="badge pass">VERSION OK</span>' if evolution["version_ok"]
                 else '<span class="badge fail">BUMP TOO SMALL</span>')
        parts.append(f"<h2>Contract change {evolution['old_version']} to {evolution['new_version']} {badge}</h2>"
                     f"<p>Required bump: <b>{evolution['required_bump']}</b>, declared: "
                     f"<b>{evolution['declared_bump']}</b></p>")
        if evolution["changes"]:
            parts.append(_table(pd.DataFrame(evolution["changes"])))

    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width, initial-scale=1"><title>{html.escape(title)}</title>'
            f"<style>{_CSS}</style></head><body><main>{''.join(parts)}</main></body></html>")
