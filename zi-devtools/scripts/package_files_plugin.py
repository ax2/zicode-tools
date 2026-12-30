"""Create an immutable unsigned local candidate from this repository only."""

if not __debug__:
    raise SystemExit("Packaging requires Python assertions")

import argparse
import base64
import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

root = Path(__file__).resolve().parents[1]
source = root / "plugins/files"
pl = argparse.ArgumentParser(description=__doc__)
pl.add_argument(
    "--stream-candidate", metavar="NN", help="Build the streaming contract as a new 0.2.0 candidate."
)
args = pl.parse_args()
if args.stream_candidate is not None and (
    len(args.stream_candidate) != 2
    or not args.stream_candidate.isascii()
    or not args.stream_candidate.isdigit()
):
    pl.error("--stream-candidate requires two digits")
stream = args.stream_candidate is not None
candidate_name = "files-0.2.0-candidate-" + args.stream_candidate if stream else "files-0.1.0-candidate-02"
candidate = root / "release/plugin-candidates" / candidate_name
assert not candidate.exists() and not Path(str(candidate) + "-verification.json").exists(), (
    "Candidate already exists; preserve its bytes."
)
wasm = root / "target/wasm32-wasip1/plugin/zi-files-wasi.wasm"
native = root / "target/debug/zi-files-wasi.exe"
assert wasm.is_file() and native.is_file()
manifest = json.loads((source / "plugin.json").read_text(encoding="utf-8"))
if stream:
    manifest["version"] = "0.2.0"
    manifest["requiredProfiles"]["resource.wasi.file-digest-stream.v1"] = "=1.0.0-preview.1"
revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=root))
scope = "确认授权1–4项文件快照，合计不超过32MiB；按输入顺序计算SHA-256/SHA-512并可比较一个预期摘要。实际资源和执行预算仍待Host验证；原生64项、进度、文件引用及报告接力未完成。"
if stream:
    scope = "Windows 本机经确认可流式校验1–64个普通文件，逐项计算SHA-256/SHA-512。普通资源输入继续支持原4项及32 MiB快照契约。候选待Studio接入验收。"
catalog = {
    "contract": "zicode.devtools-plugin/1.0.0-rc.1",
    "packageId": manifest["id"],
    "packageVersion": manifest["version"],
    "source": {"revision": revision, "dirty": dirty},
    "requiredProfiles": manifest["requiredProfiles"],
    "tools": [
        {
            "sourceToolId": "files",
            "toolId": "devtools.files.hash",
            "capabilityId": "devtools.files.hash",
            "version": "1.2.0",
            "status": "candidate",
            "profile": "resource.wasi.input.draft2",
            "title": "文件摘要校验",
            "scope": scope,
        }
    ],
    "deliveryStatus": "unsigned_provider_candidate_not_host_accepted",
}
cases = []
for name, files, expected in [
    ("empty", [b""], ""),
    ("abc", [b"abc"], ""),
    ("mixed", [b"abc", b"", bytes(range(256))], hashlib.sha256(b"abc").hexdigest().upper()),
    ("sha512", [b"abc"], hashlib.sha512(b"abc").hexdigest()),
    ("mismatch", [b"abc"], "0" * 64),
    ("chunk-boundary", [bytes(range(256)) * 257], ""),
]:
    input_value = {"expected": expected} if expected else {}
    request = {
        "capabilityId": "devtools.files.hash",
        "input": input_value,
        "filesBase64": [base64.b64encode(b).decode() for b in files],
    }
    rows = [
        {
            "index": i,
            "bytes": len(b),
            "sha256": hashlib.sha256(b).hexdigest(),
            "sha512": hashlib.sha512(b).hexdigest(),
            "matches": None
            if not expected
            else (hashlib.sha256(b).hexdigest() if len(expected) == 64 else hashlib.sha512(b).hexdigest())
            == expected.lower(),
        }
        for i, b in enumerate(files)
    ]
    expected_value = {"ok": True, "schemaVersion": 2, "material": "file-integrity-report-list", "files": rows}
    result = json.loads(subprocess.check_output([str(native)], input=json.dumps(request).encode(), cwd=root))
    assert result == expected_value, name
    cases.append({"id": name, **request, "nativeExpected": expected_value})
for name, value in [("invalid-expected", {"expected": "xyz"}), ("unexpected-field", {"extra": True})]:
    request = {"capabilityId": "devtools.files.hash", "input": value, "filesBase64": ["YWJj"]}
    result = json.loads(subprocess.check_output([str(native)], input=json.dumps(request).encode(), cwd=root))
    assert result["ok"] is False
    cases.append({"id": name, **request, "nativeExpected": result})
candidate.mkdir(parents=True)
(candidate / "runtime").mkdir()
if stream:
    (candidate / "plugin.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
else:
    shutil.copyfile(source / "plugin.json", candidate / "plugin.json")
shutil.copyfile(wasm, candidate / "runtime/tools.wasm")
shutil.copyfile(root / "LICENSE", candidate / "LICENSE")


def dump(name, value):
    (candidate / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


dump("catalog.json", catalog)
dump("fixtures.json", {"schemaVersion": 1, "cases": cases})
dump(
    "provenance.json",
    {
        "sourceRevision": revision,
        "dirty": dirty,
        "builtAt": datetime.now(timezone.utc).isoformat(),
        "adapter": "zi-files-wasi/0.1.0",
        "core": "zi-files-core/0.1.0",
        "signature": "unsigned",
        "wasmTarget": "wasm32-wasip1",
        "profile": "plugin",
    },
)
(candidate / "README.md").write_text("# 文件摘要校验候选\n\n" + scope + "\n", encoding="utf-8")
(candidate / "NOTICE").write_text(
    "ZiDevTools files adapter, MIT; sha2, serde, serde_json and base64 retain upstream licenses. Unsigned local candidate.\n",
    encoding="utf-8",
)
rows = [
    {
        "path": p.relative_to(candidate).as_posix(),
        "size": p.stat().st_size,
        "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
    }
    for p in sorted(p for p in candidate.rglob("*") if p.is_file())
]
index = hashlib.sha256(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
receipt = {
    "schemaVersion": 1,
    "pluginId": manifest["id"],
    "packageVersion": manifest["version"],
    "signatureVerified": False,
    "files": rows,
    "fileCount": len(rows),
    "totalBytes": sum(row["size"] for row in rows),
    "directoryIndexSha256": index,
    "directoryIndexEncoding": {
        "hash": "SHA-256",
        "encoding": "UTF-8",
        "content": "files array in listed order",
        "objectKeyOrder": ["path", "size", "sha256"],
        "ensureAscii": False,
        "separators": [",", ":"],
        "trailingNewline": False,
    },
}
candidate.with_name(candidate.name + "-verification.json").write_text(
    json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
print(
    json.dumps(
        {"candidate": str(candidate), "cases": len(cases), "wasmBytes": wasm.stat().st_size},
        ensure_ascii=False,
    )
)
