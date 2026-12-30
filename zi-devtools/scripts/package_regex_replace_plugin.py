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

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = "com.zicode.devtools.regex-replace"
CAPABILITY = "devtools.regex.replace.resources"
PROFILE = "resource.wasi.regex.replace.v1"
parser = argparse.ArgumentParser()
parser.add_argument("--candidate-name", default="regex-replace-0.1.0-candidate-02")
parser.add_argument("--proof", type=Path)
parser.add_argument("--verify-only", action="store_true")
args = parser.parse_args()
assert re.fullmatch(r"regex-replace-0\.1\.0-candidate-\d{2}", args.candidate_name)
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
    "name": "ZiDevTools Regex Replace",
    "displayName": "ZiDevTools 正则替换",
    "description": "预览两个已确认UTF-8文本资源的正则替换结果，不改写输入文件。",
    "version": "0.1.0",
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
                "title": "正则替换预览",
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
                "maxResultBytes": 1024,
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
capability["outputSchema"] = {
    "oneOf": [
        capability["outputSchema"],
        {
            "type": "object",
            "properties": {
                "ok": {"type": "boolean", "const": False},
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
                            ],
                        },
                    },
                    "required": ["code", "message"],
                    "additionalProperties": False,
                },
            },
            "required": ["ok", "error"],
            "additionalProperties": False,
        },
    ]
}
templates = destination
templates.mkdir(parents=True)
dump(templates / "plugin.json", manifest)
dump(
    templates / "catalog.json",
    {
        "contract": "zicode.devtools-plugin/1.0.0-rc.1",
        "packageId": PLUGIN,
        "packageVersion": "0.1.0",
        "tools": [
            {
                "sourceToolId": "regex-replace",
                "sourceVersion": "0.2.0",
                "capabilityId": CAPABILITY,
                "title": "正则替换预览",
                "scope": manifest["contributes"]["capabilities"][0]["description"],
            }
        ],
    },
)
(templates / "README.md").write_bytes(
    """# 正则替换预览

工具目录搜索“正则替换”，打开“正则替换预览”。默认直接粘贴原文和替换模板，点击“确认提供文本”；也可切换“选择文件”，选择两个UTF-8文本文件：第一项为原文，第二项为替换模板。界面会明确显示角色，可用上下箭头调整顺序；调整后需要重新确认共享。确认后填写正则表达式，再点击执行工具。打开工具、编辑文本和选择文件不会自动执行。切换输入方式保留当前挂载工具中的粘贴草稿；关闭工具或重启不承诺保留该临时草稿。

例：原文文件内容为“甲-7🙂乙-42”，模板文件内容为“${name}:$2”，正则为“(?P<name>\\p{L}+)-(\\d+)”，结果为“甲:7🙂乙:42”。支持$0、$1、${name}和$$；不存在或未匹配的捕获组展开为空字符串。空模板表示删除匹配。原文和模板均允许空文件。正则采用原生工具相同的Rust regex语义，不支持回溯引用和环视。

原文与完整输出各最多2MiB，模板64KiB，模式4096 UTF-8字节，最多1000条匹配。超出匹配/结果上限或无效UTF-8时整次拒绝，不发布截断的部分结果。成功后小结果信息显示匹配数、输入/输出字节数，完整文本作为独立派生资源提供；点击预览可在只读文本区查看并全选最多2MiB结果。原始资源摘要和字节是保存的依据，浏览器文本区的换行规范化不代表原始字节发生改变。保存需要另行确认，不会覆盖原文件。

生产模块是同仓zi-regex-core共享算法构建的WASI，没有原生EXE委托、兄弟仓源码依赖或HTTP旁路。需要新的精确协商资源执行profile，普通计算预算不变。本机unsigned目录候选，冻结收据在候选目录外；候选不等于Host验收，实际验收范围见独立交付记录。独立版源工具仍在开发，不据此声称独立版完整交互已经完成；复杂正则还受计算预算约束。
""".encode()
)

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
contract = ROOT / "contracts/studio-regex-replace/1.0.0-preview.1/README.md"
shutil.copyfile(contract, destination / "HOST-CONTRACT.md")
(destination / "NOTICE").write_bytes(
    b"ZiDevTools regex core and adapter (MIT); Rust regex, regex-automata, regex-syntax, aho-corasick, memchr, serde and serde_json retain their upstream licenses. WASI resource ABI only.\n"
)
dump(
    destination / "provenance.json",
    {
        "sourceRevision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "dirty": True,
        "builtAt": datetime.now(timezone.utc).isoformat(),
        "signature": "unsigned",
        "core": "zi-regex-core/0.1.0",
        "adapter": "zi-regex-replace-wasi/0.1.0",
        "sourceToolVersion": "0.2.0",
        "sources": [
            {"path": name, "sha256": sha((ROOT / name).read_bytes())}
            for name in [
                "crates/zi-regex-core/src/lib.rs",
                "crates/zi-regex-core/src/replacement_literal.rs",
                "crates/zi-regex-replace-wasi/src/lib.rs",
                "crates/zi-regex-replace-wasi/src/main.rs",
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
        "packageVersion": "0.1.0",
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
