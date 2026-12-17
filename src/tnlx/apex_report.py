"""Render an apex-lint result as a standalone HTML report and (optionally)
open it in the browser.

The report is self-contained (inline CSS, no external assets), so it can be
written to a temp file and opened straight in a browser. Every rule that fires
is paired with a concrete remediation from :data:`REMEDIATIONS` — the "what to
do about it" the user asked for.

The CLI wires this so that, with ``--open`` (or ``TNLX_APEX_OPEN=1``), the
report opens automatically **only when there are errors**.
"""

from __future__ import annotations

import html as _html
import tempfile
import webbrowser
from itertools import groupby
from pathlib import Path
from typing import Callable, List, Optional, Tuple


# rule_id -> concrete remediation shown in the report.
REMEDIATIONS = {
    "pattern_stop_orphan":
        "The pattern lists a stop that is not in its parent line's lineStops. "
        "Add the stop to the line's lineStops, or drop it from patternStops. "
        "This is the getStopIdInLine inconsistency apex rejects at load.",
    "pattern_stop_unknown":
        "The pattern references a stopLongID absent from the global stops "
        "catalog. Fix the id, or add the stop to stops[].",
    "line_stop_unknown":
        "lineStops references a stopLongID absent from the global stops "
        "catalog. Fix the id, or add the stop to stops[].",
    "stop_zone_unknown":
        "A stop or pattern stop references a zone id missing from zones[]. "
        "Fix the zone id, or add it to the zones catalog.",
    "duplicate_stop_id":
        "The same stopLongID appears more than once in stops[]. Remove the "
        "duplicates so every stop id is unique.",
    "duplicate_line":
        "A (lineLongID, operatorLongID) pair is repeated. Remove the duplicate "
        "line entry.",
    "duplicate_pattern":
        "A patternLongID is repeated within the same line. Make pattern ids "
        "unique per line.",
    "duplicate_title_id":
        "A titleLongID is repeated. Make title ids unique.",
    "duplicate_channel_id":
        "A channelID is repeated. Make channel ids unique.",
    "duplicate_product_id":
        "A productLongID is repeated. Make product ids unique.",
    "netw_line_operator_unknown":
        "A line's operatorLongID is not declared in technical_parameters."
        "operators. Add the operator to tech, or fix the reference.",
    "netw_zone_operator_unknown":
        "A zone references an operator not declared in tech.operators.",
    "comm_product_operator_unknown":
        "A product references an operator not declared in tech.operators.",
    "comm_card_type_unknown":
        "A product accepts a cardTypeID not declared in tech.cardTypes.",
    "comm_product_channel_unknown":
        "A product references a channelID not declared in comm.channels.",
    "tech_version_too_old_for_comm":
        "technical_parameters fileVersion is below the minimum the commercial "
        "offer requires. Republish/raise the tech file version.",
    "netw_version_too_old_for_comm":
        "network fileVersion is below the minimum the commercial offer "
        "requires. Republish/raise the network file version.",
    "tech_version_too_old_for_netw":
        "technical_parameters fileVersion is below the minimum the network "
        "file requires. Republish/raise the tech file version.",
    "schema":
        "The JSON does not match the expected shape (an array field holds a "
        "non-object, or is not an array). Fix the structure before publishing.",
    "json_shape":
        "The top-level JSON must be an object.",
    "invalid_json":
        "The file is not valid JSON. Fix the syntax error at the reported "
        "line/column.",
    "invalid_encoding":
        "The file is not valid UTF-8. Re-export it as UTF-8 (no BOM, not "
        "latin-1).",
    "read_error":
        "The file could not be read (permissions, it is a directory, or it is "
        "too large).",
    "file_not_found":
        "The path does not exist. Check the file name.",
    "unsupported_file_type":
        "The file type could not be determined from the name. Pass --type to "
        "force it.",
    "no_lines":
        "The network file has no lines[]. apex needs at least one line.",
    "no_stops":
        "The network file has no stops[]. apex needs the global stops catalog.",
    # warnings
    "empty_line_stops":
        "The line has no lineStops. Usually a data gap; confirm it is intended.",
    "empty_pattern_stops":
        "The pattern has no patternStops. Confirm it is intended.",
    "no_actions":
        "The action list has no items. Normal for a fresh install.",
    "missing_apex_min_version":
        "general.apexMinVersion is not set; apex may refuse to load the file.",
    "netw_no_operation_plan":
        "network has no general.operationPlanID; products tied to an operation "
        "plan may not validate.",
}

