"""Freeze independently verifiable Markdown bytes only after real Worker/native checks."""

if not __debug__:
    raise SystemExit("Packaging requires Python assertions")

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--proof", type=Path)
parser.add_argument("--candidate-name", default="markdown-0.1.1-candidate-02")
parser.add_argument("--verify-only", action="store_true")
args = parser.parse_args()
assert re.fullmatch(r"markdown-0\.1\.[01]-candidate-\d{2}", args.candidate_name)
destination = root / "release/plugin-candidates" / args.candidate_name
receipt_path = Path(str(destination) + "-verification.json")
sha = lambda data: hashlib.sha256(data).hexdigest()


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def inventory():
    return [
        dict(path=p.relative_to(destination).as_posix(), size=p.stat().st_size, sha256=sha(p.read_bytes()))
        for p in sorted(destination.rglob("*"))
        if p.is_file()
    ]


def index_hash(files):
    return sha(json.dumps(files, ensure_ascii=False, separators=(",", ":")).encode())


if args.verify_only:
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    files = inventory()
    assert files == receipt["files"] and len(files) == receipt["fileCount"]
    assert (
        sum(p["size"] for p in files) == receipt["totalBytes"]
        and index_hash(files) == receipt["directoryIndexSha256"]
    )
    print(json.dumps(dict(verified=True, files=len(files))))
    raise SystemExit()
assert args.proof, "Production Worker/native conformance proof is required"
proof = json.loads(args.proof.read_text(encoding="utf-8"))
wasm = root / "target/wasm32-wasip1/plugin/zi-markdown-wasi.wasm"
binary = wasm.read_bytes()
assert proof["passed"] and proof["module"]["sha256"] == sha(binary) and len(binary) <= 2 * 1024 * 1024
assert proof["module"]["memories"][0]["maximumPages"] == 4096
assert all(row["passed"] for row in proof["rows"])
rows = {row["fixture"]: row for row in proof["rows"]}
for name in [
    "empty.md",
    "bom-only.md",
    "structures.md",
    "unsafe.md",
    "exact-2m.md",
    "bom-exact-2m.md",
    "expanded-2m.md",
    "exact-events.md",
    "unknown.bin",
    "source.html",
    "mislabelled.png",
]:
    assert (
        rows[name]["nativeWasiByteIdentical"]
        and rows[name]["independentStructureChecks"]
        and rows[name]["durationSeconds"] < 10
    )
assert rows["expanded-2m.md"]["outputBytes"][0] > 10 * 1024 * 1024
for name in [
    "over-events.md",
    "over-2m.md",
    "invalid-utf8.md",
    "bad-options.md",
    "bad-resource-hash",
    "bad-module-hash",
    "wrong-execution",
    "wrong-output",
    "no-output",
]:
    assert rows[name]["passed"] and not rows[name].get("ok", False)
for name in [
    "draft-bom-only.md",
    "draft-pasted-bom.md",
    "draft-double-bom.md",
    "loaded-double-bom.md",
    "edited-loaded-bom.md",
    "draft-edited-to-bound.md",
    "explicit-file-bom.md",
]:
    assert rows[name]["nativeWasiByteIdentical"] and rows[name]["passed"]
for name in ["invalid-source-mode.md", "null-source-mode.md"]:
    assert rows[name]["passed"] and rows[name]["ok"] is False
assert not destination.exists() and not receipt_path.exists(), "Use a fresh immutable candidate"
template = root / "plugins/markdown"
manifest = json.loads((template / "plugin.json").read_text(encoding="utf-8"))
assert manifest["id"] == "com.zicode.devtools.markdown" and manifest["version"] == "0.1.1"
assert args.candidate_name.startswith("markdown-" + manifest["version"] + "-")
assert manifest["runtime"]["resourceOutputProfile"] == "resource.wasi.output.draft1"
assert manifest["contributes"]["capabilities"][0]["id"] == "devtools.markdown.render"
assert "resourceInputMimeTypes" not in manifest["contributes"]["capabilities"][0]
readme = (template / "README.md").read_text(encoding="utf-8")
assert "`com.zicode.devtools.markdown` " + manifest["version"] in readme
assert "`markdown` 1.0.2" in readme and "`1.0.0-preview.2`" in readme
contract = root / "contracts/studio-markdown/1.0.0-preview.2/README.md"
assert contract.is_file()
metadata = json.loads(
    subprocess.check_output(
        [
            "cargo",
            "metadata",
            "--offline",
            "--locked",
            "--format-version",
            "1",
            "--filter-platform",
            "wasm32-wasip1",
        ],
        cwd=root,
    )
)
packages = {p["id"]: p for p in metadata["packages"]}
nodes = {n["id"]: n for n in metadata["resolve"]["nodes"]}
pending = [p["id"] for p in packages.values() if p["name"] == "zi-markdown-wasi"]
closure = set()
while pending:
    item = pending.pop()
    if item not in closure:
        closure.add(item)
        pending.extend(nodes[item]["dependencies"])
