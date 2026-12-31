import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from build_json_candidate import stable_reports
import plugin_signing_preflight as gate
from candidate_source import source_state
from provider_provenance import digest


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()


class PublisherTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pkg = self.root / 'pkg'
        self.pkg.mkdir()
        self.receipt = self.root / 'receipt.json'

    def freeze(self, plugin='com.zicode.devtools.json-object', publisher='zicode', dirty=False):
        manifest = dict(id=plugin, publisher=publisher, version='0.1.1',
                        contributes={'capabilities': [{'id': 'inspect'}]})
        catalog = dict(packageId=plugin, packageVersion='0.1.1', source={'dirty': dirty},
                       tools=[dict(capabilityId='inspect', sourceToolId='json', version='1.3.1')])
        rows = []
        for name, obj in [('plugin.json', manifest), ('catalog.json', catalog)]:
            data = encode(obj)
            (self.pkg / name).write_bytes(data)
            rows.append(dict(path=name, size=len(data), sha256=digest(data)))
        encoding = dict(hash='SHA-256', encoding='UTF-8', content='files array in listed order',
                        objectKeyOrder=['path', 'size', 'sha256'], ensureAscii=False,
                        separators=[',', ':'], trailingNewline=False)
        self.receipt.write_bytes(encode(dict(packageId=plugin, packageVersion='0.1.1',
                                             files=rows, directoryIndexEncoding=encoding,
                                             directoryIndexSha256=digest(encode(rows)))))

    def test_exact_scope_and_no_credentials(self):
        policy = gate.read_json(gate.POLICY)
        self.assertEqual(policy['pluginIds'], ['com.zicode.devtools.' + s for s in
                         ['json-object', 'time-zone', 'timezone', 'regex-replace']])
        self.assertEqual(policy['status'], 'disabled')
        for key in ['publicKeyBase64', 'fingerprintSha256', 'signingServiceRef', 'custodian', 'reviewer']:
            self.assertIsNone(policy[key])
        for plugin in policy['pluginIds']:
            self.freeze(plugin)
            result = gate.review(self.pkg, self.receipt)
            self.assertNotEqual(result['directoryIndexSha256'], result['normalizedIndexSha256'])
            self.assertFalse(result['signatureIssued'])
            self.assertFalse(result['signingEnabled'])

    def test_no_live_mode_even_if_status_is_edited(self):
        self.freeze()
        policy = gate.read_json(gate.POLICY)
        policy['status'] = 'enabled'
        fake = self.root / 'policy.json'
        fake.write_bytes(encode(policy))
        with patch.object(gate, 'POLICY', fake), self.assertRaises(ValueError):
            gate.review(self.pkg, self.receipt)

    def test_reject_unknown_ids_and_different_publisher(self):
        for plugin in ['com.zicode.devtools.json-object.extra', 'com.zicode.devtools.*', 'json-object']:
            self.freeze(plugin)
            with self.assertRaisesRegex(ValueError, 'allowlist'):
                gate.review(self.pkg, self.receipt)
        self.freeze(publisher='ZiCode')
        with self.assertRaisesRegex(ValueError, 'Publisher mismatch'):
            gate.review(self.pkg, self.receipt)

    def test_reject_dirty_tampered_or_duplicate_inputs(self):
        self.freeze(dirty=True)
        with self.assertRaisesRegex(ValueError, 'Uncommitted'):
            gate.review(self.pkg, self.receipt)
        self.freeze()
        (self.pkg / 'unknown').write_bytes(b'extra')
        with self.assertRaisesRegex(ValueError, 'differs'):
            gate.review(self.pkg, self.receipt)
        (self.pkg / 'plugin.json').write_bytes(b'{"publisher":"zicode","publisher":"other"}')
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            gate.review(self.pkg, self.receipt)

    def add_provenance(self, data):
        (self.pkg / 'provenance.json').write_bytes(data)
        receipt = json.loads(self.receipt.read_bytes())
        receipt['files'].append(dict(path='provenance.json', size=len(data), sha256=digest(data)))
        receipt['directoryIndexSha256'] = digest(encode(receipt['files']))
        self.receipt.write_bytes(encode(receipt))

    def test_dirty_provenance_overrides_a_clean_catalog(self):
        self.freeze()
        self.add_provenance(encode({'dirty': True}))
        with self.assertRaisesRegex(ValueError, 'Uncommitted'):
            gate.review(self.pkg, self.receipt)
        result = gate.review(self.pkg, self.receipt, fixture_inventory=True)
        self.assertTrue(result['sourceDirty'] and result['fixtureOnly'])
        self.assertFalse(result['signatureIssued'] or result['signingEnabled'])

    def test_invalid_provenance_cannot_claim_a_clean_source(self):
        for item in (b'{}', b'{"dirty":0}', b'{"dirty":false,"dirty":false}', b'null'):
            self.freeze()
            self.add_provenance(item)
            with self.assertRaises(ValueError):
                gate.review(self.pkg, self.receipt)
        self.freeze()
        self.add_provenance(b'{"dirty":false}')
        self.assertFalse(gate.review(self.pkg, self.receipt)['sourceDirty'])

    def test_inherited_runtime_cannot_hide_dirty_or_different_sources(self):
        for changed, inherited, commit, expected in [
            (False, False, 'a', False), (True, False, 'a', True),
            (False, True, 'a', True), (False, False, 'b', True),
        ]:
            data = dict(sourceRevision=commit, dirty=inherited)
            (self.pkg / 'provenance.json').write_bytes(encode(data))
            with patch('candidate_source.subprocess.check_output',
                       side_effect=[b'a', b'M Cargo.lock' if changed else b'']):
                self.assertEqual(source_state(self.root, self.pkg),
                                 dict(sourceRevision='a', dirty=expected))

    def test_default_fails_closed_and_audit_does_not_sign(self):
        self.freeze()
        cmd = [sys.executable, '-B', gate.__file__, str(self.pkg), str(self.receipt)]
        for opts, status in [([], 3), (['--audit-only'], 0)]:
            run = subprocess.run(cmd + opts, capture_output=True)
            self.assertEqual(run.returncode, status, run.stderr)
            self.assertFalse(json.loads(run.stdout)['signatureIssued'])
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['pkg', 'receipt.json'])