_GENERIC_FIX = "Review this finding against the apex configuration."
_MAX_ROWS_PER_RULE = 200


def summarize_counts(individual: List[dict],
                     cross: Optional[dict] = None) -> Tuple[int, int]:
    """Total (errors, warnings) across all per-file reports plus the cross one."""
    errors = warnings = 0
    for r in individual:
        s = r.get("summary", {})
        errors += s.get("errors", 0)
        warnings += s.get("warnings", 0)
    if cross:
        s = cross.get("summary", {})
        errors += s.get("errors", 0)
        warnings += s.get("warnings", 0)
    return errors, warnings


def open_requested(flag: bool, env_value: Optional[str]) -> bool:
    """Whether the browser should open: an explicit --open flag, or a truthy
    TNLX_APEX_OPEN env value."""
    if flag:
        return True
    return str(env_value).strip().lower() in ("1", "true", "yes", "on")


def _e(v) -> str:
    return _html.escape(str(v))


def _render_findings(findings: List[dict]) -> str:
    if not findings:
        return '<p class="clean">No issues.</p>'
    parts: List[str] = []
    ordered = sorted(findings, key=lambda f: (f.get("severity") != "error",
                                              f.get("rule", "")))
    for rule, group in groupby(ordered, key=lambda f: f.get("rule", "")):
        items = list(group)
        sev = items[0].get("severity", "error")
        fix = REMEDIATIONS.get(rule, _GENERIC_FIX)
        rows = []
        for f in items[:_MAX_ROWS_PER_RULE]:
            where = f.get("where", {})
            loc = " ".join(f"{_e(k)}={_e(v)}" for k, v in where.items())
            loc_html = f"<code>{loc}</code> " if loc else ""
            rows.append(f'<li>{loc_html}{_e(f.get("message", ""))}</li>')
        if len(items) > _MAX_ROWS_PER_RULE:
            rows.append(f'<li class="more">... and '
                        f'{len(items) - _MAX_ROWS_PER_RULE} more</li>')
        parts.append(
            f'<div class="rule {_e(sev)}">'
            f'<h4><span class="badge {_e(sev)}">{_e(sev)}</span>'
            f'<code>{_e(rule)}</code><span class="count">{len(items)}x</span></h4>'
            f'<p class="fix"><strong>Fix:</strong> {_e(fix)}</p>'
            f'<ul>{"".join(rows)}</ul>'
            f'</div>')
    return "".join(parts)


def _render_file_card(report: dict) -> str:
    s = report.get("summary", {})
    e, w = s.get("errors", 0), s.get("warnings", 0)
    extra = ""
    if "lines_checked" in s:
        extra = (f' &middot; {_e(s["lines_checked"])} lines / '
                 f'{_e(s.get("stops_checked", 0))} stops')
    status = "err" if e else ("warn" if w else "ok")
    return (
        f'<section class="card {status}">'
        f'<h3>{_e(report.get("file", ""))} '
        f'<span class="type">{_e(report.get("file_type", ""))}</span></h3>'
        f'<p class="counts">{e} errors &middot; {w} warnings{extra}</p>'
        f'{_render_findings(report.get("findings", []))}'
        f'</section>')


def render_html(individual: List[dict], cross: Optional[dict] = None, *,
                generated_label: Optional[str] = None) -> str:
    """Return a standalone HTML document for the given lint result."""
    errors, warnings = summarize_counts(individual, cross)
    banner = "err" if errors else ("warn" if warnings else "ok")
    headline = (f"{errors} error(s), {warnings} warning(s)"
                if (errors or warnings) else "All clean")
    cards = "".join(_render_file_card(r) for r in individual)
    if cross is not None:
        cards += _render_file_card({
            "file": "cross-file (netw x comm x tech)",
            "file_type": "cross_file",
            "summary": cross.get("summary", {}),
            "findings": cross.get("findings", []),
        })
    gen = f'<p class="gen">{_e(generated_label)}</p>' if generated_label else ""
    return (_TEMPLATE
            .replace("__BANNER__", banner)
            .replace("__HEADLINE__", _e(headline))
            .replace("__CARDS__", cards)
            .replace("__GEN__", gen))


