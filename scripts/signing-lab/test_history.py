"""Offline checks, using no Vault, repository credentials or personal files."""

import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import distribution
import history


class DistributionTests(unittest.TestCase):
    def test_remote_annotated_and_lightweight_tags(self):
        a, b = "a" * 40, "b" * 40
        rows = f"{b}\trefs/tags/v1^{{}}\n{a}\trefs/tags/v1\n{a}\trefs/tags/v2"
        self.assertEqual(distribution.references(rows), {"v1": b, "v2": a})
        with self.assertRaises(ValueError):
            distribution.references("NOT-A-COMMIT\trefs/tags/v1")

    def test_missing_tag_or_unavailable_tree_stays_incomplete(self):
        releases = [dict(tag="missing", assets=[]), dict(tag="present", assets=[])]
        with (
            patch.object(distribution, "pages", side_effect=[releases, []]),
            patch.object(
                distribution, "output", return_value="a" * 40 + "\trefs/tags/present"
            ),
            patch.object(
                distribution,
                "source",
                side_effect=distribution.subprocess.CalledProcessError(1, "git"),
            ),
        ):
            with patch("builtins.print"):
                report = distribution.audit("zicode-tools", Path("."))
        self.assertEqual(report["summary"]["missing"], ["missing", "present"])
        self.assertEqual(report["summary"]["checked"], 0)

    def test_exact_ids_are_not_filename_leads(self):
        ids = ["json-object", "json-file", "time-zone", "timezone", "regex-replace"]
        blobs = ["b" + str(i) for i in range(len(ids))]
        tree = "".join(
            f"100644 blob {b}\ttests/{i}/plugin.json\0" for i, b in enumerate(blobs)
        )
        tree += "100644 blob x\tarchive.ZICODE-PLUGIN\0"
        files = [json.dumps({"id": distribution.PREFIX + n}) for n in ids]
        with patch.object(distribution, "output", side_effect=[tree, *files]):
            report = distribution.source(Path("."), "a" * 40, {})
        self.assertEqual(set(report["manifests"].values()), distribution.IDS)
        self.assertEqual(report["containers"], ["archive.ZICODE-PLUGIN"])
        self.assertIsNone(distribution.manifest_id("{"))
        self.assertEqual(
            distribution.file_leads(["zh-CN.js", "plugin.json"]), ["plugin.json"]
        )


def identity(index):
    value = bytes([index]) * 32
    return [hashlib.sha256(value).hexdigest(), base64.b64encode(value).decode()]


def registry(stage):
    result = {"version": 1, "scenes": {}}
    if stage != "issue":
        result["authorizationMigrated"] = True
    for scene in ("programming", "finance"):
        grants = {}
        for name, perm in history.PERMISSIONS.items():
            on = scene == "programming" and stage != "retired"
            row = {
                "enabled": on,
                "permissions": {perm: on} if perm and stage != "retired" else {},
            }
            if stage != "issue":
                changed = stage in ("review", "retired") and scene == "programming"
                row["authorizationSource"] = {
                    "kind": "signed",
                    "identity": identity(2 if changed else 1),
                }
            grants[distribution.PREFIX + name] = row
        result["scenes"][scene] = grants
    return result


class MigrationTests(unittest.TestCase):
    def test_refuse_unknown_installer_or_fixture(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            installer = root / "foreign.exe"
            installer.write_bytes(b"not a Studio installer")
            with patch.object(history.subprocess, "run") as run:
                with self.assertRaises(ValueError):
                    history.unpack(root, installer, installer)
                run.assert_not_called()
            with self.assertRaises(ValueError):
                history.check_legacy(root)
            self.assertFalse((root / "extractor").exists())

    def test_old_registry_cannot_already_contain_migration_data(self):
        d = registry("issue")
        history.check_registry(d, "issue")
        d["scenes"]["finance"][distribution.PREFIX + "timezone"][
            "authorizationSource"
        ] = None
        with self.assertRaises(ValueError):
            history.check_registry(d, "reopen")

    def test_permissions_and_signers_per_scene(self):
        def check(d, stage):
            history.check_registry(d, stage, identity(1)[0], identity(2)[0])

        for stage in ("migrate", "switch", "review", "retired"):
            check(registry(stage), stage)
        with self.assertRaises(ValueError):
            check(registry("review"), "switch")
        for scene, field, value in [
            ("finance", "enabled", True),
            ("programming", "permissions", {}),
            (
                "programming",
                "authorizationSource",
                {"kind": "signed", "identity": [identity(2)[0], identity(1)[1]]},
            ),
        ]:
            doc = registry("review")
            doc["scenes"][scene][distribution.PREFIX + "regex-replace"][field] = value
            with self.assertRaises(ValueError):
                check(doc, "review")
        doc = registry("retired")
        doc["scenes"]["finance"][distribution.PREFIX + "json-object"]["permissions"] = {
            "pi.tools.register": False
        }
        with self.assertRaises(ValueError):
            check(doc, "retired")
