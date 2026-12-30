"""The source registry does not replace signed receipts or host acceptance."""

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import package_json_file_compare as package
from provider_provenance import inspect


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


class SourcePlugins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tools = {
            row["sourceToolId"]: row for row in load(ROOT / "docs/studio-plugin-migration.json")["tools"]
        }

    def test_timezone_packages_are_distinct(self):
        zone = self.tools["time-zone"]
        self.assertIn("devtools.time-zone.convert", zone["candidateCapabilities"])
        self.assertIn("devtools.timezone.convert", {x["operationId"] for x in zone["sourcePlugins"]})
        view = [op for op in zone["sourcePlugins"] if op["executionSurface"] == "view"]
        self.assertEqual([op["operationId"] for op in view], ["devtools.timezone.workbench"])

    def test_regex_keeps_both_operation_versions(self):
        rows = self.tools["regex-replace"]["sourcePlugins"]
        self.assertEqual(
            {(r["packageVersion"], r["sourceVersion"]) for r in rows},
            {("0.1.0", "0.2.0"), ("0.2.0", "0.3.0")},
        )

    def test_templates_have_unambiguous_operation_provenance(self):
        keys = set()
        for row in self.tools.values():
            for source in row.get("sourcePlugins", []):
                key = source["packageId"], source["packageVersion"], source["operationId"]
                self.assertNotIn(key, keys)
                keys.add(key)
                self.assertTrue((ROOT / source["manifest"]).is_file())
                self.assertNotIn("hostAccepted", source)

    def test_json_package_preserves_source_versions_and_refuses_replacement(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "docs").mkdir()
            (root / "docs/tools.json").write_bytes((ROOT / "docs/tools.json").read_bytes())
            (root / "LICENSE").write_text("test fixture", encoding="utf-8")
            module = root / "fixture.wasm"
            module.write_bytes(b"\x00asm\x01\x00\x00\x00")
            argv = ["package_json_file_compare.py", "--candidate", "98", "--module", str(module)]
            with (
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
                patch.object(package, "ROOT", root),
                patch.object(sys, "argv", argv),
                patch.object(package.subprocess, "check_output", side_effect=["a" * 40, ""]),
            ):
                package.main()
                candidate = root / "release/plugin-candidates/compare-json-file-0.1.0-candidate-98"
                receipt = candidate.with_name(candidate.name + "-verification.json")
                proof = inspect(candidate, receipt)
                self.assertFalse(proof["publisherSignatureVerified"])
                self.assertEqual(len(proof["operations"]), 3)
                for op in proof["operations"]:
                    self.assertEqual(op["toolVersion"], self.tools[op["sourceToolId"]]["sourceVersion"])
                initial = receipt.read_bytes()
                with self.assertRaises(SystemExit):
                    package.main()
                candidate.rename(candidate.with_name("preserved"))
                with self.assertRaises(SystemExit):
                    package.main()
                self.assertEqual(receipt.read_bytes(), initial)
