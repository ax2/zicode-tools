"""Freeze production WASI only after real native/Worker conformance succeeds."""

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

from candidate_source import source_state

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = "com.zicode.devtools.regex-replace"
CAPABILITY = "devtools.regex.replace.resources"
PROFILE = "resource.wasi.regex.review.v1"
parser = argparse.ArgumentParser()
parser.add_argument("--candidate-name", default="regex-replace-0.2.0-candidate-01")
parser.add_argument("--proof", type=Path)
parser.add_argument("--verify-only", action="store_true")
args = parser.parse_args()
assert re.fullmatch(r"regex-replace-0\.2\.0-candidate-\d{2}", args.candidate_name)
destination = ROOT / "release/plugin-candidates" / args.candidate_name
receipt_path = Path(str(destination) + "-verification.json")


def sha(value):
    return hashlib.sha256(value).hexdigest()


def dump(path, value):
    path.write_bytes((json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())


def index():
    return [
        dict(path=f.relative_to(destination).as_posix(), size=f.stat().st_size, sha256=sha(f.read_bytes()))
        for f in sorted(destination.rglob("*"))
        if f.is_file()
    ]


if args.verify_only:
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    files = index()
    assert files == receipt["files"] and len(files) == receipt["fileCount"]
    assert sum(f["size"] for f in files) == receipt["totalBytes"]
    assert (
        sha(json.dumps(files, ensure_ascii=False, separators=(",", ":")).encode())
        == receipt["directoryIndexSha256"]
    )
    print(json.dumps(dict(verified=True, files=len(files))))
    raise SystemExit()

assert args.proof, "--proof must identify real native/Worker evidence"
proof = json.loads(args.proof.read_text(encoding="utf-8"))
wasm = ROOT / "target/wasm32-wasip1/plugin/zi-regex-replace-wasi.wasm"
assert proof["executionProfile"] == PROFILE, "Run verify_regex_resource.py with --execution-profile " + PROFILE
assert proof["passed"] and proof["moduleSha256"] == sha(wasm.read_bytes())
assert all(c["passed"] for c in proof["cases"]) and len(proof["cases"]) >= 40
assert not destination.exists() and not receipt_path.exists(), "Use a fresh immutable candidate"
# Resolve only the production adapter's dependency closure; include actual license
# texts without recording machine-specific Cargo source/cache paths in the package.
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
pending = [p["id"] for p in packages.values() if p["name"] == "zi-regex-replace-wasi"]
dependency_ids = set()
while pending:
    current = pending.pop()
    if current in dependency_ids:
        continue
    dependency_ids.add(current)
    pending.extend(nodes[current]["dependencies"])
licenses = []
for key in sorted(dependency_ids):
    package = packages[key]
    source = Path(package["manifest_path"]).parent
    texts = [
        f
        for f in source.iterdir()
        if f.is_file() and (f.name.startswith(("LICENSE", "COPYING", "NOTICE")) or f.name in ["UNLICENSE"])
    ]
    if package["name"].startswith("zi-") and not texts:
        texts = [ROOT / "LICENSE"]
    assert texts, "Missing license texts for " + package["name"]
    licenses.append((package, texts))

manifest = {
    "schemaVersion": 2,
    "id": PLUGIN,
    "name": "ZiDevTools Regex Review",
    "displayName": "ZiDevTools 正则匹配与替换",
    "description": "查看完整匹配明细、所选捕获组和替换结果，不改写输入文件。",
    "version": "0.2.0",
    "publisher": "zicode",
    "license": "MIT",
    "engines": {"zicode": ">=0.5.3 <1.0.0", "pluginApi": "^1.0.0"},
    "requiredProfiles": {
        PROFILE: "=1.0.0-preview.1",
        "output.schema.v1": "=1.0.0-rc.1",
        "resource.output.types.v1": "=1.0.0-preview.1",
        "resource.input.types.v1": "=1.0.0-preview.1",
        "tool.directory.v1": "=1.0.0-preview.1",
    },
    "activationEvents": ["onCapability:" + CAPABILITY],
    "runtime": {
        "wasi": "runtime/tools.wasm",
        "resourceInputProfile": "resource.wasi.input.draft2",
        "resourceOutputProfile": "resource.wasi.output.draft1",
    },
    "contributes": {
        "activities": [],
        "views": [],
        "commands": [],
        "piTools": [],
        "capabilities": [
            {
                "id": CAPABILITY,
                "title": "正则匹配与替换",
                "description": "粘贴原文和替换模板，或按顺序选择两个UTF-8文本文件，确认提供后填写正则并执行。最多1000条匹配；原文和完整结果各2MiB，模板64KiB，模式4096字节。不会改写原文件。",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "pattern": {
                            "type": "string",
                            "title": "正则表达式（最多4096 UTF-8字节）",
                            "maxLength": 4096,
                            "default": "(?P<name>\\p{L}+)-(\\d+)",
                        }
                    },
                    "required": ["pattern"],
                    "additionalProperties": False,
                },
                "outputSchema": {
                    "type": "object",
                    "properties": {
                        "ok": {"type": "boolean", "const": True},
                        "matches": {"type": "integer", "minimum": 0, "maximum": 1000},
                        "inputByteLength": {"type": "integer", "minimum": 0, "maximum": 2097152},
                        "outputByteLength": {"type": "integer", "minimum": 0, "maximum": 2097152},
                        "inputUnchanged": {"type": "boolean", "const": True},
                        "mimeType": {"type": "string", "const": "text/plain"},
                    },
                    "required": [
                        "ok",
                        "matches",
                        "inputByteLength",
                        "outputByteLength",
                        "inputUnchanged",
                        "mimeType",
                    ],
                    "additionalProperties": False,
                },
                "maxResultBytes": 262144,
                "executionProfile": PROFILE,
                "resourceInputMax": 2,
                "resourceInputMimeTypes": ["text/plain"],
                "directory": {
                    "categoryId": "text",
                    "aliases": ["regex replace", "正则替换", "捕获组替换", "文本替换预览"],
                    "description": "粘贴或选择原文、替换模板，确认提供后输入正则，预览完整结果；不改写原文件。",
                },
            }
        ],
    },
    "permissions": {
        "required": [
            {"name": "resource.read", "reason": "仅在明确确认后读取原文和替换模板两个文本资源快照。"}
        ],
        "optional": [],
    },
}
capability = manifest["contributes"]["capabilities"][0]
capability["description"] = (
    "先查看全部匹配位置与所选捕获组完整文本，再显式生成替换预览。原文2MiB、模板64KiB、模式4096UTF-8字节、最多1000条匹配；输入文件不修改。"
)
capability["inputSchema"] = {
    "type": "object",
    "properties": {
        "mode": {"type": "string", "title": "操作", "enum": ["Match details", "Replacement preview"]},
        "pattern": {"type": "string", "title": "正则表达式（最多4096 UTF-8字节）", "maxLength": 4096},
        "matchIndex": {
            "type": "integer",
            "title": "查看第几条匹配（从1开始）",
            "minimum": 1,
            "maximum": 1000,
            "default": 1,
        },
        "groupIndex": {
            "type": "integer",
            "title": "查看捕获组编号（0表示整条匹配）",
            "minimum": 0,
            "maximum": 2048,
            "default": 0,
        },
    },
    "required": ["mode", "pattern"],
    "additionalProperties": False,
}
common = {
    "ok": {"const": True, "type": "boolean"},
    "matches": {"type": "integer", "minimum": 0, "maximum": 1000},
    "inputByteLength": {"type": "integer", "minimum": 0, "maximum": 2097152},
    "inputUnchanged": {"const": True, "type": "boolean"},
    "resourceLabels": {
        "type": "array",
        "maxItems": 2,
        "items": {"type": "string", "enum": ["Matched text", "Captured text", "Replacement result"]},
    },
    "data": {
        "type": "object",
        "properties": {"text": {"type": "string", "maxLength": 229376}},
        "required": ["text"],
        "additionalProperties": False,
    },
}


