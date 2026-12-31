import hashlib
import io
import json
import unittest
import zipfile

from archive import build


def manifest(entries):
    return json.dumps(
        {
            "files": [
                {
                    "path": name,
                    "size": len(content),
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
                for name, content in entries.items()
            ]
        }
    ).encode()


class ArchiveTests(unittest.TestCase):
    def test_only_high_ratio_file_needs_store(self):
        data = {
            "plugin.json": b'{"publisher":"zicode"}',
            "sample.request": b" " * 49153,
        }
        source = manifest(data)
        payload, stored = build(source, data)
        self.assertEqual(stored, ["sample.request"])
        with zipfile.ZipFile(io.BytesIO(payload)) as package:
            self.assertEqual(
                package.getinfo("plugin.json").compress_type, zipfile.ZIP_DEFLATED
            )
            self.assertEqual(package.read("package.json"), source)
            self.assertEqual(package.read("sample.request"), data["sample.request"])

    def test_inventory_and_bytes_must_match(self):
        data = {"plugin.json": b"{}"}
        for changed in [{}, {"plugin.json": b"[]"}, dict(data, extra=b"extra")]:
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                build(manifest(data), changed)

    def test_reserved_and_nonportable_names_are_rejected(self):
        for name in [
            "package.json",
            "PACKAGE.JSON",
            "../escape",
            "x\\y",
            "/root",
            "a:b",
            "nested/./file",
        ]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                entries = {name: b"{}"}
                build(manifest(entries), entries)
