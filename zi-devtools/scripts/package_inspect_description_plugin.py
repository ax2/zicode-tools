"""New metadata-only package; never replace the frozen base or rebuild its WASM."""

if not __debug__:
    raise SystemExit("Packaging requires Python assertions")

import argparse
import hashlib
import json
import shutil
from pathlib import Path

R = Path(__file__).resolve().parents[1]
BASE = R / "release/plugin-candidates/inspect-0.1.2-candidate-01"
D = R / "release/plugin-candidates/inspect-0.1.3-candidate-01"
p = argparse.ArgumentParser()
p.add_argument("--verify-only", action="store_true")
a = p.parse_args()


def dump(p, v):
    p.write_bytes((json.dumps(v, ensure_ascii=False, indent=2) + "\n").encode())


def index(root):
    return [
        {
            "path": f.relative_to(root).as_posix(),
            "size": f.stat().st_size,
            "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
        }
        for f in sorted(root.rglob("*"))
        if f.is_file()
    ]


if a.verify_only:
    receipt = json.loads(Path(str(D) + "-verification.json").read_text(encoding="utf-8"))
    assert index(D) == receipt["files"]
    print(json.dumps({"verified": True, "files": len(receipt["files"])}))
    raise SystemExit()
assert not D.exists() and not Path(str(D) + "-verification.json").exists(), (
    "Never overwrite an immutable candidate"
)
base_index = index(BASE)
# Read the current description without changing the catalog or regenerating tracked files.
description = next(
    c
    for c in json.loads((R / "plugins/inspect/plugin.json").read_text(encoding="utf-8"))["contributes"][
        "capabilities"
    ]
    if c["id"] == "devtools.inspect.color.convert"
)["directory"]["description"]
shutil.copytree(BASE, D)
manifest = json.loads((D / "plugin.json").read_text(encoding="utf-8"))
assert manifest["version"] == "0.1.2"
manifest["version"] = "0.1.3"
next(c for c in manifest["contributes"]["capabilities"] if c["id"] == "devtools.inspect.color.convert")[
    "directory"
]["description"] = description
dump(D / "plugin.json", manifest)
from tool_directory import directory_snapshot

dump(D / "verification/tool-directory-snapshot.json", directory_snapshot(manifest))
catalog = json.loads((D / "catalog.json").read_text(encoding="utf-8"))
catalog["packageVersion"] = "0.1.3"
for tool in catalog["tools"]:
    if tool["sourceToolId"] == "color":
        tool["version"] = "1.0.3"
dump(D / "catalog.json", catalog)
dump(
    D / "provenance.json",
    {
        "packageId": manifest["id"],
        "packageVersion": "0.1.3",
        "baseCandidate": BASE.relative_to(R).as_posix(),
        "metadataOnlyChange": "Correct HEX input versus RGB/HSL output direction in tool.directory metadata.",
        "runtimeModuleReused": True,
        "runtimeWasmSha256": hashlib.sha256((D / "runtime/tools.wasm").read_bytes()).hexdigest(),
        "viewSha256": hashlib.sha256((D / "views/main.html").read_bytes()).hexdigest(),
        "baseRuntimeAndViewUnchanged": True,
        "signature": "unsigned",
        "historicalProofs": "Inherited verification files prove the unchanged runtime/View only; current manifest directory, install and Host acceptance require fresh evidence.",
    },
)
(D / "MIGRATION.md").write_bytes(
    b"# Inspect 0.1.2 to 0.1.3\n\nMetadata-only correction: color accepts HEX (#RGB/#RRGGBB), outputs RGB/HSL. RGB/HSL are not accepted inputs. Runtime, eight capabilities and tool.open View are byte-identical. Earlier proofs are historical runtime/View evidence, not acceptance of the new manifest. Frozen 0.1.2 retained.\n"
)
(D / "README.md").write_bytes(
    (D / "README.md").read_bytes()
    + "\n\n0.1.3目录更正：输入HEX（#RGB/#RRGGBB），查看RGB/HSL输出；不支持RGB/HSL输入。运行时与0.1.2相同，旧候选保留。\n".encode()
)
files = index(D)
dump(
    Path(str(D) + "-verification.json"),
    {
        "schemaVersion": 1,
        "pluginId": manifest["id"],
        "packageVersion": "0.1.3",
        "signatureVerified": False,
        "files": files,
        "fileCount": len(files),
        "totalBytes": sum(f["size"] for f in files),
        "directoryIndexSha256": hashlib.sha256(
            json.dumps(files, ensure_ascii=False, separators=(",", ":")).encode()
        ).hexdigest(),
        "directoryIndexEncoding": {
            "hash": "SHA-256",
            "encoding": "UTF-8",
            "content": "files array in listed order",
            "objectKeyOrder": ["path", "size", "sha256"],
            "ensureAscii": False,
            "separators": [",", ":"],
            "trailingNewline": False,
        },
    },
)
assert index(BASE) == base_index
assert (D / "runtime/tools.wasm").read_bytes() == (BASE / "runtime/tools.wasm").read_bytes()
assert (D / "views/main.html").read_bytes() == (BASE / "views/main.html").read_bytes()
print(
    json.dumps(
        {
            "candidate": str(D),
            "files": len(files),
            "oldCandidateUnchanged": True,
            "runtimeAndViewUnchanged": True,
        }
    )
)
