"""Encode and check a Studio v1 QA archive without a Studio checkout."""

import base64
import hashlib
import io
import json
import sys
import zipfile
import zlib
from pathlib import Path


def build(manifest, entries):
    package = json.loads(manifest)
    declarations = {row["path"]: row for row in package["files"]}
    if (
        not entries
        or len(declarations) != len(package["files"])
        or declarations.keys() != entries.keys()
        or "package.json" in {name.casefold() for name in entries}
        or len({name.casefold() for name in entries}) != len(entries)
        or len(entries) > 2048
        or len(manifest) > 512 * 1024
    ):
        raise ValueError("manifest mismatch")

    for name, data in entries.items():
        if (
            "\\" in name
            or ":" in name
            or any(part in ("", ".", "..") for part in name.split("/"))
        ):
            raise ValueError("nonportable path")
        row = declarations[name]
        if (
            len(data) != row["size"]
            or hashlib.sha256(data).hexdigest() != row["sha256"]
        ):
            raise ValueError("file mismatch")
    if sum(map(len, entries.values())) > 50 * 1024 * 1024:
        raise ValueError("oversized candidate")

    output = io.BytesIO()
    files = {"package.json": manifest, **entries}
    with zipfile.ZipFile(output, "w") as archive:
        for name, data in files.items():
            if len(data) > 10 * 1024 * 1024:
                raise ValueError("oversized file")
            stream = zlib.compressobj(9, wbits=-15)
            size = len(stream.compress(data)) + len(stream.flush())
            method = (
                zipfile.ZIP_STORED if len(data) > 200 * size else zipfile.ZIP_DEFLATED
            )
            archive.writestr(
                zipfile.ZipInfo(name), data, compress_type=method, compresslevel=9
            )
    stored = []
    with zipfile.ZipFile(output) as archive:
        for item in archive.infolist():
            if (
                item.file_size > 200 * item.compress_size
                or archive.read(item) != files[item.filename]
            ):
                raise ValueError("unsafe ratio or changed content")
            if item.compress_type == zipfile.ZIP_STORED:
                stored.append(item.filename)
    if len(output.getvalue()) > 50 * 1024 * 1024:
        raise ValueError("oversized archive")
    return output.getvalue(), stored


if __name__ == "__main__":
    request = json.load(sys.stdin.buffer)
    entries = {
        e["path"]: base64.b64decode(e["content"], validate=True)
        for e in request["entries"]
    }
    payload, stored = build(
        base64.b64decode(request["manifest"], validate=True), entries
    )
    with Path(sys.argv[1]).open("xb") as file:
        file.write(payload)
    print(json.dumps(stored))