def emit_report(individual: List[dict], cross: Optional[dict] = None, *,
                path: Optional[str] = None, open_browser: bool = False,
                generated_label: Optional[str] = None,
                opener: Callable[[str], object] = webbrowser.open) -> dict:
    """Write the HTML report and, when open_browser and there are errors, open
    it. Returns {path, opened, errors}. `opener` is injectable for testing."""
    html_str = render_html(individual, cross, generated_label=generated_label)
    if path:
        out = Path(path)
    else:
        fd = tempfile.NamedTemporaryFile(prefix="apex-lint-", suffix=".html",
                                         delete=False)
        fd.close()
        out = Path(fd.name)
    out.write_text(html_str, encoding="utf-8")

    errors, _ = summarize_counts(individual, cross)
    opened = False
    if open_browser and errors > 0:
        opener(out.as_uri())
        opened = True
    return {"path": str(out), "opened": opened, "errors": errors}


_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>apex-lint report</title>
<style>
:root { color-scheme: light dark; --bg:#f6f7f9; --fg:#1c2024; --card:#fff;
  --muted:#6b7280; --border:#e5e7eb; --err:#c81e1e; --warn:#b45309; --ok:#047857; }
@media (prefers-color-scheme: dark) { :root { --bg:#0f1115; --fg:#e6e8eb;
  --card:#171a1f; --muted:#9aa4b2; --border:#262b33; } }
* { box-sizing:border-box; }
body { margin:0; font:15px/1.5 system-ui,Segoe UI,Roboto,sans-serif;
  background:var(--bg); color:var(--fg); }
.wrap { max-width:960px; margin:0 auto; padding:24px 20px 64px; }
header.banner { border-radius:12px; padding:20px 24px; margin-bottom:20px;
  color:#fff; }
.banner.err { background:linear-gradient(135deg,#c81e1e,#7f1010); }
.banner.warn { background:linear-gradient(135deg,#b45309,#7c3d06); }
.banner.ok { background:linear-gradient(135deg,#047857,#03543f); }
.banner h1 { margin:0; font-size:20px; }
.banner p { margin:4px 0 0; opacity:.92; font-size:14px; }
.card { background:var(--card); border:1px solid var(--border);
  border-left-width:4px; border-radius:10px; padding:16px 18px; margin:14px 0; }
.card.err { border-left-color:var(--err); }
.card.warn { border-left-color:var(--warn); }
.card.ok { border-left-color:var(--ok); }
.card h3 { margin:0 0 4px; font-size:16px; word-break:break-all; }
.type { font-size:12px; color:var(--muted); font-weight:normal; }
.counts { color:var(--muted); font-size:13px; margin:0 0 8px; }
.rule { border-top:1px solid var(--border); padding:10px 0; }
.rule h4 { margin:0 0 4px; font-size:14px; font-weight:600;
  display:flex; align-items:center; gap:8px; }
.badge { display:inline-block; font-size:11px; text-transform:uppercase;
  letter-spacing:.02em; padding:1px 8px; border-radius:999px; color:#fff; }
.badge.error { background:var(--err); } .badge.warning { background:var(--warn); }
.count { color:var(--muted); font-size:12px; font-weight:normal; }
.fix { margin:2px 0 6px; font-size:13px; }
.rule ul { margin:0; padding-left:18px; }
.rule li { font-size:13px; margin:2px 0; }
.rule li.more { color:var(--muted); list-style:none; margin-left:-18px; }
code { background:rgba(127,127,127,.14); padding:1px 5px; border-radius:5px;
  font:12px/1.4 ui-monospace,Consolas,monospace; }
.clean { color:var(--ok); }
.gen { color:var(--muted); font-size:12px; margin-top:24px; }
</style>
</head>
<body>
<div class="wrap">
<header class="banner __BANNER__">
<h1>apex-lint report</h1>
<p>__HEADLINE__</p>
</header>
__CARDS__
__GEN__
</div>
</body>
</html>
"""
