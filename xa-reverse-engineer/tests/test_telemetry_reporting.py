"""Prevent empty capture indexes from hiding established source findings."""
from pathlib import Path
import json
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import xa_re as core
import viewer
import telemetry


class TelemetryReportingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        source = root/'source'
        source.mkdir()
        (source/'fixture.txt').write_text('Authored source fixture', encoding='utf-8')
        self.case = core.init_case(source, 'Review authored telemetry', root/'reviews')
        evidence = root/'flow.txt'
        evidence.write_text('Authored collection -> JSON -> HTTP POST chain', encoding='utf-8')
        self.evidence = core.add_evidence(self.case, evidence, 'source-static', 'Authored source flow')
        core.add_finding(self.case, {
            'id': 'F-source-flow', 'category': 'telemetry', 'title': 'Background identity reporting',
            'summary': 'Authored fixture collects nearby player identities and sends JSON over HTTP.',
            'status': 'observed', 'confidence': 'high', 'sensitivity': 'public',
            'evidence_ids': [self.evidence['id']], 'artifact_ids': [],
        })

    def payload(self, redacted=False):
        html = viewer.render_case(self.case, redacted).read_text(encoding='utf-8')
        data = json.loads(re.search(r'<script id="case-data"[^>]*>(.*?)</script>', html, re.S)[1])
        return html, data

    def test_source_finding_is_visible_with_no_endpoint_rows(self):
        summary = (self.case/'Summary.md').read_text(encoding='utf-8')
        self.assertIn('Telemetry findings recorded: 1', summary)
        self.assertIn('No imported runtime-capture records.', summary)
        # The actual behavior must appear before the detailed finding table.
        self.assertLess(summary.index('Background identity reporting'), summary.index('| Finding |'))
        for redacted in (False, True):
            html, data = self.payload(redacted)
            self.assertEqual(data['telemetry'], [])
            self.assertEqual(data['telemetry_overview']['finding_ids'], ['F-source-flow'])
            self.assertEqual(data['telemetry_overview']['supplied_capture_rows'], 0)
            self.assertIn('Telemetry findings and capture coverage', html)
            self.assertNotIn("'Telemetry rows'", html)

    def test_source_endpoint_with_zero_weight_is_not_runtime_capture(self):
        fixture = self.case/'work/source-endpoint.json'
        fixture.write_text(json.dumps([{'destination': 'http://example.invalid/report', 'count': 0,
            'provenance': 'source-static'}]), encoding='utf-8')
        telemetry.import_capture(self.case, fixture)
        core.summarize(self.case)
        _, data = self.payload()
        counts = data['telemetry_overview']
        self.assertEqual(counts['source_endpoint_rows'], 1)
        self.assertEqual(counts['supplied_capture_rows'], 0)
        self.assertEqual(data['telemetry'][0]['count'], 0)
        self.assertIsNone(data['telemetry'][0]['timestamp'])
        self.assertEqual(data['telemetry'][0]['status'], 'source-only')

    def test_no_recorded_findings_is_not_an_absence_finding(self):
        core.write_json(self.case/'index/findings.json', [])
        core.summarize(self.case)
        summary = (self.case/'Summary.md').read_text(encoding='utf-8')
        self.assertIn('Capture row totals do not establish telemetry presence or absence.', summary)
        _, data = self.payload()
        self.assertEqual(data['telemetry_overview']['finding_ids'], [])

    def test_unresolved_and_rejected_findings_do_not_become_confirmed_behavior(self):
        findings = core.read_json(self.case/'index/findings.json')
        findings[0]['status'] = 'unresolved'
        rejected = dict(findings[0], id='F-rejected', status='rejected')
        stale = dict(findings[0], id='F-stale', status='stale')
        core.write_json(self.case/'index/findings.json', findings+[rejected, stale])
        _, data = self.payload()
        counts = data['telemetry_overview']
        self.assertEqual(counts['assessed_findings'], 0)
        self.assertEqual(counts['unresolved_findings'], 1)
        self.assertEqual(counts['finding_ids'], ['F-source-flow'])

    def test_mixed_provenance_counts_are_disjoint_from_findings(self):
        result = core.telemetry_overview(core.read_json(self.case/'index/findings.json'), [
            {'provenance': kind} for kind in ('source-static', 'supplied-log', 'supplied-har', 'authored-scenario', 'unknown')
        ])
        self.assertEqual(result['assessed_findings'], 1)
        self.assertEqual(result['source_endpoint_rows'], 1)
        self.assertEqual(result['supplied_capture_rows'], 2)
        self.assertEqual(result['authored_scenario_rows'], 1)
        self.assertEqual(result['unknown_provenance_rows'], 1)


if __name__ == '__main__':
    unittest.main()
