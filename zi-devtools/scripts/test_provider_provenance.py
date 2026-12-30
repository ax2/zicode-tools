import json
from pathlib import Path
import tempfile
import unittest
from provider_provenance import digest, inspect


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


if __name__ == '__main__':
    unittest.main()
