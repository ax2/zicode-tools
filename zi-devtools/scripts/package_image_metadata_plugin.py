"""Freeze an independent unsigned metadata candidate after real adapter conformance."""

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

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--proof", type=Path)
parser.add_argument("--candidate-name", default="image-metadata-0.1.0-candidate-01")
parser.add_argument("--verify-only", action="store_true")
args = parser.parse_args()
assert re.fullmatch(r"image-metadata-0\.1\.0-candidate-\d{2}", args.candidate_name)
destination = ROOT / "release/plugin-candidates" / args.candidate_name
receipt_path = Path(str(destination) + "-verification.json")
sha = lambda value: hashlib.sha256(value).hexdigest()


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
    assert sum(p["size"] for p in files) == receipt["totalBytes"]
    assert index_hash(files) == receipt["directoryIndexSha256"]
    print(json.dumps(dict(verified=True, files=len(files))))
    raise SystemExit()

assert args.proof, "Real production Worker/native proof is required"
proof = json.loads(args.proof.read_text(encoding="utf-8"))
wasm = ROOT / "target/wasm32-wasip1/plugin/zi-image-metadata-wasi.wasm"
binary = wasm.read_bytes()
assert proof["passed"] and proof["moduleSha256"] == sha(binary)
assert len(proof["rows"]) >= 40 and all(row["passed"] for row in proof["rows"])
assert any(
    row.get("nativeWasiByteIdentical")
    and row.get("fixture") == "palette-16m-pixels.png"
    and row["operation"] == "clean"
    and row["outputBytes"][0] > 32 * 1024 * 1024
    for row in proof["rows"]
)
assert len(binary) <= 2 * 1024 * 1024
assert not destination.exists() and not receipt_path.exists(), "Use a fresh immutable candidate"


# Read the actual module's memory section, rather than trusting build flags.
def uleb(data, offset):
    value = 0
    for shift in range(0, 35, 7):
        byte = data[offset]
        offset += 1
        value |= (byte & 127) << shift
        if not byte & 128:
            return value, offset
    raise ValueError("Invalid module integer")


assert binary[:8] == b"\0asm\x01\0\0\0"
cursor = 8
memory = None
while cursor < len(binary):
    section = binary[cursor]
    size, start = uleb(binary, cursor + 1)
    end = start + size
    assert end <= len(binary)
    if section == 5:
        count, at = uleb(binary, start)
        flags, at = uleb(binary, at)
        minimum, at = uleb(binary, at)
        maximum, at = uleb(binary, at)
        assert count == 1 and flags == 1 and at == end
        assert maximum == 640 * 1024 * 1024 // 65536 and minimum <= maximum
        memory = dict(minimumPages=minimum, maximumPages=maximum)
    cursor = end
assert memory is not None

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
        cwd=ROOT,
    )
)
packages = {p["id"]: p for p in metadata["packages"]}
nodes = {n["id"]: n for n in metadata["resolve"]["nodes"]}
pending = [p["id"] for p in packages.values() if p["name"] == "zi-image-metadata-wasi"]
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
        texts = [ROOT / "LICENSE"]
    assert texts, "Missing license text: " + package["name"]
    licenses.append((package, texts))

template = ROOT / "plugins/image-metadata"
manifest = json.loads((template / "plugin.json").read_text(encoding="utf-8"))
assert manifest["id"] == "com.zicode.devtools.image.metadata"
assert manifest["runtime"]["resourceOutputProfile"] == "resource.wasi.output.draft2"
assert {c["id"] for c in manifest["contributes"]["capabilities"]} == {
    "devtools.image.metadata.inspect",
    "devtools.image.metadata.clean",
}
contract = ROOT / "contracts/studio-image-metadata/1.0.0-preview.1/README.md"
assert contract.is_file()
destination.mkdir(parents=True)
for name in ["plugin.json", "output.schema.json", "README.md"]:
    shutil.copyfile(template / name, destination / name)
(destination / "runtime").mkdir()
shutil.copyfile(wasm, destination / "runtime/tools.wasm")
shutil.copyfile(contract, destination / "HOST-CONTRACT.md")
shutil.copyfile(ROOT / "LICENSE", destination / "LICENSE")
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
sources = ["Cargo.lock", "crates/zi-image-core/src/lib.rs", "crates/zi-image-core/src/metadata.rs"]
sources += [
    p.relative_to(ROOT).as_posix()
    for p in sorted((ROOT / "crates/zi-image-metadata-wasi").rglob("*"))
    if p.is_file()
]
dump(
    destination / "provenance.json",
    dict(
        sourceRevision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        dirty=True,
        builtAt=datetime.now(timezone.utc).isoformat(),
        signature="unsigned",
        sourceToolVersion="1.4.1",
        core="zi-image-core/0.1.0",
        adapter="zi-image-metadata-wasi/0.1.0",
        sources=[dict(path=p, sha256=sha((ROOT / p).read_bytes())) for p in sources],
        contractSha256=sha(contract.read_bytes()),
        preFreezeProofSha256=sha(args.proof.read_bytes()),
        conformanceVectors=len(proof["rows"]),
        memory=memory,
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
print(json.dumps(dict(candidate=str(destination), files=len(files), wasmBytes=len(binary), memory=memory)))