def success(extra):
    props = {**common, **extra}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


span = {"type": "integer", "minimum": 0, "maximum": 2097152}
review = success(
    {
        "mode": {"type": "string", "const": "Match details"},
        "groupCount": {"type": "integer", "minimum": 1, "maximum": 2049},
        "selectedMatchIndex": {"type": "integer", "minimum": 1, "maximum": 1000},
        "selectedGroupIndex": {"type": "integer", "minimum": 0, "maximum": 2048},
        **{
            k: {"type": "boolean"}
            for k in ["selectedMatchAvailable", "selectedGroupExists", "selectedGroupParticipated"]
        },
        **{k: span for k in ["matchedByteStart", "matchedByteEnd", "capturedByteStart", "capturedByteEnd"]},
    }
)
replacement = success(
    {
        "mode": {"type": "string", "const": "Replacement preview"},
        "outputByteLength": span,
        "mimeType": {"type": "string", "const": "text/plain"},
    }
)
error = {
    "type": "object",
    "properties": {
        "ok": {"const": False, "type": "boolean"},
        "error": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "enum": ["INVALID_INPUT", "INPUT_TOO_LARGE"]},
                "message": {
                    "type": "string",
                    "enum": [
                        "模式最多4096字节、输入最多2MiB、替换模板最多64KiB",
                        "无法生成替换预览；请检查正则语法、1000条匹配上限及2MiB结果上限",
                        "输入文本和替换模板必须是有效UTF-8",
                        "调用结构无效或超出大小限制",
                        "调用结构或资源描述无效",
                        "输入资源超过该角色的大小限制",
                        "匹配编号须为1至1000，捕获组编号须为0至2048",
                        "无法预览匹配明细；请检查正则语法及1000条匹配上限",
                    ],
                },
            },
            "required": ["code", "message"],
            "additionalProperties": False,
        },
    },
    "required": ["ok", "error"],
    "additionalProperties": False,
}
capability["outputSchema"] = {"oneOf": [review, replacement, error]}
capability["directory"]["aliases"] += ["正则匹配与替换", "正则替换预览", "匹配明细", "捕获组预览"]
capability["directory"]["description"] = capability["description"]
templates = destination
templates.mkdir(parents=True)
dump(templates / "plugin.json", manifest)
dump(
    templates / "catalog.json",
    {
        "contract": "zicode.devtools-plugin/1.0.0-rc.1",
        "packageId": PLUGIN,
        "packageVersion": "0.2.0",
        "tools": [
            {
                "sourceToolId": "regex-replace",
                "sourceVersion": "0.3.0",
                "capabilityId": CAPABILITY,
                "title": "正则匹配与替换",
                "scope": manifest["contributes"]["capabilities"][0]["description"],
            }
        ],
    },
)
shutil.copyfile(ROOT / "contracts/studio-regex-review/1.0.0-preview.1/README.md", templates / "README.md")

