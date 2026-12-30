"""Export receipt-bound source versions without mutating frozen provider packages.

This external evidence format is not a Host profile or a publisher signature.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import zlib


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def reject_links(path):
    for part in (path, *path.parents):
        attributes = getattr(part.lstat(), 'st_file_attributes', 0)
        if attributes & 0x400 or part.is_symlink():
            raise ValueError(f'Linked input rejected: {part}')


def inspect(candidate, receipt_path):
    candidate, receipt_path = candidate.absolute(), receipt_path.absolute()
    reject_links(candidate)
    reject_links(receipt_path)
    receipt = load(receipt_path)
    rows = receipt.get('files')
    if not isinstance(rows, list) or not rows:
        raise ValueError('Receipt requires a complete file inventory')
    expected = {}
    for row in rows:
        name = row['path']
        p = PurePosixPath(name)
        if (not name or p.is_absolute() or '..' in p.parts or '\\' in name
                or ':' in name or name in expected or p.as_posix() != name):
            raise ValueError('Unsafe or duplicate inventory path')
        expected[name] = (row.get('size', row.get('bytes')), row['sha256'])
    actual = {}
    compression_risks = []
    for path in candidate.rglob('*'):
        reject_links(path)
        if path.is_file():
            data = path.read_bytes()
            actual[path.relative_to(candidate).as_posix()] = (len(data), digest(data))
            compressor = zlib.compressobj(level=6, wbits=-15)
            compressed_size = len(compressor.compress(data) + compressor.flush())
            if len(data) > compressed_size * 200:
                compression_risks.append({'path': path.relative_to(candidate).as_posix(),
                    'bytes': len(data), 'rawDeflateBytes': compressed_size,
                    'recommendation': 'ZIP STORE; keep original entry bytes'})
    if expected != actual:
        raise ValueError('Candidate differs from frozen receipt')
    # Original receipts may use path,sha256,size order. Validate that original
    # digest first; publish a separate explicit normalized digest, never repair it.
    original_digest = digest(json.dumps(rows, ensure_ascii=False, separators=(',', ':')).encode())
    if receipt.get('directoryIndexSha256') not in (None, original_digest):
        raise ValueError('Original receipt directory digest mismatch')
    manifest, catalog = load(candidate/'plugin.json'), load(candidate/'catalog.json')
    identity = manifest['id'], manifest['version']
    if (catalog['packageId'], catalog['packageVersion']) != identity:
        raise ValueError('Catalog package identity mismatch')
    receipt_id = receipt.get('packageId', receipt.get('pluginId'))
    if (receipt_id, receipt['packageVersion']) != identity:
        raise ValueError('Receipt package identity mismatch')
    capabilities = {row['id'] for row in manifest['contributes']['capabilities']}
    mappings = {}
    for row in catalog['tools']:
        operation = row.get('capabilityId')
        if operation is None:
            continue  # View-only entries do not produce Worker capture artifacts.
        if operation not in capabilities:
            raise ValueError('Unknown capability in catalog')
        versions = {row[k] for k in ('version', 'sourceVersion', 'sourceToolVersion') if k in row}
        source_id = row.get('sourceToolId')
        if len(versions) != 1 or not source_id or operation in mappings:
            raise ValueError('Missing, duplicate or conflicting operation provenance')
        version = next(iter(versions))
        if not re.fullmatch(r'\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?', version):
            raise ValueError('Invalid source version')
        mappings[operation] = {'operationId': operation, 'sourceToolId': source_id, 'toolVersion': version}
    if set(mappings) != capabilities:
        raise ValueError('Catalog does not cover exactly the manifest capabilities')
    normalized = [{'path': name, 'size': size, 'sha256': sha}
                  for name, (size, sha) in sorted(actual.items())]
    return {
        'evidenceFormat': 'zi-devtools.operation-provenance/1',
        'packageId': identity[0], 'packageVersion': identity[1],
        'manifestSha256': actual['plugin.json'][1], 'catalogSha256': actual['catalog.json'][1],
        'receiptSha256': digest(receipt_path.read_bytes()),
        'directoryIndexSha256': digest(json.dumps(normalized, ensure_ascii=False, separators=(',', ':')).encode()),
        'directoryIndexEncoding': {'encoding': 'UTF-8', 'objectKeyOrder': ['path', 'size', 'sha256'],
                                   'fileOrder': 'path ascending', 'ensureAscii': False,
                                   'separators': [',', ':'], 'trailingNewline': False},
        'files': normalized, 'operations': list(mappings.values()),
        'compressionPreflight': {'algorithm': 'raw DEFLATE level 6', 'maximumRatio': 200,
                                'risks': compression_risks,
                                'hostPackageValidationRequired': True},
        'publisherSignatureVerified': False, 'hostProfile': False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('receipt', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    if args.output.absolute().is_relative_to(args.candidate.absolute()):
        parser.error('Evidence must be external to the frozen candidate')
    result = inspect(args.candidate, args.receipt)
    with args.output.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
    print(f"PASS: {result['packageId']}@{result['packageVersion']}; {len(result['files'])} files")


if __name__ == '__main__':
    main()
