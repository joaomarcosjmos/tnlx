"""Tests for the apex_lint static validator."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tnlx import apex_lint


def _write(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# detect_file_type
# ---------------------------------------------------------------------------
class TestDetectFileType:
    def test_by_filename_network(self, tmp_path):
        p = tmp_path / "apx_netw_23.json"
        p.write_text("{}")
        assert apex_lint.detect_file_type(p) == "network"

    def test_by_filename_topology_keyword(self, tmp_path):
        p = tmp_path / "apx-network_topology-20260526.json"
        p.write_text("{}")
        assert apex_lint.detect_file_type(p) == "network"

    def test_by_filename_commercial(self, tmp_path):
        p = tmp_path / "apx_comm_23.json"
        p.write_text("{}")
        assert apex_lint.detect_file_type(p) == "commercial_offer"

    def test_by_filename_tech(self, tmp_path):
        p = tmp_path / "apx_tech_23.json"
        p.write_text("{}")
        assert apex_lint.detect_file_type(p) == "technical_parameters"

    def test_by_filename_list(self, tmp_path):
        p = tmp_path / "apx_list_23.json"
        p.write_text("{}")
        assert apex_lint.detect_file_type(p) == "list_actions"

    def test_by_content_fallback(self, tmp_path):
        p = tmp_path / "unknown.json"
        data = {"lines": [], "stops": []}
        assert apex_lint.detect_file_type(p, data) == "network"


# ---------------------------------------------------------------------------
# Network — the core rules
# ---------------------------------------------------------------------------
class TestNetworkPatternStopOrphan:
    """The exact bug we hit in May 2026."""

    def test_detects_pattern_with_orphan_stop(self):
        data = {
            "lines": [{
                "lineLongID": "4461", "operatorLongID": "44", "lineName": "Test",
                "lineStops": [{"stopLongID": "100"}, {"stopLongID": "200"}],
                "patterns": [{
                    "patternLongID": "4461_0_1",
                    "patternStops": [{"stopLongID": "100"}, {"stopLongID": "999"}],
                }],
            }],
            "stops": [{"stopLongID": "100"}, {"stopLongID": "200"}, {"stopLongID": "999"}],
        }
        findings = apex_lint.lint_network(data)
        orphan = [f for f in findings if f["rule"] == "pattern_stop_orphan"]
        assert len(orphan) == 1
        assert orphan[0]["where"]["stop"] == "999"
        assert orphan[0]["where"]["line"] == "4461"
        assert orphan[0]["where"]["pattern"] == "4461_0_1"

    def test_no_orphan_when_pattern_stops_subset_of_line_stops(self):
        data = {
            "lines": [{
                "lineLongID": "1", "operatorLongID": "1", "lineName": "OK",
                "lineStops": [{"stopLongID": "A"}, {"stopLongID": "B"}, {"stopLongID": "C"}],
                "patterns": [{
                    "patternLongID": "1_0_1",
                    "patternStops": [{"stopLongID": "A"}, {"stopLongID": "B"}],
                }],
            }],
            "stops": [{"stopLongID": "A"}, {"stopLongID": "B"}, {"stopLongID": "C"}],
        }
        findings = apex_lint.lint_network(data)
        assert not any(f["rule"] == "pattern_stop_orphan" for f in findings)


class TestNetworkOtherRules:
    def test_unknown_stop_reference(self):
        data = {
            "lines": [{
                "lineLongID": "1", "operatorLongID": "1", "lineName": "X",
                "lineStops": [{"stopLongID": "999"}],  # not in stops
                "patterns": [],
            }],
            "stops": [{"stopLongID": "100"}],
        }
        findings = apex_lint.lint_network(data)
        assert any(f["rule"] == "line_stop_unknown" for f in findings)

    def test_duplicate_stop_id(self):
        data = {
            "lines": [],
            "stops": [{"stopLongID": "100"}, {"stopLongID": "100"}],
        }
        findings = apex_lint.lint_network(data)
        assert any(f["rule"] == "duplicate_stop_id" for f in findings)

    def test_duplicate_line(self):
        data = {
            "lines": [
                {"lineLongID": "1", "operatorLongID": "1", "lineName": "A",
                 "lineStops": [], "patterns": []},
                {"lineLongID": "1", "operatorLongID": "1", "lineName": "A duplicate",
                 "lineStops": [], "patterns": []},
            ],
            "stops": [],
        }
        findings = apex_lint.lint_network(data)
        assert any(f["rule"] == "duplicate_line" for f in findings)

    def test_duplicate_pattern_within_line(self):
        data = {
            "lines": [{
                "lineLongID": "1", "operatorLongID": "1", "lineName": "X",
                "lineStops": [{"stopLongID": "A"}],
                "patterns": [
                    {"patternLongID": "1_0_1", "patternStops": [{"stopLongID": "A"}]},
                    {"patternLongID": "1_0_1", "patternStops": [{"stopLongID": "A"}]},
                ],
            }],
            "stops": [{"stopLongID": "A"}],
        }
        findings = apex_lint.lint_network(data)
        assert any(f["rule"] == "duplicate_pattern" for f in findings)

    def test_empty_line_stops_is_warning(self):
        data = {
            "lines": [{
                "lineLongID": "1", "operatorLongID": "1", "lineName": "X",
                "lineStops": [], "patterns": [],
            }],
            "stops": [],
        }
        findings = apex_lint.lint_network(data)
        assert any(f["rule"] == "empty_line_stops" and f["severity"] == "warning"
                   for f in findings)


# ---------------------------------------------------------------------------
# Other file types — minimal sanity
# ---------------------------------------------------------------------------
class TestOtherFileTypes:
    def test_commercial_duplicate_title(self):
        data = {"titles": [
            {"titleLongID": "A"}, {"titleLongID": "A"}, {"titleLongID": "B"},
        ]}
        findings = apex_lint.lint_commercial_offer(data)
        assert any(f["rule"] == "duplicate_title_id" for f in findings)

    def test_technical_missing_apex_min_version(self):
        data = {"general": {"fileVersion": 1}}
        findings = apex_lint.lint_technical_parameters(data)
        assert any(f["rule"] == "missing_apex_min_version" for f in findings)

    def test_list_actions_empty_is_warning(self):
        findings = apex_lint.lint_list_actions({"actions": []})
        assert any(f["rule"] == "no_actions" and f["severity"] == "warning"
                   for f in findings)


# ---------------------------------------------------------------------------
# lint_file end-to-end + format_text
# ---------------------------------------------------------------------------
class TestLintFileEndToEnd:
    def test_clean_network_no_findings(self, tmp_path):
        p = _write(tmp_path / "apx_netw_test.json", {
            "lines": [{
                "lineLongID": "1", "operatorLongID": "1", "lineName": "ok",
                "lineStops": [{"stopLongID": "A"}],
                "patterns": [{"patternLongID": "1_0_1",
                              "patternStops": [{"stopLongID": "A"}]}],
            }],
            "stops": [{"stopLongID": "A"}],
        })
        report = apex_lint.lint_file(str(p))
        assert report["file_type"] == "network"
        assert report["summary"]["errors"] == 0
        assert report["findings"] == []

    def test_dirty_network_finds_orphan(self, tmp_path):
        p = _write(tmp_path / "apx_netw_test.json", {
            "lines": [{
                "lineLongID": "4461", "operatorLongID": "44", "lineName": "X",
                "lineStops": [{"stopLongID": "A"}],
                "patterns": [{"patternLongID": "4461_0_2",
                              "patternStops": [
                                  {"stopLongID": "A"},
                                  {"stopLongID": "160574"},  # orphan
                              ]}],
            }],
            "stops": [{"stopLongID": "A"}, {"stopLongID": "160574"}],
        })
        report = apex_lint.lint_file(str(p))
        assert report["summary"]["errors"] >= 1
        orphans = [f for f in report["findings"] if f["rule"] == "pattern_stop_orphan"]
        assert orphans
        assert orphans[0]["where"]["stop"] == "160574"

    def test_invalid_json_reports_parse_error(self, tmp_path):
        p = tmp_path / "broken.json"
        p.write_text("{not json", encoding="utf-8")
        report = apex_lint.lint_file(str(p))
        assert report["summary"]["errors"] == 1
        assert report["findings"][0]["rule"] == "invalid_json"

    def test_missing_file(self):
        report = apex_lint.lint_file("/nonexistent/x.json")
        assert report["findings"][0]["rule"] == "file_not_found"


class TestCrossFile:
    """Cross-file validation between network, commercial_offer and
    technical_parameters. list_actions is intentionally not part of this."""

    def _tech(self, operators=None, card_types=None, file_version=10):
        return {
            "general": {"fileVersion": file_version, "apexMinVersion": "2.0.0"},
            "operators": [{"operatorLongID": o} for o in (operators or ["23", "44"])],
            "cardTypes": [{"cardTypeID": c} for c in (card_types or ["CT1", "CT2"])],
        }

    def _netw(self, operators=None, tech_min=5, file_version=10):
        return {
            "general": {"fileVersion": file_version,
                        "technicalParametersMinVersion": tech_min,
                        "operationPlanID": "master_plan"},
            "lines": [{"lineLongID": str(i), "operatorLongID": op,
                       "lineName": f"L{i}", "lineStops": [], "patterns": []}
                      for i, op in enumerate(operators or ["44"], start=1)],
            "stops": [],
            "zones": [],
        }

    def _comm(self, operators=None, card_types=None, channels=None,
              tech_min=5, netw_min=5, file_version=10):
        return {
            "general": {"fileVersion": file_version,
                        "technicalParametersMinVersion": tech_min,
                        "networkTopologyMinVersion": netw_min},
            "channels": [{"channelID": c} for c in (channels or ["id-channel-pos"])],
            "products": [{
                "productLongID": "P1",
                "operators": operators or ["44"],
                "acceptedCards": [{"cardTypeID": c} for c in (card_types or ["CT1"])],
                "operationsAvailability": [{"channelID": "id-channel-pos"}],
            }],
        }

    def test_netw_line_operator_must_exist_in_tech(self):
        findings = apex_lint.lint_cross(
            netw=self._netw(operators=["99"]),  # 99 not in tech
            tech=self._tech(operators=["23", "44"]),
        )
        rules = [f["rule"] for f in findings]
        assert "netw_line_operator_unknown" in rules

    def test_comm_product_operator_must_exist_in_tech(self):
        findings = apex_lint.lint_cross(
            comm=self._comm(operators=["99"]),  # 99 not in tech
            tech=self._tech(operators=["23", "44"]),
        )
        assert any(f["rule"] == "comm_product_operator_unknown" for f in findings)

    def test_comm_card_type_must_exist_in_tech(self):
        findings = apex_lint.lint_cross(
            comm=self._comm(card_types=["CT_GHOST"]),
            tech=self._tech(card_types=["CT1", "CT2"]),
        )
        assert any(f["rule"] == "comm_card_type_unknown" for f in findings)

    def test_tech_version_too_old_for_comm(self):
        findings = apex_lint.lint_cross(
            comm=self._comm(tech_min=20),
            tech=self._tech(file_version=5),
        )
        assert any(f["rule"] == "tech_version_too_old_for_comm" for f in findings)

    def test_netw_version_too_old_for_comm(self):
        findings = apex_lint.lint_cross(
            comm=self._comm(netw_min=20),
            netw=self._netw(file_version=5),
        )
        assert any(f["rule"] == "netw_version_too_old_for_comm" for f in findings)

    def test_clean_files_produce_no_findings(self):
        findings = apex_lint.lint_cross(
            netw=self._netw(operators=["44"]),
            comm=self._comm(operators=["44"], card_types=["CT1"]),
            tech=self._tech(operators=["23", "44"], card_types=["CT1"]),
        )
        # Only the warning about no_operation_plan is possible, and we set it
        errors = [f for f in findings if f["severity"] == "error"]
        assert errors == []

    def test_list_actions_not_part_of_cross_check(self, tmp_path):
        """Even if a list_actions file is passed alongside, it must not be
        loaded into the cross-check inputs (only netw/comm/tech are)."""
        netw_p = _write(tmp_path / "apx_netw.json", self._netw())
        list_p = _write(tmp_path / "apx_list.json", {"actions": []})

        bundle = apex_lint.lint_files([str(netw_p), str(list_p)])
        # Individual reports for both
        types = [r["file_type"] for r in bundle["individual"]]
        assert "network" in types
        assert "list_actions" in types
        # Cross-file report (if any) only mentions netw — never list_actions
        if bundle["cross"]:
            cross_types = {f["file_type"] for f in bundle["cross"]["files"]}
            assert "list_actions" not in cross_types


class TestLintFilesBundle:
    def test_bundle_runs_individual_lint_per_file(self, tmp_path):
        a = _write(tmp_path / "apx_netw.json", {"lines": [], "stops": []})
        b = _write(tmp_path / "apx_tech.json", {"general": {"fileVersion": 1}})
        bundle = apex_lint.lint_files([str(a), str(b)])
        assert len(bundle["individual"]) == 2
        assert bundle["individual"][0]["file_type"] == "network"
        assert bundle["individual"][1]["file_type"] == "technical_parameters"

    def test_no_cross_when_single_file(self, tmp_path):
        a = _write(tmp_path / "apx_netw.json", {"lines": [], "stops": []})
        bundle = apex_lint.lint_files([str(a)])
        assert bundle["cross"] is None


class TestFormatText:
    def test_clean_report_renders(self, tmp_path):
        p = _write(tmp_path / "apx_netw_ok.json", {"lines": [], "stops": []})
        # Has 2 errors (no_lines, no_stops); format should not crash
        out = apex_lint.format_text(apex_lint.lint_file(str(p)))
        assert "errors" in out.lower()
        assert "apx_netw_ok.json" in out

    def test_finding_groups_by_rule(self, tmp_path):
        p = _write(tmp_path / "apx_netw_dirty.json", {
            "lines": [
                {"lineLongID": "1", "operatorLongID": "1", "lineName": "x",
                 "lineStops": [{"stopLongID": "A"}],
                 "patterns": [{"patternLongID": "1_0_1",
                               "patternStops": [{"stopLongID": "ORPHAN"}]}]},
                {"lineLongID": "2", "operatorLongID": "1", "lineName": "y",
                 "lineStops": [{"stopLongID": "B"}],
                 "patterns": [{"patternLongID": "2_0_1",
                               "patternStops": [{"stopLongID": "ORPHAN2"}]}]},
            ],
            "stops": [{"stopLongID": "A"}, {"stopLongID": "B"},
                      {"stopLongID": "ORPHAN"}, {"stopLongID": "ORPHAN2"}],
        })
        report = apex_lint.lint_file(str(p))
        out = apex_lint.format_text(report)
        # Two orphans grouped under one rule heading
        assert out.count("pattern_stop_orphan") == 1  # the rule header line
        assert "(2x)" in out


# ---------------------------------------------------------------------------
# Real-shape rules — validated against the actual apex files (May 2026):
#   stops[].zones and patternStops[].zones are LISTS of zone ids;
#   operationsAvailability[].channels is a LIST of channel ids;
#   list files use blacklistCards/blacklistSAMs/greylist/whitelist/greenlist.
# Field-name mismatches had silently disabled three rules.
# ---------------------------------------------------------------------------
class TestRealShapeZones:
    def test_stop_zone_unknown_detected(self):
        data = {
            "zones": [{"zoneLongID": "Z1"}],
            "stops": [{"stopLongID": "S1", "zones": ["Z1", "Z_GHOST"]}],
            "lines": [],
        }
        ghost = [f for f in apex_lint.lint_network(data)
                 if f["rule"] == "stop_zone_unknown"]
        assert ghost and ghost[0]["where"]["zone"] == "Z_GHOST"

    def test_stop_zone_ok_when_all_present(self):
        data = {
            "zones": [{"zoneLongID": "Z1"}, {"zoneLongID": "Z2"}],
            "stops": [{"stopLongID": "S1", "zones": ["Z1", "Z2"]}],
            "lines": [],
        }
        assert not any(f["rule"] == "stop_zone_unknown"
                       for f in apex_lint.lint_network(data))

    def test_pattern_stop_zone_unknown_detected(self):
        data = {
            "zones": [{"zoneLongID": "Z1"}],
            "stops": [{"stopLongID": "S1", "zones": ["Z1"]}],
            "lines": [{
                "lineLongID": "1", "operatorLongID": "1", "lineName": "x",
                "lineStops": [{"stopLongID": "S1"}],
                "patterns": [{"patternLongID": "1_0_1", "patternStops": [
                    {"stopLongID": "S1", "zones": ["Z_GHOST"]}]}],
            }],
        }
        assert any(f["rule"] == "stop_zone_unknown"
                   and f["where"]["zone"] == "Z_GHOST"
                   for f in apex_lint.lint_network(data))

    def test_no_zone_check_without_zone_catalog(self):
        data = {"zones": [], "stops": [{"stopLongID": "S1", "zones": ["Zx"]}],
                "lines": []}
        assert not any(f["rule"] == "stop_zone_unknown"
                       for f in apex_lint.lint_network(data))


class TestRealShapeChannels:
    def test_product_channel_unknown_detected(self):
        comm = {
            "channels": [{"channelID": "c1"}],
            "products": [{"productLongID": "P1", "operationsAvailability": [
                {"operations": [1], "channels": ["c1", "c-ghost"]}]}],
        }
        assert any(f["rule"] == "comm_product_channel_unknown"
                   and f["where"]["channel"] == "c-ghost"
                   for f in apex_lint.lint_cross(comm=comm))

    def test_product_channel_ok(self):
        comm = {
            "channels": [{"channelID": "c1"}, {"channelID": "c2"}],
            "products": [{"productLongID": "P1", "operationsAvailability": [
                {"channels": ["c1", "c2"]}]}],
        }
        assert not any(f["rule"] == "comm_product_channel_unknown"
                       for f in apex_lint.lint_cross(comm=comm))

    def test_duplicate_channel_id_detected(self):
        data = {"channels": [{"channelID": "c1"}, {"channelID": "c1"}]}
        assert any(f["rule"] == "duplicate_channel_id"
                   for f in apex_lint.lint_commercial_offer(data))


class TestRealShapeListActions:
    def test_real_list_not_flagged_when_has_items(self):
        data = {"formatVersion": 2,
                "whitelist": {"items": [{"whitelistItemID": "w1"}]},
                "blacklistCards": {"items": []}}
        assert not any(f["rule"] == "no_actions"
                       for f in apex_lint.lint_list_actions(data))

    def test_real_list_all_empty_is_warning(self):
        data = {"whitelist": {"items": []}, "greenlist": {"items": []}}
        assert any(f["rule"] == "no_actions"
                   for f in apex_lint.lint_list_actions(data))

    def test_legacy_actions_shape_still_supported(self):
        assert any(f["rule"] == "no_actions"
                   for f in apex_lint.lint_list_actions({"actions": []}))


class TestApexLintRobustness:
    def test_duplicate_stop_id_ignores_missing_ids(self):
        data = {"lines": [], "stops": [{"stopName": "a"}, {"stopName": "b"}]}
        assert not any(f["rule"] == "duplicate_stop_id"
                       for f in apex_lint.lint_network(data))

    def test_scalar_stops_do_not_crash(self):
        findings = apex_lint.lint_network({"lines": [], "stops": ["x", 123]})
        assert any(f["severity"] == "error" for f in findings)

    def test_scalar_lines_do_not_crash(self):
        findings = apex_lint.lint_network({"lines": ["x"], "stops": []})
        assert any(f["severity"] == "error" for f in findings)

    def test_non_utf8_file_reported_not_raised(self, tmp_path):
        p = tmp_path / "apx_netw_bad.json"
        p.write_bytes(b'{"stops": ["\xe9 bad"]}')
        report = apex_lint.lint_file(str(p))
        assert report["summary"]["errors"] >= 1
        assert report["findings"][0]["rule"] in ("invalid_encoding", "invalid_json")

    def test_directory_path_reported_not_raised(self, tmp_path):
        report = apex_lint.lint_file(str(tmp_path))
        assert report["summary"]["errors"] >= 1