class TimeZoneSchemaTests(unittest.TestCase):
    def test_historical_offsets_fit_the_published_result_schema(self):
        from package_time_zone_plugin import manifest
        from verify_time_zone_plugin import fixtures

        cap = manifest()['contributes']['capabilities'][0]
        success = cap['outputSchema']['oneOf'][0]['properties']
        fields = success['data']['properties']
        examples = {row['name']: row['expected'] for row in fixtures()}
        source = examples['historical-second-offset']['sourceOffset']
        rows = examples['extended-native-calendar-low']['rows']
        self.assertEqual(source, '+05:41:16')
        self.assertEqual([row[2] for row in rows], ['+12:33:04', '-07:52:58'])
        limit = len(source)
        self.assertEqual(fields['sourceOffset']['oneOf'][0]['maxLength'], limit)
        self.assertEqual(fields['rows']['items']['properties']['offset']['maxLength'], limit)
        for choice in ('earlier', 'later'):
            offset = fields[choice]['oneOf'][0]['properties']['offset']
            self.assertEqual(offset['maxLength'], limit)


class DeterministicProofTests(unittest.TestCase):
    def setUp(self):
        engine = {'dllPath': 'local', 'dllSha256': 'engine'}
        cases = [dict(id=str(i), requestSha256='in', expectedSha256='out', elapsedMs=i)
                 for i in range(10)]
        proof = dict(nativeCompared=True, cases=cases)
        fuel = dict(engineProvenance=engine, failures=[],
                    cases=[dict(c, passBudget=True) for c in cases])
        cold = dict(engine=engine, failures=[], diagnosticOnly=False, remaining=0,
                    rows=[dict(id=str(i), resultSha256='out', passed=True, closed=True, exitCode=0,
                               pid=1234, elapsedMs=1, compileMs=1) for i in range(10)])
        self.args = [proof, fuel, cold, engine]

    def test_diagnostics_are_external(self):
        other = copy.deepcopy(self.args)
        other[3]['dllPath'] = 'different'
        other[0]['cases'][1]['elapsedMs'] = 200
        other[2]['rows'][3].update(pid=20, compileMs=3)
        self.assertEqual(stable_reports(*self.args), stable_reports(*other))
        self.assertIn('pid', self.args[2]['rows'][0])

    def test_failed_or_incomplete_runs_cannot_be_normalized(self):
        for change in [dict(passed=False), dict(closed=False), dict(elapsedMs=5000),
                       dict(resultSha256='different'), dict(id=22)]:
            other = copy.deepcopy(self.args)
            other[2]['rows'][0].update(change)
            with self.assertRaises(ValueError):
                stable_reports(*other)
        self.args[1]['cases'].pop()
        with self.assertRaises(ValueError):
            stable_reports(*self.args)


if __name__ == '__main__':
    unittest.main()
