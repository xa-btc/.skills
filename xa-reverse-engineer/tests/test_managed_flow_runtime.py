"""Opt-in static engine checks; ordinary discovery never builds or runs targets.

Set XA_RE_FLOW_PROBE_DLL and XA_RE_FLOW_FIXTURE_DLL to authored outputs built
from the current --with-flow scaffold and fixtures/ManagedFlowFixture.cs.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class ManagedFlowRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        names = ('XA_RE_FLOW_PROBE_DLL', 'XA_RE_FLOW_FIXTURE_DLL')
        if not all(os.environ.get(name) for name in names):
            raise unittest.SkipTest('Explicit authored flow probe and fixture required')
        cls.probe, cls.fixture = (Path(os.environ[name]).absolute() for name in names)
        cls.dotnet = shutil.which('dotnet')
        if not cls.dotnet or not cls.probe.is_file() or not cls.fixture.is_file():
            raise RuntimeError('Configured authored flow outputs or dotnet are missing')
        cls.temp = tempfile.TemporaryDirectory(prefix='xa-flow-runtime-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.source = cls.root / 'source'
        cls.source.mkdir()
        cls.input = cls.source / 'fixture.dll'
        shutil.copyfile(cls.fixture, cls.input)
        cls.before = cls.input.read_bytes()
        cls.output = cls.root / 'results' / 'flow.json'
        result = cls.run_flow('--input', cls.input, '--out', cls.output)
        if result.returncode not in (0, 1) or not cls.output.is_file():
            raise AssertionError(result.stderr.decode(errors='replace'))
        cls.report = json.loads(cls.output.read_text(encoding='utf-8'))
        cls._adversarial = None

    @classmethod
    def run_flow(cls, *args):
        return subprocess.run([cls.dotnet, str(cls.probe), 'flow', *map(str, args)], capture_output=True, timeout=60)

    def method(self, name):
        rows = [m for m in self.report['methods'] if f'FlowFixture::{name}(' in m['method']]
        self.assertEqual(1, len(rows), name)
        return rows[0]

    def scan_bindings(self, name):
        return [b for b in self.method(name).get('bindings', []) if b['kind'] == 'call_argument' and 'FlowFixture::ScanText(' in b['consumer']]

    def test_snapshot_identity_and_source_preservation(self):
        self.assertEqual(self.before, self.input.read_bytes())
        self.assertEqual(hashlib.sha256(self.before).hexdigest(), self.report['artifact']['sha256'])
        self.assertFalse(self.report['target_execution'])
        self.assertTrue(self.report['source_unchanged_after_scan'])
        self.assertEqual('partial', self.report['analysis_status'])
        self.assertEqual(0, self.report['coverage']['excluded_methods'])

    def test_direct_multiple_arguments_keep_order_and_exact_provenance(self):
        rows = self.scan_bindings('Direct')
        self.assertEqual([(0, '48 8B 05 AA BB CC DD'), (1, '90 90 90 90 90')], [(b['argument_index'], b['value']) for b in rows])
        self.assertTrue(all(b['producer_trace'] and b['il_offset'].startswith('IL_') for b in rows))

    def test_nearby_decoy_is_not_bound_to_scanner(self):
        self.assertEqual('48 8B 05 AA BB CC DD', self.scan_bindings('Decoy')[0]['value'])
        self.assertNotIn('AA BB CC DD EE', [b['value'] for b in self.scan_bindings('Decoy')])

    def test_locals_beyond_proximity_window_and_equal_branch_join(self):
        for name in ('Distant', 'Local'):
            self.assertEqual('48 8B 05 AA BB CC DD', self.scan_bindings(name)[0]['value'], name)

    def test_conflicting_branches_and_loop_do_not_get_single_binding(self):
        for name in ('Conflict', 'Loop'):
            self.assertFalse(any(b['argument_index'] == 0 for b in self.scan_bindings(name)), name)
            self.assertTrue(any(u.get('argument_index') == 0 for u in self.method(name)['unresolved']))

    def test_field_assignment_is_separate_from_consumer_use(self):
        stores = [b for b in self.method('Store')['bindings'] if b['kind'] == 'field_store']
        self.assertEqual(1, len(stores))
        self.assertEqual('System.String FlowFixture::Field', stores[0]['consumer'])
        self.assertEqual('48 8B 05 AA BB CC DD', stores[0]['value'])

    def test_static_string_models_and_helper_expansion_retain_steps(self):
        for name in ('Encoded', 'Hex', 'Wrapped', 'Concatenated', 'Replaced'):
            row = self.scan_bindings(name)[0]
            self.assertEqual('48 8B 05 AA BB CC DD', row['value'], name)
            self.assertTrue(row['transformations'], name)

    def test_known_integer_formula_preserves_width_and_helper_argument(self):
        returns = [b for b in self.method('Arithmetic')['bindings'] if b['kind'] == 'return_value']
        self.assertEqual([112], [b['value'] for b in returns])
        self.assertTrue(any('Int32 Xor' in s for s in returns[0]['transformations']))
        for name, expected in (('ArithmeticOrder', 738), ('Overflow', -2147483636), ('UnsignedShift', -1073741824)):
            values = [b['value'] for b in self.method(name)['bindings'] if b['kind'] == 'return_value']
            self.assertEqual([expected], values, name)

    def test_parameter_reassignment_and_incoming_branch_are_not_lost(self):
        self.assertEqual('48 8B 05 AA BB CC DD', self.scan_bindings('ReassignedParameter')[0]['value'])
        self.assertFalse(any(b['kind'] == 'return_value' for b in self.method('ConditionalParameter')['bindings']))

    def test_mutable_aliases_and_byref_locals_remain_unresolved(self):
        for name in ('ArrayAlias', 'ByRef'):
            self.assertFalse(any(b['argument_index'] == 0 for b in self.scan_bindings(name)), name)
        rows = [b for b in self.method('OutParameter')['bindings'] if 'TryScanText(' in b['consumer']]
        self.assertEqual('48 8B 05 AA BB CC DD', rows[0]['value'])

    def test_exception_regions_and_recursive_helpers_are_explicit(self):
        self.assertEqual('unsupported', self.method('ExceptionRegion')['status'])
        self.assertEqual([], self.method('ExceptionRegion')['bindings'])
        self.assertFalse(any(b['argument_index'] == 0 for b in self.scan_bindings('Recursion')))
        self.assertIn('recursive', str(self.method('Recursion')['unresolved']))

    def test_overload_identity_and_selection_are_exact(self):
        overloads = [m for m in self.report['methods'] if 'FlowFixture::Duplicate(' in m['method']]
        self.assertEqual(2, len(overloads))
        self.assertEqual(2, len({m['method'] for m in overloads}))
        token = overloads[0]['method'].split('token=')[1].split(';')[0]
        output = self.root / 'selected.json'
        result = self.run_flow('--input', self.input, '--out', output, '--method-token', token)
        self.assertEqual(0, result.returncode, result.stderr.decode(errors='replace'))
        selected = json.loads(output.read_text())
        self.assertEqual(1, len(selected['methods']))
        self.assertEqual(overloads[0]['method'], selected['methods'][0]['method'])
        self.assertEqual(self.report['coverage']['total_methods'] - 1, selected['coverage']['excluded_methods'])

    def test_existing_or_source_overlapping_output_is_refused(self):
        original = self.output.read_bytes()
        self.assertEqual(2, self.run_flow('--input', self.input, '--out', self.output).returncode)
        self.assertEqual(original, self.output.read_bytes())
        bad = self.source / 'bad.json'
        self.assertEqual(2, self.run_flow('--input', self.input, '--out', bad).returncode)
        self.assertFalse(bad.exists())

    def test_unknown_selection_is_reported_without_substituting_whole_assembly(self):
        output = self.root / 'missing.json'
        result = self.run_flow('--input', self.input, '--out', output, '--method-token', '0x06ffffff')
        self.assertEqual(1, result.returncode)
        report = json.loads(output.read_text())
        self.assertEqual([], report['methods'])
        self.assertEqual('missing_method_token', report['issues'][0]['kind'])

    def adversarial_method(self, name):
        configured = os.environ.get('XA_RE_FLOW_ADVERSARIAL_DLL')
        if not configured:
            self.skipTest('Explicit authored metadata-adversarial fixture required')
        if type(self)._adversarial is None:
            source = self.source / 'adversarial.dll'
            shutil.copyfile(configured, source)
            output = self.root / 'adversarial.json'
            result = self.run_flow('--input', source, '--out', output)
            self.assertEqual(1, result.returncode, result.stderr.decode(errors='replace'))
            type(self)._adversarial = json.loads(output.read_text())
        return next(m for m in type(self)._adversarial['methods'] if f'FlowFixture::{name}(' in m['method'])

    def test_adversarial_il_defaults_lookalikes_limits_and_invalid_stack(self):
        method = self.adversarial_method
        for name in ('InitialLocal', 'FakeFramework'):
            rows = [b for b in method(name).get('bindings', []) if b['kind'] == 'call_argument' and 'FlowFixture::ScanText(' in b['consumer']]
            self.assertFalse(any(b['argument_index'] == 0 for b in rows), name)
        self.assertEqual('unsupported', method('Huge')['status'])
        self.assertIn('instruction limit', method('Huge')['issue'])
        self.assertEqual('analysis_failed', method('MalformedStack')['status'])
        rows = [b for b in method('Unreachable')['bindings'] if b['kind'] == 'call_argument' and b['argument_index'] == 0]
        self.assertEqual(['48 8B 05 AA BB CC DD'], [b['value'] for b in rows])

    def test_cli_storage_parameter_call_and_return_effective_values(self):
        method = self.adversarial_method
        for name, expected in (('NarrowU1', 1), ('NarrowI1', -1), ('NarrowI2', -1), ('NarrowChar', 1), ('ByteStoreParameter', 1), ('ByteCall', 1), ('ByteReturn', 1), ('ByteReturnCall', 1), ('UnsignedReturn', 4294967295)):
            with self.subTest(method=name):
                values = [b['value'] for b in method(name)['bindings'] if b['kind'] == 'return_value']
                self.assertEqual([expected], values)
        call = next(b for b in method('ByteCall')['bindings'] if b['kind'] == 'call_argument')
        self.assertEqual(('System.Byte', 'u1', 1), (call['declared_type'], call['value_kind'], call['value']))
        self.assertTrue(any('257' in trace for trace in call['producer_trace']))

    def test_malformed_typed_boundaries_suppress_all_method_bindings(self):
        method = self.adversarial_method
        for name in ('InvalidDeadLocal', 'InvalidExtraAtReturn', 'InvalidTypedCall', 'InvalidFloatCall', 'InvalidTypedReturn', 'InvalidDeadArgument', 'InvalidDeadIntegerField', 'InvalidStringField'):
            with self.subTest(method=name):
                self.assertEqual('analysis_failed', method(name)['status'])
                self.assertEqual([], method(name)['bindings'])

    def test_preallocation_string_bounds_and_framework_decoding_models(self):
        method = self.adversarial_method
        for name in ('InvalidUtf8', 'InvalidUtf16', 'Framework4InvalidUtf8', 'BoundedExpansion'):
            with self.subTest(method=name):
                self.assertEqual('partial', method(name)['status'])
                self.assertFalse(any(b['kind'] == 'return_value' for b in method(name)['bindings']))
        self.assertIn('before replacement allocation', str(method('BoundedExpansion')['unresolved']))
        for name, expected in (('NullReplacement', 'b'), ('Framework4ValidUtf8', '\u2603')):
            with self.subTest(method=name):
                self.assertEqual([expected], [b['value'] for b in method(name)['bindings'] if b['kind'] == 'return_value'])

    def test_non_scalar_utf16_is_withheld_at_every_export_boundary(self):
        cases = (
            ('Utf16High', 'return_value', 'D800'),
            ('Utf16Low', 'return_value', 'DC00'),
            ('Utf16Mixed', 'return_value', '0041 D800 0042 DC00 0043'),
            ('Utf16Argument', 'call_argument', 'D800'),
            ('Utf16FieldStore', 'field_store', 'DC00'),
            ('Utf16HelperCall', 'return_value', 'D800'),
            ('Utf16TransformHigh', 'return_value', 'D800'),
            ('Utf16TransformSplit', 'return_value', '0041 DE00'),
        )
        for name, kind, expected in cases:
            with self.subTest(method=name):
                method = self.adversarial_method(name)
                self.assertEqual('partial', method['status'])
                blocked = [row for row in method['unresolved'] if row.get('reason_code') == 'non_scalar_utf16' and row['kind'] == kind]
                self.assertEqual(1, len(blocked))
                row = blocked[0]
                self.assertEqual(expected, row['value_utf16_code_units'])
                self.assertEqual(expected, row['stack_value_utf16_code_units'])
                expected_bytes = b''.join(int(unit, 16).to_bytes(2, 'little') for unit in expected.split())
                for field in ('value_utf16_evidence', 'stack_value_utf16_evidence'):
                    self.assertTrue(row[field]['complete'])
                    self.assertEqual(len(expected_bytes) // 2, row[field]['total_code_units'])
                    self.assertEqual(hashlib.sha256(expected_bytes).hexdigest(), row[field]['sha256_utf16le'])
                self.assertTrue(row['producer_trace'])
                self.assertRegex(row['consumer_metadata_token'], r'^0x[0-9A-F]{8}$')
                self.assertRegex(row['il_offset'], r'^IL_[0-9A-F]+$')
                self.assertNotIn('value', row)
                self.assertNotIn('stack_value', row)
                self.assertFalse(any(b['kind'] == kind and b['argument_index'] == row['argument_index'] for b in method['bindings']))
                if name in ('Utf16HelperCall', 'Utf16TransformHigh', 'Utf16TransformSplit'):
                    self.assertTrue(row['transformations'])

    def test_valid_utf16_pairs_replacement_and_repaired_values_remain_exact(self):
        for name, expected in (('Utf16Pair', '\U0001F600'), ('Utf16Replacement', '\uFFFD'), ('Utf16Ascii', 'plain'), ('Utf16LiteralEscape', '\\uD800'), ('Utf16Repaired', 'x')):
            with self.subTest(method=name):
                method = self.adversarial_method(name)
                self.assertEqual('analyzed', method['status'])
                returns = [b for b in method['bindings'] if b['kind'] == 'return_value']
                self.assertEqual([expected], [b['value'] for b in returns])
                self.assertEqual([expected], [b['stack_value'] for b in returns])

    def test_utf16_producer_joins_compare_code_units_before_transformations(self):
        for name in ('Utf16JoinHighLow', 'Utf16JoinReplacementFirst', 'Utf16JoinThenRepair'):
            with self.subTest(method=name):
                method = self.adversarial_method(name)
                self.assertEqual('partial', method['status'])
                self.assertFalse(any(b['kind'] == 'return_value' for b in method['bindings']))
                self.assertTrue(any('incoming producers disagree' in row['reason'] for row in method['unresolved']))

    def test_non_scalar_graph_operands_keep_code_units_and_artifact_locators(self):
        method = self.adversarial_method('Utf16Mixed')
        operands = [row for row in method['producer_graph'] if row.get('string_operand_utf16_code_units') is not None]
        self.assertEqual(['0041 D800 0042 DC00 0043'], [row['string_operand_utf16_code_units'] for row in operands])
        locator = method['method_locator']
        self.assertIn('token=' + locator['token'], method['method'])
        self.assertEqual(self._adversarial['artifact']['mvid'], locator['mvid'])
        self.assertEqual('Utf16Mixed', bytes.fromhex(locator['method_name_utf8_hex']).decode('utf-8'))
        self.assertIn('display-only', self._adversarial['text_representation']['diagnostic_text'])

    def test_raw_utf16_and_metadata_name_evidence_limits_are_explicit_and_lossless(self):
        cases = (
            ('Utf16EvidenceAtLimit', '\uD800' + 'a' * 4095),
            ('Utf16EvidenceOverLimit', 'a' * 4096 + '\uD800'),
            ('Utf16EvidenceOverValueLimit', 'a' * 65536 + '\uD800'),
        )
        for name, original in cases:
            with self.subTest(method=name):
                method = self.adversarial_method(name)
                self.assertEqual('partial', method['status'])
                raw = original.encode('utf-16-le', errors='surrogatepass')
                node = next(row for row in method['producer_graph'] if row.get('string_operand_utf16_evidence'))
                evidence = node['string_operand_utf16_evidence']
                self.assertEqual(len(original), evidence['total_code_units'])
                self.assertEqual(min(len(original), 4096), evidence['retained_code_units'])
                self.assertEqual(len(original) <= 4096, evidence['complete'])
                self.assertEqual(hashlib.sha256(raw).hexdigest(), evidence['sha256_utf16le'])
                prefix = ' '.join(f'{ord(c):04X}' for c in original[:4096])
                self.assertEqual(prefix, node['string_operand_utf16_code_units'])
                if len(original) > 4096:
                    self.assertTrue(any(row.get('reason_code') == 'utf16_evidence_limit' and row['il_offset'] == node['il_offset'] for row in method['unresolved']))
                if len(original) <= 65536:
                    value = next(row for row in method['unresolved'] if row.get('reason_code') == 'non_scalar_utf16')
                    self.assertEqual(prefix, value['value_utf16_code_units'])
                    self.assertEqual(evidence, value['value_utf16_evidence'])
                    if len(original) > 4096:
                        self.assertIn('prefix limit', value['evidence_limit_reason'])
        name = 'M' * 65537
        method = self.adversarial_method(name)
        self.assertEqual('partial', method['status'])
        locator = method['method_locator']
        evidence = locator['method_name_utf8_evidence']
        self.assertEqual({'total_bytes': 65537, 'retained_bytes': 4096, 'complete': False, 'sha256': hashlib.sha256(name.encode('ascii')).hexdigest()}, evidence)
        self.assertEqual(('M' * 4096).encode('ascii').hex().upper(), locator['method_name_utf8_hex'])
        self.assertTrue(any(row.get('reason_code') == 'metadata_name_evidence_limit' and row['method_token'] == locator['token'] for row in method['unresolved']))
        self.assertEqual(4096, self._adversarial['limits']['max_utf16_evidence_code_units'])
        self.assertEqual(4096, self._adversarial['limits']['max_method_name_evidence_bytes'])


    def test_framework_models_require_structural_type_and_signature_identity(self):
        for prefix, variants in (
            ('IdentityConcat', ('OwnerCollision', 'NestedOwner', 'ParameterCollision', 'ReturnCollision', 'Instance', 'ExplicitThis', 'VarArg', 'Generic', 'WrongScope', 'WrongToken', 'WrongFacade', 'WrongCulture', 'Modifier')),
            ('IdentityEncoding', ('FactoryOwner', 'FactoryReturn', 'GetStringOwner', 'GetStringParameter', 'ConvertOwner', 'ConvertReturn', 'ConvertInstance', 'FactoryInstance', 'GetStringStatic')),
        ):
            for variant in variants:
                with self.subTest(method=prefix + variant):
                    method = self.adversarial_method(prefix + variant)
                    self.assertIn(method['status'], ('partial', 'analysis_failed'))
                    self.assertFalse(any(row['kind'] == 'return_value' for row in method.get('bindings', [])))
                    self.assertTrue(method.get('unresolved') or method.get('issue'))
            control = self.adversarial_method(prefix + 'Control')
            self.assertEqual('analyzed', control['status'])
            self.assertEqual(['firstsecond'], [row['value'] for row in control['bindings'] if row['kind'] == 'return_value'])
        for name in ('IdentityConcatNetstandardControl', 'IdentityEncodingFacadeControl'):
            control = self.adversarial_method(name)
            self.assertEqual('analyzed', control['status'])
            self.assertEqual(['firstsecond'], [row['value'] for row in control['bindings'] if row['kind'] == 'return_value'])


if __name__ == '__main__':
    unittest.main()