(destination / "runtime").mkdir()
shutil.copyfile(wasm, destination / "runtime/tools.wasm")
shutil.copyfile(ROOT / "LICENSE", destination / "LICENSE")
license_rows = ["# Production dependencies\n"]
for package, texts in licenses:
    folder = destination / "licenses" / (package["name"] + "-" + package["version"])
    folder.mkdir(parents=True)
    for text in texts:
        shutil.copyfile(text, folder / text.name)
    license_rows.append(
        f"- {package['name']} {package['version']}: {package.get('license')}; see licenses/{folder.name}/"
    )
(destination / "THIRD_PARTY_NOTICES.md").write_bytes(("\n".join(license_rows) + "\n").encode())
contract = ROOT / "contracts/studio-regex-review/1.0.0-preview.1/README.md"
shutil.copyfile(contract, destination / "HOST-CONTRACT.md")
(destination / "NOTICE").write_bytes(
    b"ZiDevTools regex core and adapter (MIT); Rust regex, regex-automata, regex-syntax, aho-corasick, memchr, serde and serde_json retain their upstream licenses. WASI resource ABI only.\n"
)
dump(
    destination / "provenance.json",
    {
        **source_state(ROOT),
        "builtAt": datetime.now(timezone.utc).isoformat(),
        "signature": "unsigned",
        "core": "zi-regex-core/0.1.0",
        "adapter": "zi-regex-replace-wasi/0.2.0",
        "sourceToolVersion": "0.3.0",
        "sources": [
            {"path": name, "sha256": sha((ROOT / name).read_bytes())}
            for name in [
                "crates/zi-regex-core/src/lib.rs",
                "crates/zi-regex-core/src/replacement_literal.rs",
                "crates/zi-regex-core/src/replacement_engine.rs",
                "crates/zi-regex-core/src/match_details.rs",
                "crates/zi-regex-core/src/match_details_text.rs",
                "crates/zi-regex-core/Cargo.toml",
                "crates/zi-regex-replace-wasi/src/lib.rs",
                "crates/zi-regex-replace-wasi/src/main.rs",
                "crates/zi-regex-replace-wasi/src/review.rs",
                "crates/zi-regex-replace-wasi/Cargo.toml",
            ]
        ],
        "contractSha256": sha(contract.read_bytes()),
        "preFreezeProofSha256": sha(args.proof.read_bytes()),
        "conformanceCases": len(proof["cases"]),
        "executionProfile": PROFILE,
        "limits": {
            "fuel": 1000000000,
            "deadlineMs": 10000,
            "guestMemoryCeilingMiB": 256,
            "producerModuleMemoryMaximumMiB": 64,
            "textBytes": 2097152,
            "outputBytes": 2097152,
            "outputsMaximum": 2,
            "resultJsonBytes": 262144,
            "templateBytes": 65536,
            "patternBytes": 4096,
            "matches": 1000,
        },
    },
)
files = index()
dump(
    receipt_path,
    {
        "schemaVersion": 1,
        "pluginId": PLUGIN,
        "packageVersion": "0.2.0",
        "signatureVerified": False,
        "files": files,
        "fileCount": len(files),
        "totalBytes": sum(f["size"] for f in files),
        "directoryIndexSha256": sha(json.dumps(files, ensure_ascii=False, separators=(",", ":")).encode()),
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
print(json.dumps(dict(candidate=str(destination), files=len(files), wasmBytes=wasm.stat().st_size)))
