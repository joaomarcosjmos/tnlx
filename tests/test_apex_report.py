"""Tests for the apex_lint HTML report (apex_report)."""

from __future__ import annotations

from tnlx import apex_report


def _report_with_error() -> dict:
    return {
        "file": "apx_netw.json", "file_type": "network",
        "summary": {"errors": 1, "warnings": 1,
                    "lines_checked": 10, "stops_checked": 5},
        "findings": [
            {"severity": "error", "rule": "pattern_stop_orphan",
             "message": "Pattern references stop 999 not in parent line's lineStops",
             "where": {"line": "1", "operator": "1",
                       "pattern": "1_0_1", "stop": "999"}},
            {"severity": "warning", "rule": "empty_line_stops",
             "message": "Line has no stops in lineStops",
             "where": {"line": "2", "operator": "1"}},
        ],
    }


def _clean_report() -> dict:
    return {"file": "ok.json", "file_type": "network",
            "summary": {"errors": 0, "warnings": 0}, "findings": []}


class TestSummarizeCounts:
    def test_counts_errors_and_warnings(self):
        errors, warnings = apex_report.summarize_counts([_report_with_error()], None)
        assert errors == 1
        assert warnings == 1

    def test_counts_include_cross(self):
        cross = {"summary": {"errors": 2, "warnings": 0}, "findings": [], "files": []}
        errors, warnings = apex_report.summarize_counts([_report_with_error()], cross)
        assert errors == 3
        assert warnings == 1


class TestOpenRequested:
    def test_flag_wins(self):
        assert apex_report.open_requested(True, None) is True

    def test_env_truthy_variants(self):
        for v in ("1", "true", "TRUE", "yes", "on"):
            assert apex_report.open_requested(False, v) is True

    def test_env_falsy(self):
        for v in (None, "", "0", "no", "off", "nope"):
            assert apex_report.open_requested(False, v) is False


class TestRenderHtml:
    def test_is_self_contained(self):
        html = apex_report.render_html([_report_with_error()], None)
        assert html.lstrip().lower().startswith("<!doctype html>")
        assert "<style" in html
        assert 'src="http' not in html   # no external scripts
        assert 'href="http' not in html  # no external stylesheets
        assert "@import" not in html

    def test_contains_findings_and_counts(self):
        html = apex_report.render_html([_report_with_error()], None)
        assert "pattern_stop_orphan" in html
        assert "apx_netw.json" in html
        assert "999" in html  # the where detail rendered

    def test_includes_remediation_for_each_rule(self):
        html = apex_report.render_html([_report_with_error()], None)
        assert apex_report.REMEDIATIONS["pattern_stop_orphan"][:24] in html
        assert apex_report.REMEDIATIONS["empty_line_stops"][:24] in html

    def test_escapes_html_in_messages(self):
        rpt = {"file": "x.json", "file_type": "network",
               "summary": {"errors": 1, "warnings": 0},
               "findings": [{"severity": "error", "rule": "schema",
                             "message": "bad <script>alert(1)</script>",
                             "where": {"k": "<b>"}}]}
        html = apex_report.render_html([rpt], None)
        assert "<script>alert(1)</script>" not in html
        assert "&lt;script&gt;" in html

    def test_cross_section_rendered(self):
        cross = {"summary": {"errors": 1, "warnings": 0},
                 "findings": [{"severity": "error",
                               "rule": "comm_card_type_unknown",
                               "message": "card ghost", "where": {"product": "P1"}}],
                 "files": []}
        html = apex_report.render_html([_report_with_error()], cross)
        assert "comm_card_type_unknown" in html


class TestEmitReport:
    def test_writes_file_and_opens_when_errors(self, tmp_path):
        calls = []
        out = apex_report.emit_report(
            [_report_with_error()], None, path=str(tmp_path / "r.html"),
            open_browser=True, opener=calls.append)
        assert out["opened"] is True
        assert out["errors"] == 1
        assert (tmp_path / "r.html").exists()
        assert len(calls) == 1
        assert "r.html" in calls[0]

    def test_does_not_open_when_no_errors(self, tmp_path):
        calls = []
        out = apex_report.emit_report(
            [_clean_report()], None, path=str(tmp_path / "r.html"),
            open_browser=True, opener=calls.append)
        assert out["opened"] is False
        assert calls == []
        assert (tmp_path / "r.html").exists()  # report still written

    def test_no_open_when_flag_off(self, tmp_path):
        calls = []
        out = apex_report.emit_report(
            [_report_with_error()], None, path=str(tmp_path / "r.html"),
            open_browser=False, opener=calls.append)
        assert out["opened"] is False
        assert calls == []

    def test_temp_path_when_no_path_given(self, tmp_path):
        out = apex_report.emit_report(
            [_clean_report()], None, open_browser=False, opener=lambda _u: None)
        from pathlib import Path
        p = Path(out["path"])
        assert p.exists()
        assert p.suffix == ".html"
        p.unlink()