licenses = []
for key in sorted(closure):
    package = packages[key]
    source = Path(package["manifest_path"]).parent
    texts = [
        p
        for p in source.iterdir()
        if p.is_file() and (p.name.startswith(("LICENSE", "COPYING", "NOTICE")) or p.name == "UNLICENSE")
    ]
    if package["name"].startswith("zi-") and not texts:
        texts = [root / "LICENSE"]
    assert texts, "Missing license text: " + package["name"]
    licenses.append((package, texts))
destination.mkdir(parents=True)
for name in ["plugin.json", "output.schema.json", "README.md"]:
    shutil.copyfile(template / name, destination / name)
(destination / "runtime").mkdir()
shutil.copyfile(wasm, destination / "runtime/tools.wasm")
shutil.copyfile(contract, destination / "HOST-CONTRACT.md")
shutil.copyfile(root / "LICENSE", destination / "LICENSE")
notices = ["# Production dependencies\n"]
for package, texts in licenses:
    folder = destination / "licenses" / (package["name"] + "-" + package["version"])
    folder.mkdir(parents=True)
    for text in texts:
        shutil.copyfile(text, folder / text.name)
    notices.append(
        f"- {package['name']} {package['version']}: {package.get('license')}; see licenses/{folder.name}/"
    )
(destination / "THIRD_PARTY_NOTICES.md").write_text("\n".join(notices) + "\n", encoding="utf-8")
sources = ["Cargo.toml", "Cargo.lock", "src/markdown_preview.rs"]
for crate in ["zi-markdown-core", "zi-markdown-wasi"]:
    sources += [
        p.relative_to(root).as_posix() for p in sorted((root / "crates" / crate).rglob("*")) if p.is_file()
    ]
sources += [
    "scripts/sync_markdown_plugin.py",
    "scripts/package_markdown_plugin.py",
    "plugins/markdown/plugin.json",
]
dump(
    destination / "provenance.json",
    dict(
        sourceRevision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
        dirty=True,
        builtAt=datetime.now(timezone.utc).isoformat(),
        signature="unsigned",
        sourceToolVersion="1.0.2",
        core="zi-markdown-core/0.1.0",
        adapter="zi-markdown-wasi/0.1.0",
        sources=[dict(path=p, sha256=sha((root / p).read_bytes())) for p in sources],
        contractSha256=sha(contract.read_bytes()),
        preFreezeProofSha256=sha(args.proof.read_bytes()),
        conformanceVectors=len(proof["rows"]),
        memory=proof["module"]["memories"],
        installedHostAcceptance=False,
    ),
)
files = inventory()
dump(
    receipt_path,
    dict(
        schemaVersion=1,
        pluginId=manifest["id"],
        packageVersion=manifest["version"],
        signatureVerified=False,
        files=files,
        fileCount=len(files),
        totalBytes=sum(p["size"] for p in files),
        directoryIndexSha256=index_hash(files),
        directoryIndexEncoding=dict(
            hash="SHA-256",
            encoding="UTF-8",
            content="files array in listed order",
            objectKeyOrder=["path", "size", "sha256"],
            ensureAscii=False,
            separators=[",", ":"],
            trailingNewline=False,
        ),
    ),
)
print(
    json.dumps(
        dict(candidate=str(destination), files=len(files), wasmBytes=len(binary), vectors=len(proof["rows"]))
    )
)
