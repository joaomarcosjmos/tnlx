"""Static validator for apex configuration JSONs (apx_netw / apx_comm /
apx_tech / apx_list).

Catches the same classes of bugs that apex's C++ parser rejects at
`testCreateInstance` (Pattern×Line stop orphans, unknown references,
duplicates, missing required fields) but runs entirely offline against
a local JSON file — no apex VM, no MinIO, no publication needed.

Each finding has shape:

    {
      "severity": "error" | "warning",
      "rule": "<rule_id>",
      "file_type": "network" | "commercial_offer" | "technical_parameters" | "list_actions",
      "where": {<jsonpath-ish breadcrumbs>},
      "message": "<human description>",
    }

Aggregate result:

    {
      "file": "<input path>",
      "file_type": "network",
      "summary": {"errors": N, "warnings": M, "lines_checked": L, "stops_checked": S},
      "findings": [...]
    }
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# File-type detection
# ---------------------------------------------------------------------------
def detect_file_type(path: Path, data: Optional[dict] = None) -> str:
    """Pick a file type from the filename, then sanity-check by content."""
    name = path.name.lower()
    if "netw" in name or "network" in name or "topology" in name:
        return "network"
    if "comm" in name or "commercial" in name or "offer" in name or "catalog" in name:
        return "commercial_offer"
    if "tech" in name or "param" in name:
        return "technical_parameters"
    if "list" in name or "action" in name:
        return "list_actions"
    # Fallback by content
    if data:
        keys = set(data.keys())
        if {"lines", "stops"}.issubset(keys):
            return "network"
        if "titles" in keys or "channels" in keys:
            return "commercial_offer"
        if "actions" in keys or "list" in keys:
            return "list_actions"
        if "apexMinVersion" in keys or "general" in keys and "lines" not in keys:
            return "technical_parameters"
    return "unknown"


# ---------------------------------------------------------------------------
# Rules — network (apx_netw)
# ---------------------------------------------------------------------------
def _finding(severity: str, rule: str, message: str, **where) -> dict:
    return {"severity": severity, "rule": rule, "message": message,
            "where": {k: v for k, v in where.items() if v is not None}}


def _as_list(v: Any) -> list:
    """Return v when it is a list, else an empty list (defensive helper)."""
    return v if isinstance(v, list) else []


def lint_network(data: dict) -> List[dict]:
    """All validation rules for the network topology JSON."""
    findings: List[dict] = []

    if not isinstance(data, dict):
        return [_finding("error", "json_shape", "Top-level JSON must be an object")]

    lines = _as_list(data.get("lines"))
    stops = _as_list(data.get("stops"))
    zones = _as_list(data.get("zones"))

    if not lines:
        findings.append(_finding("error", "no_lines",
                                 "JSON has no 'lines' array; apex requires at least one line"))
    if not stops:
        findings.append(_finding("error", "no_stops",
                                 "JSON has no 'stops' array; apex needs the global stops catalog"))

    # Guard: every element must be an object. Report schema issues and drop the
    # offenders so the remaining rules never crash on `.get`.
    for coll_name, coll in (("stops", stops), ("lines", lines), ("zones", zones)):
        bad = sum(1 for x in coll if not isinstance(x, dict))
        if bad:
            findings.append(_finding(
                "error", "schema",
                f"'{coll_name}' has {bad} non-object element(s)",
                collection=coll_name))
    stops = [x for x in stops if isinstance(x, dict)]
    lines = [x for x in lines if isinstance(x, dict)]
    zones = [x for x in zones if isinstance(x, dict)]

    # Build lookup tables
    all_stop_ids = {str(s.get("stopLongID")) for s in stops
                    if s.get("stopLongID") is not None}
    all_zone_ids = {str(z.get("zoneLongID") or z.get("id")) for z in zones
                    if (z.get("zoneLongID") or z.get("id")) is not None}

    def _zone_refs_unknown(container: dict, **where) -> None:
        """Emit stop_zone_unknown for any id in container['zones'] (a LIST)
        absent from the global zone catalog. No-op when the catalog is empty."""
        if not all_zone_ids:
            return
        for z_ref in _as_list(container.get("zones")):
            if str(z_ref) not in all_zone_ids:
                findings.append(_finding(
                    "error", "stop_zone_unknown",
                    f"references zone {z_ref} not in the global zones catalog",
                    zone=str(z_ref), **where))

    # Rule: duplicate stop IDs in the global stops list (ignore missing ids)
    stop_id_count = Counter(str(s.get("stopLongID")) for s in stops
                            if s.get("stopLongID") is not None)
    for stop_id, n in stop_id_count.items():
        if n > 1:
            findings.append(_finding(
                "error", "duplicate_stop_id",
                f"Stop {stop_id} appears {n} times in the global stops list",
                stop=stop_id,
            ))

    # Rule: global stops referencing unknown zones
    for s in stops:
        _zone_refs_unknown(s, stop=str(s.get("stopLongID")))

    # Rule: duplicate (line, operator) pairs
    line_pair_count = Counter(
        (str(l.get("lineLongID")), str(l.get("operatorLongID"))) for l in lines
    )
    for (line_id, op), n in line_pair_count.items():
        if n > 1:
            findings.append(_finding(
                "error", "duplicate_line",
                f"Line {line_id} (op {op}) appears {n} times",
                line=line_id, operator=op,
            ))

    # Per-line rules
    for line in lines:
        line_id = str(line.get("lineLongID"))
        operator = str(line.get("operatorLongID"))
        line_stops = [s for s in _as_list(line.get("lineStops")) if isinstance(s, dict)]
        line_stop_ids = {str(s.get("stopLongID")) for s in line_stops}

        if not line_stop_ids:
            findings.append(_finding(
                "warning", "empty_line_stops",
                "Line has no stops in lineStops",
                line=line_id, operator=operator,
            ))

        # lineStops referencing unknown stops
        for s_id in line_stop_ids:
            if s_id and all_stop_ids and s_id not in all_stop_ids:
                findings.append(_finding(
                    "error", "line_stop_unknown",
                    f"lineStops references stop {s_id} not present in global stops",
                    line=line_id, operator=operator, stop=s_id,
                ))

        # Pattern rules
        pattern_ids_seen: Counter = Counter()
        for pattern in _as_list(line.get("patterns")):
            if not isinstance(pattern, dict):
                continue
            pid = str(pattern.get("patternLongID"))
            pattern_ids_seen[pid] += 1
            p_stops = [s for s in _as_list(pattern.get("patternStops"))
                       if isinstance(s, dict)]
            if not p_stops:
                findings.append(_finding(
                    "warning", "empty_pattern_stops",
                    "Pattern has no patternStops",
                    line=line_id, operator=operator, pattern=pid,
                ))
                continue

            # THE rule we hit live: every pattern stop must be in lineStops
            for s in p_stops:
                s_id = str(s.get("stopLongID"))
                if s_id and s_id not in line_stop_ids:
                    findings.append(_finding(
                        "error", "pattern_stop_orphan",
                        f"Pattern references stop {s_id} not in parent line's lineStops",
                        line=line_id, operator=operator,
                        pattern=pid, stop=s_id,
                    ))
                if s_id and all_stop_ids and s_id not in all_stop_ids:
                    findings.append(_finding(
                        "error", "pattern_stop_unknown",
                        f"Pattern references stop {s_id} not present in global stops",
                        line=line_id, operator=operator,
                        pattern=pid, stop=s_id,
                    ))
                # Pattern stops also carry a `zones` list
                _zone_refs_unknown(s, line=line_id, operator=operator,
                                   pattern=pid, stop=s_id)

        # Duplicate pattern IDs within the same line
        for pid, n in pattern_ids_seen.items():
            if n > 1:
                findings.append(_finding(
                    "error", "duplicate_pattern",
                    f"Pattern {pid} appears {n} times within the same line",
                    line=line_id, operator=operator, pattern=pid,
                ))

    return findings


# ---------------------------------------------------------------------------
# Rules — commercial offer (lighter — schema + basic refs)
# ---------------------------------------------------------------------------
def lint_commercial_offer(data: dict) -> List[dict]:
    findings: List[dict] = []
    if not isinstance(data, dict):
        return [_finding("error", "json_shape", "Top-level JSON must be an object")]

    # (collection key, singular label, id-field candidates in priority order).
    # Real channels use `channelID`, not `channelLongID` — the old code looked
    # for the wrong field so channel dedup never fired.
    specs = (
        ("titles", "title", ("titleLongID", "id", "longID")),
        ("channels", "channel", ("channelID", "channelLongID", "id")),
        ("products", "product", ("productLongID", "id", "longID")),
    )
    for coll_key, label, id_fields in specs:
        items = data.get(coll_key)
        if items is None:
            continue
        if not isinstance(items, list):
            findings.append(_finding(
                "error", "schema", f"'{coll_key}' must be an array"))
            continue
        ids = []
        for it in items:
            if not isinstance(it, dict):
                continue
            val = next((it.get(f) for f in id_fields if it.get(f) is not None), None)
            if val is not None:
                ids.append(str(val))
        for _id, n in Counter(ids).items():
            if n > 1:
                findings.append(_finding(
                    "error", f"duplicate_{label}_id",
                    f"{label} {_id} appears {n} times",
                    **{label: _id},
                ))
    return findings


# ---------------------------------------------------------------------------
# Rules — technical parameters (minimal)
# ---------------------------------------------------------------------------
def lint_technical_parameters(data: dict) -> List[dict]:
    findings: List[dict] = []
    if not isinstance(data, dict):
        return [_finding("error", "json_shape", "Top-level JSON must be an object")]
    general = data.get("general") or {}
    if "apexMinVersion" not in general:
        findings.append(_finding(
            "warning", "missing_apex_min_version",
            "general.apexMinVersion not set — apex may reject load",
        ))
    return findings


# ---------------------------------------------------------------------------
# Rules — list actions (minimal — count + sanity)
# ---------------------------------------------------------------------------
def lint_list_actions(data: dict) -> List[dict]:
    findings: List[dict] = []
    if not isinstance(data, dict):
        return [_finding("error", "json_shape", "Top-level JSON must be an object")]

    # Real apx_list files carry these sections (each a dict with an `items`
    # list); older/synthetic files may use a flat `actions`/`list` array.
    known_sections = ("blacklistCards", "blacklistSAMs", "greylist",
                      "whitelist", "greenlist")
    total_items = 0
    saw_known = False
    for key in known_sections:
        section = data.get(key)
        if section is None:
            continue
        saw_known = True
        if isinstance(section, dict):
            items = _as_list(section.get("items"))
        elif isinstance(section, list):
            items = section
        else:
            items = []
        total_items += len(items)

    if not saw_known:
        total_items += len(_as_list(data.get("actions") or data.get("list")))

    if total_items == 0:
        findings.append(_finding(
            "warning", "no_actions",
            "Action list has no items (OK for a fresh install, unusual otherwise)",
        ))
    return findings


# ---------------------------------------------------------------------------
# Aggregator
# ---------------------------------------------------------------------------
_LINTERS = {
    "network": lint_network,
    "commercial_offer": lint_commercial_offer,
    "technical_parameters": lint_technical_parameters,
    "list_actions": lint_list_actions,
}


# ---------------------------------------------------------------------------
# Cross-file validation — netw × comm × tech only (list_actions is owned by
# Ms_business_actionlistManager and validated separately, so it's excluded
# from cross-checks even when provided).
# ---------------------------------------------------------------------------
def _safe_float(v) -> Optional[float]:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def lint_cross(
    netw: Optional[dict] = None,
    comm: Optional[dict] = None,
    tech: Optional[dict] = None,
) -> List[dict]:
    """Cross-file checks between network, commercial_offer and technical_parameters.

    All three params are optional — when only two are provided, only the
    relevant subset of rules fires. list_actions is intentionally not part
    of this signature.
    """
    findings: List[dict] = []

    # ── 1. Version-compatibility (minVersion declared in one file vs
    #      fileVersion of the referenced file).
    def _check_min_version(declarer, declarer_field, target, target_label, rule_id):
        if not declarer or not target:
            return
        decl_min = _safe_float(declarer.get("general", {}).get(declarer_field))
        tgt_ver = _safe_float(target.get("general", {}).get("fileVersion"))
        if decl_min is not None and tgt_ver is not None and tgt_ver < decl_min:
            findings.append(_finding(
                "error", rule_id,
                f"{target_label} fileVersion={tgt_ver} is below the required "
                f"minimum {decl_min} declared in the other file's "
                f"general.{declarer_field}",
                required_min=str(decl_min), actual=str(tgt_ver),
            ))

    _check_min_version(comm, "technicalParametersMinVersion", tech,
                       "technical_parameters", "tech_version_too_old_for_comm")
    _check_min_version(comm, "networkTopologyMinVersion", netw,
                       "network", "netw_version_too_old_for_comm")
    _check_min_version(netw, "technicalParametersMinVersion", tech,
                       "technical_parameters", "tech_version_too_old_for_netw")

    # ── 2. Operator references: every operatorLongID seen in netw or comm
    #      must be declared in tech.operators.
    if tech is not None:
        tech_operators = {
            str(o.get("operatorLongID")) for o in (tech.get("operators") or [])
        }

        if netw is not None and tech_operators:
            # Lines
            for line in netw.get("lines", []) or []:
                op = str(line.get("operatorLongID"))
                if op and op != "None" and op not in tech_operators:
                    findings.append(_finding(
                        "error", "netw_line_operator_unknown",
                        f"Line {line.get('lineLongID')} has operatorLongID={op} "
                        "not declared in technical_parameters.operators",
                        line=str(line.get("lineLongID")), operator=op,
                    ))
            # Zones (multi-operator)
            for zone in netw.get("zones", []) or []:
                for op in zone.get("operators", []) or []:
                    if str(op) not in tech_operators:
                        findings.append(_finding(
                            "error", "netw_zone_operator_unknown",
                            f"Zone {zone.get('zoneLongID')} references "
                            f"operator {op} not declared in tech",
                            zone=str(zone.get("zoneLongID")), operator=str(op),
                        ))

        if comm is not None and tech_operators:
            for p in comm.get("products", []) or []:
                for op in p.get("operators", []) or []:
                    op_str = str(op if not isinstance(op, dict)
                                 else (op.get("operatorLongID") or op.get("longID")))
                    if op_str and op_str != "None" and op_str not in tech_operators:
                        findings.append(_finding(
                            "error", "comm_product_operator_unknown",
                            f"Product {p.get('productLongID')} references "
                            f"operator {op_str} not declared in tech",
                            product=str(p.get("productLongID")), operator=op_str,
                        ))

        # ── 3. Card-type references in commercial_offer
        #
        # Real shape of acceptedCards (observed in apx_comm.json May 2026):
        #   "acceptedCards": {
        #     "cards": ["id-cardtype-banking", ...],   ← strings
        #     "cardValidityFlag": false                ← bool, ignore
        #   }
        # Older formats may use a list-of-dicts; handle both defensively.
        tech_card_types = {
            str(c.get("cardTypeID")) for c in (tech.get("cardTypes") or [])
        }
        if comm is not None and tech_card_types:
            for p in comm.get("products", []) or []:
                ac = p.get("acceptedCards")
                card_refs: List[str] = []
                if isinstance(ac, dict):
                    card_refs = [str(c) for c in (ac.get("cards") or [])]
                elif isinstance(ac, list):
                    for c in ac:
                        if isinstance(c, dict) and c.get("cardTypeID"):
                            card_refs.append(str(c["cardTypeID"]))
                        elif isinstance(c, str):
                            card_refs.append(c)
                for cid in card_refs:
                    if cid not in tech_card_types:
                        findings.append(_finding(
                            "error", "comm_card_type_unknown",
                            f"Product {p.get('productLongID')} accepts "
                            f"cardTypeID={cid!r} not declared in tech.cardTypes",
                            product=str(p.get("productLongID")),
                            card_type=cid,
                        ))

    # ── 4. Channel references. A product's operationsAvailability[] entries
    #      list channel ids under `channels` (a LIST); channels are declared
    #      in commercial_offer.channels[].channelID.
    if comm is not None:
        comm_channels = {
            str(ch.get("channelID")) for ch in (comm.get("channels") or [])
            if isinstance(ch, dict) and ch.get("channelID") is not None
        }
        if comm_channels:
            for p in comm.get("products", []) or []:
                if not isinstance(p, dict):
                    continue
                for av in p.get("operationsAvailability", []) or []:
                    if not isinstance(av, dict):
                        continue
                    for chid in _as_list(av.get("channels")):
                        if str(chid) not in comm_channels:
                            findings.append(_finding(
                                "error", "comm_product_channel_unknown",
                                f"Product {p.get('productLongID')} references "
                                f"channelID={chid} not declared in comm.channels",
                                product=str(p.get("productLongID")),
                                channel=str(chid),
                            ))

    # ── 5. Light cross-check between operationPlan and minVersions
    if netw is not None and comm is not None:
        netw_plan = netw.get("general", {}).get("operationPlanID")
        # No fixed rule here, but we can flag absence as a warning since
        # comm products often reference the active operation plan.
        if not netw_plan:
            findings.append(_finding(
                "warning", "netw_no_operation_plan",
                "network has no general.operationPlanID — products that "
                "depend on operation plan may not validate correctly",
            ))

    return findings


def _load_error(p: Path, rule: str, message: str) -> dict:
    return {
        "file": str(p), "file_type": "unknown",
        "summary": {"errors": 1, "warnings": 0},
        "findings": [_finding("error", rule, message)],
    }


def _read_json(p: Path) -> Tuple[Optional[Any], Optional[dict]]:
    """Return (data, error_report). On success error_report is None; on any
    read/parse failure data is None and error_report is a ready lint result."""
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f), None
    except FileNotFoundError:
        return None, _load_error(p, "file_not_found", f"File not found: {p}")
    except UnicodeDecodeError as exc:
        return None, _load_error(p, "invalid_encoding",
                                 f"File is not valid UTF-8: {exc}")
    except json.JSONDecodeError as exc:
        return None, _load_error(
            p, "invalid_json",
            f"JSON parse error: {exc.msg} at line {exc.lineno} col {exc.colno}")
    except (OSError, ValueError, RecursionError, MemoryError) as exc:
        return None, _load_error(p, "read_error", f"Could not read {p}: {exc}")


def lint_file(path: str, file_type: Optional[str] = None,
              _data: Optional[Any] = None) -> dict:
    """Read a JSON, dispatch to the right linter, return aggregated result.

    Pass `_data` to reuse an already-parsed document (lint_files does this to
    avoid parsing the same multi-MB file twice).
    """
    p = Path(path)
    if _data is None:
        data, err = _read_json(p)
        if err is not None:
            return err
    else:
        data = _data

    ft = file_type or detect_file_type(p, data if isinstance(data, dict) else None)
    linter = _LINTERS.get(ft)
    if linter is None:
        return {
            "file": str(p), "file_type": ft,
            "summary": {"errors": 1, "warnings": 0},
            "findings": [_finding(
                "error", "unsupported_file_type",
                f"Could not determine file type for {p.name}",
            )],
        }
    findings = linter(data)
    counts = Counter(f["severity"] for f in findings)
    summary = {
        "errors": counts.get("error", 0),
        "warnings": counts.get("warning", 0),
    }
    if ft == "network" and isinstance(data, dict):
        summary["lines_checked"] = len(_as_list(data.get("lines")))
        summary["stops_checked"] = len(_as_list(data.get("stops")))
    return {
        "file": str(p), "file_type": ft,
        "summary": summary, "findings": findings,
    }


def lint_files(paths: List[str], cross: bool = True) -> dict:
    """Lint multiple files at once. When two or more of (netw, comm, tech)
    are provided AND `cross=True`, also run cross-file checks.

    `list_actions` files are linted individually but never participate in
    the cross-check (that file is owned by Ms_business_actionlistManager
    and validated by its own flow). Each file is read and parsed exactly once.
    """
    individual: List[dict] = []
    loaded: Dict[str, Any] = {}
    for path in paths:
        p = Path(path)
        data, err = _read_json(p)
        if err is not None:
            individual.append(err)
            continue
        report = lint_file(path, _data=data)
        individual.append(report)
        ft = report.get("file_type")
        if ft in ("network", "commercial_offer", "technical_parameters"):
            loaded.setdefault(ft, data)

    cross_report: Optional[dict] = None
    if cross and len(loaded) >= 2:
        cross_findings = lint_cross(
            netw=loaded.get("network"),
            comm=loaded.get("commercial_offer"),
            tech=loaded.get("technical_parameters"),
        )
        counts = Counter(f["severity"] for f in cross_findings)
        cross_report = {
            "scope": "cross_file",
            "files": [
                {"file": r["file"], "file_type": r["file_type"]}
                for r in individual
                if r["file_type"] in
                ("network", "commercial_offer", "technical_parameters")
            ],
            "summary": {
                "errors": counts.get("error", 0),
                "warnings": counts.get("warning", 0),
            },
            "findings": cross_findings,
        }

    return {"individual": individual, "cross": cross_report}


def format_text(report: dict) -> str:
    """Pretty-print a single-file lint report for humans."""
    s = report["summary"]
    head = (
        f"{report['file']}  [{report['file_type']}]  "
        f"- {s.get('errors', 0)} errors, {s.get('warnings', 0)} warnings"
    )
    if "lines_checked" in s:
        head += f"  ({s['lines_checked']} lines / {s['stops_checked']} stops checked)"
    out = [head, ""]
    if not report["findings"]:
        out.append("  no issues found")
        return "\n".join(out)
    from itertools import groupby
    findings_sorted = sorted(
        report["findings"],
        key=lambda f: (f["severity"] != "error", f["rule"]),
    )
    for rule, group in groupby(findings_sorted, key=lambda f: f["rule"]):
        items = list(group)
        sev = items[0]["severity"].upper().ljust(5)
        out.append(f"  [{sev}] {rule}  ({len(items)}x)")
        for f in items[:10]:
            where = f.get("where", {})
            loc = " ".join(f"{k}={v}" for k, v in where.items())
            out.append(f"           {loc}  -- {f['message']}")
        if len(items) > 10:
            out.append(f"           ... and {len(items) - 10} more")
    return "\n".join(out)


def format_text_cross(report: dict) -> str:
    """Pretty-print the cross-file report (the dict produced by lint_files)."""
    out: List[str] = []
    for r in report["individual"]:
        out.append(format_text(r))
        out.append("")
    if report["cross"] is not None:
        c = report["cross"]
        s = c["summary"]
        files = ", ".join(f["file_type"] for f in c["files"])
        out.append(
            f"CROSS-FILE  [{files}]  - {s['errors']} errors, {s['warnings']} warnings"
        )
        out.append("")
        if not c["findings"]:
            out.append("  no cross-file issues found")
        else:
            from itertools import groupby
            findings_sorted = sorted(
                c["findings"],
                key=lambda f: (f["severity"] != "error", f["rule"]),
            )
            for rule, group in groupby(findings_sorted, key=lambda f: f["rule"]):
                items = list(group)
                sev = items[0]["severity"].upper().ljust(5)
                out.append(f"  [{sev}] {rule}  ({len(items)}x)")
                for f in items[:10]:
                    where = f.get("where", {})
                    loc = " ".join(f"{k}={v}" for k, v in where.items())
                    out.append(f"           {loc}  -- {f['message']}")
                if len(items) > 10:
                    out.append(f"           ... and {len(items) - 10} more")
    return "\n".join(out)
