"""Add source versions to *new* time-zone catalogs without rewriting frozen inputs."""
import argparse
import json
from pathlib import Path
import re
import tempfile

from provider_provenance import digest, inspect, reject_links

# The two frozen Worker builds used the same docs/tools.json (see the source audit).
# Keys are package versions. Pin the exact receipt, not the package name alone.
FROZEN = {
    '0.1.0': ('5a59ba0180f19e9c310ceb4a0d18fd3df683878fc6c17b8fd3a9fc82057b3f73', '0.1.2'),
    '0.2.0': ('a98ae1625bb128469c12d1ca3c0cc86720dbefbf640ef83a05baa1364412b300', '0.1.2'),
}
PLUGIN = 'com.zicode.devtools.time-zone'


def source_version(directory):
    rows = [row for row in directory['tools'] if row['id'] == 'time-zone']
    if len(rows) != 1 or not re.fullmatch(r'\d+\.\d+\.\d+', rows[0].get('tool_version') or ''):
        raise ValueError('Expected one versioned time-zone source tool')
    return rows[0]['tool_version']


def versioned_tools(tools, version):
    result = []
    for row in tools:
        if row.get('sourceToolId') != 'time-zone' or any(
            key in row and row[key] != version
            for key in ('version', 'sourceVersion', 'sourceToolVersion')
        ):
            raise ValueError('Conflicting time-zone source')
        result.append(dict(row, sourceVersion=version))
    return result


def revise(candidate, receipt, destination):
    """Emit a new directory with a sibling receipt. Only catalog.json may change."""
    candidate, receipt, destination = (p.absolute() for p in (candidate, receipt, destination))
    reject_links(candidate)
    reject_links(receipt)
    reject_links(destination.parent)
    target = destination.with_name(destination.name + '-verification.json')
    if destination.resolve().is_relative_to(candidate.resolve()) or destination.exists() or target.exists():
        raise ValueError('Choose a new destination outside the frozen candidate')
    data = receipt.read_bytes()
    original = json.loads(data)
    pinned = FROZEN.get(original['packageVersion'])
    if not pinned or original['pluginId'] != PLUGIN or digest(data) != pinned[0]:
        raise ValueError('Unknown frozen time-zone receipt')
    parent_hash, version = pinned
    files = {row['path']: row for row in original['files']}
    actual = set()
    for item in candidate.rglob('*'):
        reject_links(item)
        if item.is_file():
            actual.add(item.relative_to(candidate).as_posix())
    if actual != files.keys():
        raise ValueError('Unexpected candidate file inventory')

    with tempfile.TemporaryDirectory(dir=destination.parent) as scratch:
        stage = Path(scratch) / 'candidate'
        staged_receipt = Path(scratch) / 'receipt.json'
        for name, row in files.items():
            raw = (candidate / name).read_bytes()
            if digest(raw) != row['sha256'] or len(raw) != row['size']:
                raise ValueError(f'Frozen file differs: {name}')
            if name == 'catalog.json':
                catalog = json.loads(raw)
                catalog['tools'] = versioned_tools(catalog['tools'], version)
                raw = (json.dumps(catalog, ensure_ascii=False, indent=2) + '\n').encode()
                row.update(size=len(raw), sha256=digest(raw))
            output = stage / name
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(raw)
        index = json.dumps(original['files'], ensure_ascii=False, separators=(',', ':')).encode()
        original.update(directoryIndexSha256=digest(index), parentReceiptSha256=parent_hash,
                        totalBytes=sum(row['size'] for row in files.values()))
        staged_receipt.write_bytes((json.dumps(original, ensure_ascii=False, indent=2) + '\n').encode())
        proof = inspect(stage, staged_receipt)
        stage.rename(destination)
        staged_receipt.rename(target)
    return proof


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('receipt', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    print(json.dumps(revise(args.candidate, args.receipt, args.destination), indent=2))
