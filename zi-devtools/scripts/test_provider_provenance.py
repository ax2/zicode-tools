import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from provider_provenance import digest, inspect, load
from time_zone_catalog import FROZEN, PLUGIN, revise, source_version, versioned_tools


class ProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.candidate = self.root/'candidate'
        self.candidate.mkdir()
        self.manifest = {'id': 'example.json', 'version': '0.1.1', 'contributes': {
            'capabilities': [{'id': 'json.inspect'}, {'id': 'json.receive'}]}}
        self.catalog = {'packageId': 'example.json', 'packageVersion': '0.1.1', 'tools': [
            {'capabilityId': name, 'sourceToolId': 'json', 'version': '1.3.0'}
            for name in ('json.inspect', 'json.receive')]}
        self.receipt = self.root/'receipt.json'
        self.freeze()

    def freeze(self):
        for name, value in [('plugin.json', self.manifest), ('catalog.json', self.catalog)]:
            (self.candidate/name).write_text(json.dumps(value), encoding='utf-8')
        rows = [{'path': p.name, 'sha256': digest(p.read_bytes()), 'size': p.stat().st_size}
                for p in sorted(self.candidate.iterdir())]
        self.receipt.write_text(json.dumps({'packageId': 'example.json', 'packageVersion': '0.1.1',
            'files': rows, 'directoryIndexSha256': digest(json.dumps(rows, ensure_ascii=False,
                separators=(',', ':')).encode())}), encoding='utf-8')

    def test_source_version_is_not_package_version(self):
        result = inspect(self.candidate, self.receipt)
        self.assertEqual([x['toolVersion'] for x in result['operations']], ['1.3.0', '1.3.0'])
        self.assertFalse(result['publisherSignatureVerified'])
        self.assertEqual(result['directoryIndexEncoding']['objectKeyOrder'], ['path', 'size', 'sha256'])

    def test_source_version_alias(self):
        for row in self.catalog['tools']:
            row['sourceVersion'] = row.pop('version')
        self.freeze()
        self.assertEqual(inspect(self.candidate, self.receipt)['operations'][0]['toolVersion'], '1.3.0')

    def test_reject_tampered_candidate(self):
        (self.candidate/'catalog.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'differs'):
            inspect(self.candidate, self.receipt)

    def test_reject_additional_file(self):
        (self.candidate/'extra').write_text('unexpected')
        with self.assertRaisesRegex(ValueError, 'differs'):
            inspect(self.candidate, self.receipt)

    def test_reject_conflicting_versions(self):
        self.catalog['tools'][0]['sourceVersion'] = '9.0.0'
        self.freeze()
        with self.assertRaisesRegex(ValueError, 'conflicting'):
            inspect(self.candidate, self.receipt)

    def test_reject_missing_mapping(self):
        self.catalog['tools'].pop()
        self.freeze()
        with self.assertRaisesRegex(ValueError, 'cover exactly'):
            inspect(self.candidate, self.receipt)

    def test_reject_wrong_package(self):
        self.catalog['packageVersion'] = '0.1.0'
        self.freeze()
        with self.assertRaisesRegex(ValueError, 'identity mismatch'):
            inspect(self.candidate, self.receipt)

    def test_reject_bad_original_digest(self):
        value = json.loads(self.receipt.read_text())
        value['directoryIndexSha256'] = '0'*64
        self.receipt.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, 'digest mismatch'):
            inspect(self.candidate, self.receipt)

    def test_reject_unknown_capability(self):
        self.catalog['tools'][0]['capabilityId'] = 'json.unknown'
        self.freeze()
        with self.assertRaisesRegex(ValueError, 'Unknown capability'):
            inspect(self.candidate, self.receipt)

    def test_reject_duplicate_mapping(self):
        self.catalog['tools'].append(self.catalog['tools'][0].copy())
        self.freeze()
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            inspect(self.candidate, self.receipt)

    def test_compression_risk_keeps_frozen_bytes(self):
        data = b'x'*49153
        (self.candidate/'oversize.request').write_bytes(data)
        self.freeze()
        result = inspect(self.candidate, self.receipt)
        self.assertEqual(result['compressionPreflight']['risks'][0]['path'], 'oversize.request')
        self.assertEqual((self.candidate/'oversize.request').read_bytes(), data)


