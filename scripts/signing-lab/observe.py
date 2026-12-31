"""Read-only snapshots for the manual Studio signed package check (#39)."""

import argparse
import base64
import hashlib
import json
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from history import inventory, pinned, require  # noqa: E402

PLUGIN = "com.zicode.devtools.regex-replace"
PACKAGE = "lab-regex-replace-0.zicode-plugin"


def read(path):
    return json.loads(path.read_bytes())


def references(lab):
    service = read(lab / "service.json")
    require(
        service["testOnly"] is True
        and service["production"] is False
        and service["vaultStopped"] is True,
        "Expected a stopped QA service",
    )
    entries = [p for p in read(lab / "packages.json") if p["file"] == PACKAGE]
    require(len(entries) == 1, "Expected one original regex fixture")
    entry = entries[0]
    key = service["testFingerprint"]
    require(
        entry["testOnly"] is True and entry["syntheticVersion"] is False
        and entry["signer"] == key,
        "Unexpected QA receipt",
    )
    path = lab / "test-only" / PACKAGE
    pinned(path, entry["hash"])
    with zipfile.ZipFile(path) as archive:
        manifest = archive.read("package.json")
        require(hashlib.sha256(manifest).hexdigest() == entry["manifestSha256"], "Manifest changed")
        package = json.loads(manifest)
        pub = package["publisher"]
        public = pub["publicKey"]
        require(
            pub["keyId"] == key == hashlib.sha256(base64.b64decode(public, validate=True)).hexdigest(),
            "Publisher mismatch",
        )
        files = {f["path"]: f["sha256"] for f in package["files"]}
        require(len(files) == len(package["files"]) == entry["files"] > 0, "Invalid file list")
        for name, expected in files.items():
            require(hashlib.sha256(archive.read(name)).hexdigest() == expected, "File changed")
        require(json.loads(archive.read("plugin.json"))["id"] == PLUGIN, "Wrong plugin")
    return key, public, files


def snapshot(profile, key, public, files):
    # Avoid following a junction from the isolated profile into another installation.
    def local(relative):
        path = profile / relative
        require(path.resolve().is_relative_to(profile.resolve()), "Path outside QA profile")
        return path

    require(read(local("profile.json")) == {
        "schemaVersion": 1, "kind": "zicode-isolated-desktop"
    }, "Expected isolated desktop profile")
    registry = local("data/plugins/registry.json")
    trust = local("data/plugins/trust/publishers.json")
    installed = local("data/plugins/signed/" + PLUGIN)
    publishers = read(trust)["publishers"] if trust.exists() else {}
    scenes = read(registry)["scenes"] if registry.exists() else {}
    disk = inventory(installed) if installed.exists() else {}
    state = "absent"
    if key in publishers:
        publisher = publishers[key]
        require(publisher["publicKey"] == public, "Stored publisher mismatch")
        state = "revoked" if publisher["revoked"] else "trusted"
    result = {}
    for name in ("programming", "finance"):
        record = scenes.get(name, {}).get(PLUGIN)
        if record is None:
            continue
        source = record.get("authorizationSource") or {}
        result[name] = {
            "enabled": record["enabled"],
            "resource.read": record["permissions"].get("resource.read"),
            "sameSigner": source.get("kind") == "signed" and source.get("identity") == [key, public],
        }
    return dict(publisher=state, trustEntries=len(publishers), installedFiles=len(disk),
                expected=len(files), matches=disk == files, scenes=result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path, help="Completed replay's current directory")
    parser.add_argument("profile", type=Path, help="Separate isolated Studio QA profile")
    parser.add_argument("--watch", type=int, default=0, metavar="SECONDS")
    args = parser.parse_args()
    if not 0 <= args.watch <= 1800:
        parser.error("--watch must be between 0 and 1800 seconds")
    ref = references(args.lab)
    previous = None
    end = time.monotonic() + args.watch
    while True:
        current = snapshot(args.profile, *ref)
        if current != previous:
            print(json.dumps(dict(observed=datetime.now(timezone.utc).isoformat(), **current)), flush=True)
            previous = current
        if time.monotonic() >= end:
            break
        time.sleep(0.8)


if __name__ == "__main__":
    main()
