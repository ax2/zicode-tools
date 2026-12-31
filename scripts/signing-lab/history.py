"""Frozen inputs and invariants for the Studio 0.7.2 migration test."""

import base64
import hashlib
import json
import shutil
import subprocess

SETUP = "e1b7219e7002b3911876838914be8d61dc9adfa1a0228267d47f73492ad7af3c"
OLD_EXE = "8830afd884492eca8153d877a828a592c915cb031f0ecdffdd68ad5ac34a892e"
TOOLS = {
    "7z.exe": "bb01856d2733130c4ab11c24b102963f18c55d8da331cba117e2b46255f6d99f",
    "7z.dll": "aa5c209fe2eb088dc13532fa81b0c8e5d3837343a67688c9e5ff00b640e130d2",
}
LEGACY_INDEX = "cb271ce96c2ff52a00976081880f6329280c82df889b8000ae6a7227be709715"
LEGACY_TREE = "9348cdb369c0f53ddaab37ad9a1a0949e9bdb86e153d342bb15246c9056bc34f"
PERMISSIONS = {
    "json-object": "pi.tools.register",
    "regex-replace": "resource.read",
    "time-zone": None,
    "timezone": None,
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def pinned(file, expected):
    require(digest(file) == expected, "Unrecognized QA input: " + file.name)


def unpack(workspace, setup, tool):
    pinned(setup, SETUP)
    # Run only the two frozen 7-Zip files, never the NSIS installer.
    binary = workspace / "extractor"
    binary.mkdir()
    require(tool.name.lower() == "7z.exe", "7z.exe required")
    for name, value in TOOLS.items():
        shutil.copyfile(tool.parent / name, binary / name)
        pinned(binary / name, value)
    dest = workspace / "studio-072"
    dest.mkdir()
    subprocess.run(
        [str(binary / "7z.exe"), "x", str(setup), "-o" + str(dest), "-y"],
        cwd=binary,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    pinned(dest / "zicode-studio-desktop.exe", OLD_EXE)
    return dest


def inventory(root):
    files = {}

    def visit(folder):
        require(
            not folder.is_symlink() and not folder.is_junction(), "Linked directory"
        )
        for f in folder.iterdir():
            if f.is_dir():
                visit(f)
            else:
                require(f.is_file() and not f.is_symlink(), "Expected regular file")
                files[f.relative_to(root).as_posix()] = digest(f)

    visit(root)
    return files


def check_legacy(root):
    files = inventory(root)
    require(
        hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
        == LEGACY_TREE,
        "Not the frozen 0.1.0 QA archive",
    )
    return files


def stage_legacy(source, dest):
    # No caller-supplied user profile, executable or signing key is accepted.
    index = source / "packages.json"
    pinned(index, LEGACY_INDEX)
    original = source / "original/data/plugins"
    files = check_legacy(original)
    dest.mkdir()
    packs = [x for x in json.loads(index.read_bytes()) if x["i"] == 0]
    require(
        len(packs) == 4 and {x["n"] for x in packs} == set(PERMISSIONS),
        "Invalid legacy set",
    )
    (dest / "test-only").mkdir()
    for item in packs:
        path = dest / "test-only" / item["file"]
        shutil.copyfile(source / item["file"], path)
        pinned(path, item["hash"])
    (dest / "packages.json").write_text(json.dumps(packs), encoding="utf8")
    shutil.copytree(original, dest / "plugins")
    require(files == check_legacy(dest / "plugins"), "Changed legacy archive")


def check_registry(document, stage, original=None, target=None):
    """An old grant can stay on disk at switch but must never authorize a new key."""
    old = stage in ("issue", "reopen")
    require(document.get("version") == 1, "unexpected registry version")
    require(
        ("authorizationMigrated" not in document)
        if old
        else document.get("authorizationMigrated") is True,
        "migration flag",
    )
    scenes = document["scenes"]
    require(set(scenes) == {"programming", "finance"}, "scene mismatch")
    for scene, items in scenes.items():
        require(len(items) == len(PERMISSIONS), "plugin count")
        for name, perm in PERMISSIONS.items():
            item = items["com.zicode.devtools." + name]
            revoked = stage in ("revoke", "retired")
            enabled = scene == "programming" and not revoked
            require(item["enabled"] is enabled, "activation mismatch")
            require(
                item["permissions"]
                == ({perm: enabled} if perm and not revoked else {}),
                "permission mismatch",
            )
            if old:
                require("authorizationSource" not in item, "pre-migrated fixture")
                continue
            src = item["authorizationSource"]
            key, pub = src["identity"]
            expected = (
                original
                if scene == "finance" or stage in ("migrate", "persist", "switch")
                else target
            )
            require(
                src["kind"] == "signed"
                and key
                == expected
                == hashlib.sha256(base64.b64decode(pub, validate=True)).hexdigest(),
                "signer mismatch",
            )