class TimeZoneTests(unittest.TestCase):
    def test_live_catalog_uses_current_source(self):
        tool = {'id': 'time-zone', 'tool_version': '0.1.3'}
        other = {'id': 'timezone', 'tool_version': '9.9.9'}
        self.assertEqual(source_version({'tools': [other, tool]}), '0.1.3')
        for rows in ([other], [tool, tool], [{'id': 'time-zone'}]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                source_version({'tools': rows})

    def test_conflicting_identity_or_version_is_rejected(self):
        for row in [{'sourceToolId': 'timezone'},
                    {'sourceToolId': 'time-zone', 'version': '0.1.3'},
                    {'sourceToolId': 'time-zone', 'sourceVersion': '0.2.0'}]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                versioned_tools([row], '0.1.2')

    def frozen(self, root, version):
        source = root/'original'
        source.mkdir()
        tools = [{'sourceToolId': 'time-zone', 'capabilityId': 'convert'}]
        if version == '0.2.0':
            tools.append({'sourceToolId': 'time-zone', 'operationId': 'view'})
        (source/'plugin.json').write_bytes(json.dumps({
            'id': PLUGIN, 'version': version,
            'contributes': {'capabilities': [{'id': 'convert'}]}}).encode())
        (source/'catalog.json').write_bytes(json.dumps({
            'packageId': PLUGIN, 'packageVersion': version, 'tools': tools}).encode())
        (source/'tools.wasm').write_bytes(b'fixture')
        rows = [{'path': p.name, 'size': p.stat().st_size, 'sha256': digest(p.read_bytes())}
                for p in sorted(source.iterdir())]
        receipt = root/'receipt.json'
        receipt.write_bytes(json.dumps({'pluginId': PLUGIN, 'packageVersion': version,
                                        'files': rows, 'signatureVerified': False}).encode())
        return source, receipt, root/'revised'

    def test_revision_preserves_input_and_covers_view(self):
        for version in ('0.1.0', '0.2.0'):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as tmp:
                src, receipt, dst = self.frozen(Path(tmp), version)
                before = (src/'catalog.json').read_bytes()
                parent = digest(receipt.read_bytes())
                with patch.dict(FROZEN, {version: (parent, '0.1.2')}):
                    proof = revise(src, receipt, dst)
                    with self.assertRaises(ValueError):
                        revise(src, receipt, dst)
                self.assertEqual(proof['operations'][0]['toolVersion'], '0.1.2')
                self.assertEqual((src/'catalog.json').read_bytes(), before)
                self.assertEqual((dst/'tools.wasm').read_bytes(), b'fixture')
                self.assertEqual(load(Path(tmp)/'revised-verification.json')['parentReceiptSha256'], parent)
                for row in load(dst/'catalog.json')['tools']:
                    self.assertEqual(row['sourceVersion'], '0.1.2')

    def test_unknown_or_modified_parent_never_produces_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, receipt, dst = self.frozen(Path(tmp), '0.1.0')
            with self.assertRaisesRegex(ValueError, 'Unknown frozen'):
                revise(src, receipt, dst)
            with patch.dict(FROZEN, {'0.1.0': (digest(receipt.read_bytes()), '0.1.2')}):
                with self.assertRaisesRegex(ValueError, 'outside'):
                    revise(src, receipt, src/'nested')
                (src/'tools.wasm').write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError, 'Frozen file differs'):
                    revise(src, receipt, dst)
            self.assertFalse(dst.exists())
            self.assertFalse((Path(tmp)/'revised-verification.json').exists())


if __name__ == '__main__':
    unittest.main()
