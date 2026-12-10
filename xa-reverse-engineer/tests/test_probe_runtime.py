"""Opt-in checks of a built authored scanner against an authored fixture DLL.

Set XA_RE_PROBE_DLL and XA_RE_FIXTURE_DLL to case-owned build outputs. The fixture
is parsed as bytes; it is never executed. Ordinary test discovery does not build.
"""
import hashlib
import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest


class ProbeRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        names = ('XA_RE_PROBE_DLL', 'XA_RE_FIXTURE_DLL')
        if not all(os.environ.get(name) for name in names):
            raise unittest.SkipTest('Explicit authored scanner and fixture outputs required')
        cls.probe, cls.fixture = (Path(os.environ[name]).absolute() for name in names)
        if not all(path.is_file() for path in (cls.probe, cls.fixture)):
            raise RuntimeError('Configured authored test outputs are missing')
        cls.dotnet = shutil.which('dotnet')
        if not cls.dotnet:
            raise RuntimeError('dotnet is required for explicitly enabled scanner tests')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='xa-probe-runtime-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'source'
        self.source.mkdir()
        shutil.copyfile(self.fixture, self.source / 'fixture.dll')
        self.original = (self.source / 'fixture.dll').read_bytes()

    def run_probe(self, *args):
        return subprocess.run([self.dotnet, str(self.probe), *map(str, args)],
                              capture_output=True, timeout=30)

    def test_explicit_external_outputs_preserve_source(self):
        output = self.root / 'results' / 'inventory.csv'
        result = self.run_probe('--root', self.source, '--out', output)
        self.assertEqual(0, result.returncode, result.stderr.decode(errors='replace'))
        self.assertEqual(['fixture.dll'], sorted(p.name for p in self.source.iterdir()))
        self.assertEqual(self.original, (self.source / 'fixture.dll').read_bytes())
        manifest = json.loads(output.with_suffix('.manifest.json').read_text())
        self.assertEqual('2.3.0', manifest['scanner_version'])
        self.assertEqual(hashlib.sha256(self.original).hexdigest(), manifest['artifacts'][0]['sha256'])
        self.assertEqual(hashlib.sha256(output.read_bytes()).hexdigest(), manifest['outputs']['inventory']['sha256'])

    def verify(self, output, *extra):
        return self.run_probe('--verify-manifest', output.with_suffix('.manifest.json'), '--out', output, *extra)

    def test_committed_output_verifies_without_modifying_files(self):
        output = self.root / 'results' / 'inventory.csv'
        self.assertEqual(0, self.run_probe('--root', self.source, '--out', output).returncode)
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        result = self.verify(output)
        self.assertEqual(0, result.returncode, result.stderr.decode(errors='replace'))
        self.assertIn(b'output_set=verified', result.stdout)
        self.assertIn(b'scan_status=no_diagnostics', result.stdout)
        self.assertEqual(before, {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_changed_or_missing_output_invalidates_commit(self):
        for kind in ('inventory', 'diagnostics', 'missing'):
            with self.subTest(kind=kind):
                output = self.root / kind / 'inventory.csv'
                self.assertEqual(0, self.run_probe('--root', self.source, '--out', output).returncode)
                target = output if kind == 'inventory' else output.with_name('inventory Errors.csv')
                if kind == 'missing':
                    target.unlink()
                else:
                    target.write_bytes(target.read_bytes() + b'changed')
                result = self.verify(output)
                self.assertEqual(2, result.returncode)
                self.assertIn(b'output_set=invalid-or-incomplete', result.stderr)

    def test_commit_fields_and_caller_selected_paths_are_required(self):
        output = self.root / 'results' / 'inventory.csv'
        self.assertEqual(0, self.run_probe('--root', self.source, '--out', output).returncode)
        path = output.with_suffix('.manifest.json')
        manifest = json.loads(path.read_text())
        for mutation in ('legacy', 'path', 'status', 'length'):
            with self.subTest(mutation=mutation):
                changed = json.loads(json.dumps(manifest))
                if mutation == 'legacy':
                    del changed['publication_protocol']
                elif mutation == 'path':
                    changed['outputs']['inventory']['relative_path'] = '../unselected/secret.csv'
                elif mutation == 'status':
                    changed['scan_status'] = 'diagnostics'
                else:
                    changed['outputs']['inventory']['bytes'] += 1
                path.write_text(json.dumps(changed))
                self.assertEqual(2, self.verify(output).returncode)
        path.write_text(json.dumps(manifest))
        self.assertEqual(2, self.run_probe('--verify-manifest', path).returncode)
        self.assertEqual(2, self.run_probe('--verify-manifest', path, '--out', output, '--root', self.source).returncode)
        self.assertFalse((self.root / 'unselected').exists())

    def test_publication_failure_after_inventory_has_no_commit(self):
        output = self.root / 'results' / 'inventory.csv'
        blocked_parent = self.root / 'blocked'
        blocked_parent.write_bytes(b'preserve existing parent file')
        errors = blocked_parent / 'errors.csv'
        result = self.run_probe('--root', self.source, '--out', output, '--errors-out', errors)
        self.assertEqual(2, result.returncode)
        self.assertIn(b'output_set=incomplete', result.stderr)
        self.assertTrue(output.is_file())
        self.assertFalse(output.with_suffix('.manifest.json').exists())
        self.assertEqual(2, self.verify(output, '--errors-out', errors).returncode)
        self.assertEqual(b'preserve existing parent file', blocked_parent.read_bytes())
        self.assertEqual(self.original, (self.source / 'fixture.dll').read_bytes())

    def test_publication_failure_after_both_csvs_has_no_commit(self):
        output = self.root / 'results' / 'inventory.csv'
        blocked_parent = self.root / 'blocked'
        blocked_parent.write_bytes(b'preserve existing parent file')
        manifest = blocked_parent / 'manifest.json'
        result = self.run_probe('--root', self.source, '--out', output, '--manifest-out', manifest)
        self.assertEqual(2, result.returncode)
        self.assertIn(b'output_set=incomplete', result.stderr)
        self.assertTrue(output.is_file())
        self.assertTrue(output.with_name('inventory Errors.csv').is_file())
        self.assertFalse(manifest.exists())
        self.assertEqual(2, self.run_probe('--verify-manifest', manifest, '--out', output).returncode)
        self.assertEqual(b'preserve existing parent file', blocked_parent.read_bytes())

    def test_diagnostic_bearing_commit_remains_distinct_from_clean_scan(self):
        (self.source / 'malformed.dll').write_bytes(b'authored non-assembly input')
        output = self.root / 'results' / 'inventory.csv'
        result = self.run_probe('--root', self.source, '--out', output)
        self.assertEqual(1, result.returncode)
        manifest = json.loads(output.with_suffix('.manifest.json').read_text())
        self.assertEqual('committed', manifest['output_set_status'])
        self.assertGreater(manifest['diagnostic_rows'], 0)
        verification = self.verify(output)
        self.assertEqual(1, verification.returncode)
        self.assertIn(b'output_set=verified', verification.stdout)
        self.assertIn(b'scan_status=diagnostics', verification.stdout)

    def test_explicit_cross_directory_outputs_can_be_verified(self):
        output = self.root / 'inventory' / 'inventory.csv'
        errors = self.root / 'diagnostics' / 'custom.csv'
        manifest = self.root / 'receipts' / 'capture.json'
        result = self.run_probe('--root', self.source, '--out', output, '--errors-out', errors, '--manifest-out', manifest)
        self.assertEqual(0, result.returncode)
        verification = self.run_probe('--verify-manifest', manifest, '--out', output, '--errors-out', errors)
        self.assertEqual(0, verification.returncode, verification.stderr.decode(errors='replace'))
        self.assertEqual(2, self.run_probe('--verify-manifest', manifest, '--out', output).returncode)

    def test_forced_process_death_obeys_manifest_commit_boundary(self):
        configured = os.environ.get('XA_RE_PUBLICATION_TEST_DLL')
        if not configured:
            self.skipTest('Explicit private publication-boundary instrumentation required')
        instrumented = Path(configured).absolute()
        self.assertTrue(instrumented.is_file())
        for phase in ('after-inventory', 'before-manifest', 'after-manifest'):
            with self.subTest(phase=phase):
                output = self.root / phase / 'inventory.csv'
                marker = self.root / (phase + '.ready')
                env = {**os.environ, 'XA_RE_TEST_PHASE': phase, 'XA_RE_TEST_READY': str(marker)}
                process = subprocess.Popen([self.dotnet, str(instrumented), '--root', str(self.source), '--out', str(output)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                try:
                    deadline = time.monotonic() + 20
                    while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
                        time.sleep(0.02)
                    self.assertTrue(marker.is_file(), 'Private instrumentation did not reach the requested phase')
                    process.kill()
                    process.communicate(timeout=10)
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.communicate(timeout=10)
                manifest = output.with_suffix('.manifest.json')
                self.assertTrue(output.is_file())
                self.assertEqual(phase == 'after-manifest', manifest.is_file())
                self.assertEqual(0 if phase == 'after-manifest' else 2, self.verify(output).returncode)
                self.assertEqual(self.original, (self.source / 'fixture.dll').read_bytes())

    def test_missing_output_and_input_are_refused_without_writes(self):
        for args in [('--root', self.source), ('--out', self.root / 'missing.csv')]:
            self.assertEqual(2, self.run_probe(*args).returncode)
        self.assertEqual(['source'], sorted(p.name for p in self.root.iterdir()))

    def test_each_output_inside_source_is_refused(self):
        for flag in ('--out', '--errors-out', '--manifest-out'):
            args = ['--root', self.source, '--out', self.root / 'external.csv']
            if flag == '--out':
                args[-1] = self.source / 'nested' / 'bad.csv'
            else:
                args.extend([flag, self.source / 'nested' / 'bad.txt'])
            self.assertEqual(2, self.run_probe(*args).returncode)
        self.assertFalse((self.source / 'nested').exists())
        self.assertEqual(['source'], sorted(p.name for p in self.root.iterdir()))

    def test_existing_output_is_preserved_before_any_other_write(self):
        output = self.root / 'result.csv'
        output.write_bytes(b'authored existing output')
        self.assertEqual(2, self.run_probe('--root', self.source, '--out', output).returncode)
        self.assertEqual(b'authored existing output', output.read_bytes())
        self.assertEqual(['result.csv', 'source'], sorted(p.name for p in self.root.iterdir()))

    def test_same_literal_and_offset_overloads_keep_distinct_identities(self):
        output = self.root / 'results' / 'inventory.csv'
        result = self.run_probe('--root', self.source, '--out', output)
        self.assertEqual(0, result.returncode)
        with output.open(encoding='utf-8-sig', newline='') as handle:
            rows = [row for row in csv.DictReader(handle) if '::Duplicate(' in row['method']]
        self.assertEqual(2, len(rows), 'Authored runtime fixture must contain the two Duplicate overloads')
        self.assertEqual(2, len({row['method'] for row in rows}))
        self.assertEqual(2, len({row['source_locator'] for row in rows}))
        self.assertEqual(2, len({row['evidence_id'] for row in rows}))
        self.assertEqual(1, len({(row['value'], row['il_offset']) for row in rows}))

    def make_directory_link(self, link, target):
        if os.name == 'nt':
            # An authored junction covers Windows reparse handling without changing
            # system developer-mode settings or requiring symbolic-link privilege.
            command = 'New-Item -ItemType Junction -Path $env:XA_LINK_TEST -Target $env:XA_TARGET_TEST | Out-Null'
            result = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', command],
                                    env={**os.environ, 'XA_LINK_TEST': str(link), 'XA_TARGET_TEST': str(target)},
                                    capture_output=True, timeout=20)
            if result.returncode:
                raise unittest.SkipTest('Host could not create an authored junction')
        else:
            link.symlink_to(target, target_is_directory=True)

    def test_input_junction_is_refused_without_following_it(self):
        elsewhere = self.root / 'elsewhere'
        elsewhere.mkdir()
        self.make_directory_link(self.source / 'linked', elsewhere)
        self.assertEqual(2, self.run_probe('--root', self.source, '--out', self.root / 'result.csv').returncode)
        self.assertFalse((self.root / 'result.csv').exists())

    def test_output_junction_is_refused_without_writes(self):
        elsewhere = self.root / 'elsewhere'
        elsewhere.mkdir()
        link = self.root / 'linked'
        self.make_directory_link(link, elsewhere)
        self.assertEqual(2, self.run_probe('--root', self.source, '--out', link / 'result.csv').returncode)
        self.assertEqual([], list(elsewhere.iterdir()))

    def test_verification_rejects_explicit_reparse_paths(self):
        output = self.root / 'results' / 'inventory.csv'
        self.assertEqual(0, self.run_probe('--root', self.source, '--out', output).returncode)
        link = self.root / 'linked-results'
        self.make_directory_link(link, output.parent)
        result = self.run_probe('--verify-manifest', link / 'inventory.manifest.json', '--out', link / 'inventory.csv')
        self.assertEqual(2, result.returncode)
        self.assertIn(b'reparse point', result.stderr)


if __name__ == '__main__':
    unittest.main()
