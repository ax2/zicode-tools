"""Synthetic profile states. Never install a plugin or start Studio."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from observe import PLUGIN, references, snapshot


class ManualProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.profile = Path(tmp.name)
        self.plugins = self.profile / "data/plugins"
        self.plugins.mkdir(parents=True)
        self.write("profile.json", {"schemaVersion": 1, "kind": "zicode-isolated-desktop"})
        self.expected = {"plugin.json": hashlib.sha256(b"fixture").hexdigest()}

    def write(self, name, data):
        path = self.profile / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(json.dumps(data), encoding="utf8")

    def sample(self):
        return snapshot(self.profile, "test", "key", self.expected)

    def test_non_qa_inputs_rejected(self):
        self.write("profile.json", {"schemaVersion": 1, "kind": "regular"})
        with self.assertRaises(ValueError):
            self.sample()
        self.write("service.json", {"testOnly": False, "production": True})
        with self.assertRaises(ValueError):
            references(self.profile)

    def test_uninstalled_and_partial_install(self):
        self.assertEqual(self.sample()["publisher"], "absent")
        self.assertFalse(self.sample()["matches"])
        installed = self.plugins / "signed" / PLUGIN
        installed.mkdir(parents=True)
        (installed / "plugin.json").write_bytes(b"fixture")
        self.assertTrue(self.sample()["matches"])
        (installed / "unexpected").touch()
        self.assertFalse(self.sample()["matches"])

    def test_explicit_denial_and_other_identity(self):
        record = {"enabled": False, "permissions": {"resource.read": False},
                  "authorizationSource": {"kind": "signed", "identity": ["test", "key"]}}
        other = dict(record, permissions={}, authorizationSource={"kind": "developer"})
        self.write("data/plugins/registry.json", {"scenes": {
            "programming": {PLUGIN: record}, "finance": {PLUGIN: other}
        }})
        states = self.sample()["scenes"]
        self.assertIs(states["programming"]["resource.read"], False)
        self.assertTrue(states["programming"]["sameSigner"])
        self.assertIsNone(states["finance"]["resource.read"])
        self.assertFalse(states["finance"]["sameSigner"])

    def test_trust_and_revocation_are_separate_from_grants(self):
        for revoked, state in [(False, "trusted"), (True, "revoked")]:
            self.write("data/plugins/trust/publishers.json", {
                "publishers": {"test": {"publicKey": "key", "revoked": revoked}}
            })
            current = self.sample()
            self.assertEqual(current["publisher"], state)
            self.assertEqual(current["scenes"], {})
