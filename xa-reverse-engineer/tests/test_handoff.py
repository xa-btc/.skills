"""Authored-fixture regression checks for independent handoff coverage."""
from copy import deepcopy
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import handoff
import xa_re as core


class HandoffTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="xa-handoff-test-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "source"
        self.source.mkdir()
        (self.source / "fixture.txt").write_text("Authored source fixture", encoding="utf-8")
        self.case = core.init_case(self.source, "Inspect an authored fixture", self.root / "reviews")
        evidence = self.case / "work/evidence.txt"
        evidence.write_text("Authored dataflow evidence", encoding="utf-8")
        row = {"id": "E-fixture", "kind": "authored-static", "label": "Authored evidence", "path": "work/evidence.txt", "sha256": core.sha256_file(evidence), "artifact_ids": [], "tool": "fixture", "tool_version": "1", "created_utc": "2026-10-25T00:00:00Z", "scope": "Authored fixture only", "status": "captured"}
        core.write_json(self.case / "index/evidence.json", [row])
        findings = [{"id": "F-telemetry", "category": "telemetry", "title": "Telemetry present", "summary": "Authored test dataflow", "status": "observed", "evidence_ids": ["E-fixture"], "artifact_ids": [], "confidence": "high", "sensitivity": "public"}, {"id": "F-limit", "category": "general", "title": "Native behavior unresolved", "summary": "A bounded coverage limit", "status": "unresolved", "evidence_ids": [], "artifact_ids": [], "confidence": "unknown", "sensitivity": "public"}]
        core.write_json(self.case / "index/findings.json", findings)
        core.set_status(self.case, "partial", ["Native behavior remains unresolved"])
        (self.case / "Review.md").write_text("# Authored report\n\nTelemetry is present in the authored dataflow. Native behavior remains unresolved.\n", encoding="utf-8")
        (self.case / "viewer.html").write_text("<!doctype html><p>Authored viewer</p>", encoding="utf-8")
        self.deliverables = ["Summary.md", "Review.md", "viewer.html"]
        handoff.prepare(self.case, self.deliverables, "author")
        self.package = core.read_json(self.case / handoff.PACKAGE_PATH)
        self.digest = core.sha256_file(self.case / handoff.PACKAGE_PATH)
        common = {"package_sha256": self.digest, "verdict": "pass", "reviewed_finding_ids": ["F-telemetry", "F-limit"], "evidence_ids": ["E-fixture"], "coverage_notes": "Checked authored dataflow and declared native coverage limit.", "issues": [], "critical_finding_ids": ["F-telemetry"]}
        self.evidence_review = dict(deepcopy(common), role="evidence", reviewer_id="checker-a")
        self.report_review = dict(deepcopy(common), role="report", reviewer_id="checker-b", summary_coverage=[{"finding_id": "F-telemetry", "deliverable": "Summary.md", "excerpt": "Authored test dataflow"}, {"finding_id": "F-telemetry", "deliverable": "Review.md", "excerpt": "Telemetry is present in the authored dataflow."}])

    def reviews(self, first=None, second=None):
        paths = [self.case / "work/checker-a.json", self.case / "work/checker-b.json"]
        core.write_json(paths[0], self.evidence_review if first is None else first)
        core.write_json(paths[1], self.report_review if second is None else second)
        return paths

    def rejected(self, pattern, first=None, second=None):
        with self.assertRaisesRegex(core.CaseError, pattern):
            handoff.check(self.case, self.reviews(first, second))

    def test_two_reviewers_pass_for_a_partial_case(self):
        result = handoff.check(self.case, self.reviews())
        self.assertTrue(result["valid"])
        self.assertEqual(result["case_status"], "partial")
        self.assertEqual(result["source_status"], "matches")
        self.assertEqual(result["critical_finding_count"], 1)

    def test_missing_reviewer_rejected(self):
        with self.assertRaisesRegex(core.CaseError, "Exactly two"):
            handoff.check(self.case, self.reviews()[:1])

    def test_same_identity_or_author_rejected(self):
        for identity, pattern in [("CHECKER-A", "separate identities"), (" AUTHOR ", "author cannot")]:
            with self.subTest(identity=identity):
                second = dict(self.report_review, reviewer_id=identity)
                self.rejected(pattern, second=second)

    def test_duplicate_roles_rejected(self):
        second = dict(self.report_review, role="evidence")
        self.rejected("Both evidence and report", second=second)

    def test_report_change_invalidates_both_reviews(self):
        (self.case / "Review.md").write_text("Changed authored report", encoding="utf-8")
        self.rejected("stale or incomplete: files")

    def test_index_change_invalidates_package(self):
        findings = core.read_json(self.case / "index/findings.json")
        findings[0]["summary"] = "Changed authored conclusion"
        core.write_json(self.case / "index/findings.json", findings)
        self.rejected("stale or incomplete: files")

    def test_new_index_cannot_escape_snapshot(self):
        core.write_json(self.case / "index/new-index.json", {"authored": True})
        self.rejected("stale or incomplete: index_paths")

    def test_evidence_bytes_changed_rejected(self):
        (self.case / "work/evidence.txt").write_text("Changed evidence", encoding="utf-8")
        self.rejected("integrity/source validation failed")

    def test_source_change_rejected(self):
        (self.source / "fixture.txt").write_text("Changed original input", encoding="utf-8")
        self.rejected("integrity/source validation failed")

    def test_wrong_package_hash_rejected(self):
        self.rejected("different package", first=dict(self.evidence_review, package_sha256="0" * 64))

    def test_missing_finding_coverage_rejected(self):
        self.rejected("every indexed finding", first=dict(self.evidence_review, reviewed_finding_ids=["F-telemetry"]))

    def test_critical_floor_cannot_be_omitted(self):
        self.rejected("required floor", first=dict(self.evidence_review, critical_finding_ids=[]))

    def test_reviewers_must_reconcile_additional_critical_nomination(self):
        first = dict(self.evidence_review, critical_finding_ids=["F-telemetry", "F-limit"])
        self.rejected("critical-finding nominations", first=first)

    def test_unresolved_high_or_explicit_blocker_rejected(self):
        for severity, blocking in [("critical", False), ("high", False), ("medium", True)]:
            with self.subTest(severity=severity):
                issue = {"id": "I-1", "severity": severity, "status": "open", "blocking": blocking, "detail": "Authored unresolved report defect"}
                self.rejected("unresolved blocking", first=dict(self.evidence_review, issues=[issue]))

    def test_resolved_issue_and_explicit_low_limit_can_pass(self):
        issue = {"id": "I-1", "severity": "high", "status": "resolved", "detail": "Authored defect corrected before this snapshot"}
        low = {"id": "I-2", "severity": "low", "status": "accepted-limit", "detail": "Authored presentation limit"}
        self.assertTrue(handoff.check(self.case, self.reviews(first=dict(self.evidence_review, issues=[issue, low])))["valid"])

    def test_evidence_reviewer_must_check_critical_references(self):
        self.rejected("examined-evidence", first=dict(self.evidence_review, evidence_ids=[]))

    def test_false_excerpt_rejected_without_exposing_text(self):
        second = deepcopy(self.report_review)
        second["summary_coverage"][0]["excerpt"] = "synthetic-secret-do-not-print"
        with self.assertRaisesRegex(core.CaseError, "excerpt is absent") as caught:
            handoff.check(self.case, self.reviews(second=second))
        self.assertNotIn("synthetic-secret", str(caught.exception))

    def test_missing_summary_surface_rejected(self):
        second = deepcopy(self.report_review)
        second["summary_coverage"].pop()
        self.rejected("omits a critical finding", second=second)

    def test_unknown_evidence_and_duplicate_finding_ids_rejected(self):
        self.rejected("evidence references", first=dict(self.evidence_review, evidence_ids=["E-unknown"]))
        self.rejected("duplicate reviewed findings", first=dict(self.evidence_review, reviewed_finding_ids=["F-limit", "F-telemetry", "F-limit"]))

    def test_package_requires_summary_and_viewer_and_confines_paths(self):
        for selection in [["Summary.md"], ["viewer.html"], ["Summary.md", "viewer.html", "../outside.md"]]:
            with self.subTest(selection=selection), self.assertRaises(core.CaseError):
                handoff.prepare(self.case, selection, "author", replace=True)

    def test_existing_package_requires_explicit_replace_and_is_archived(self):
        with self.assertRaisesRegex(core.CaseError, "package exists"):
            handoff.prepare(self.case, self.deliverables, "author")
        (self.case / "Review.md").write_text("New authored report", encoding="utf-8")
        result = handoff.prepare(self.case, self.deliverables, "author", replace=True)
        self.assertNotEqual(result["package_sha256"], self.digest)
        archive = self.case / ("work/delivery-review/package-" + self.digest + ".json")
        self.assertEqual(core.sha256_file(archive), self.digest)
        self.rejected("different package")

    def test_ancillary_deliverable_is_hashed_without_full_summary_cross_product(self):
        (self.case / "exports/Coverage.md").write_text("# Coverage\n\nAuthored limits only.\n", encoding="utf-8")
        selected = [*self.deliverables, "exports/Coverage.md"]
        handoff.prepare(self.case, selected, "author", replace=True)
        package = core.read_json(self.case / handoff.PACKAGE_PATH)
        self.assertEqual(package["summary_surfaces"], ["Review.md", "Summary.md"])
        self.assertIn("exports/Coverage.md", package["files"])
        digest = core.sha256_file(self.case / handoff.PACKAGE_PATH)
        self.evidence_review["package_sha256"] = digest
        self.report_review["package_sha256"] = digest
        self.assertTrue(handoff.check(self.case, self.reviews())["valid"])
        (self.case / "exports/Coverage.md").write_text("Changed coverage", encoding="utf-8")
        self.rejected("stale or incomplete: files")

    def test_explicit_summary_surfaces_require_selected_markdown_and_summary(self):
        for surfaces in [["Review.md"], ["Summary.md", "viewer.html"], ["Summary.md", "exports/NotSelected.md"]]:
            with self.subTest(surfaces=surfaces), self.assertRaisesRegex(core.CaseError, "Summary surfaces"):
                handoff.prepare(self.case, self.deliverables, "author", replace=True, summary_surfaces=surfaces)
        handoff.prepare(self.case, self.deliverables, "author", replace=True, summary_surfaces=["Summary.md"])
        package = core.read_json(self.case / handoff.PACKAGE_PATH)
        self.assertEqual(package["summary_surfaces"], ["Summary.md"])

    def test_cli_does_not_echo_malformed_review_keys(self):
        paths = self.reviews()
        paths[0].write_text('{"synthetic-secret-key":1,"synthetic-secret-key":2}', encoding="utf-8")
        stderr = StringIO()
        with redirect_stderr(stderr):
            code = handoff.main(["check", "--case", str(self.case), "--review", str(paths[0]), "--review", str(paths[1])])
        self.assertEqual(code, 2)
        self.assertNotIn("synthetic-secret", stderr.getvalue())
        self.assertFalse(json.loads(stderr.getvalue())["valid"])

    def test_case_relative_reviews_work_from_unrelated_current_directory(self):
        self.reviews()
        elsewhere = self.root / "unrelated-working-directory"
        elsewhere.mkdir()
        original = Path.cwd()
        try:
            os.chdir(elsewhere)
            result = handoff.check(self.case, [Path("work/checker-a.json"), Path("work/checker-b.json")])
        finally:
            os.chdir(original)
        self.assertTrue(result["valid"])

    def test_relative_review_traversal_is_refused(self):
        paths = self.reviews()
        with self.assertRaises(core.CaseError):
            handoff.check(self.case, [Path("../outside.json"), paths[1]])

    def test_package_explains_exact_review_keys(self):
        requirements = self.package["review_requirements"]
        self.assertEqual(set(requirements["common_required_fields"]), set(self.evidence_review))
        self.assertEqual(set(requirements["summary_coverage_fields"]), set(self.report_review["summary_coverage"][0]))
        self.assertEqual(set(requirements["report_only_required_fields"]), {"summary_coverage"})


if __name__ == "__main__":
    unittest.main()
