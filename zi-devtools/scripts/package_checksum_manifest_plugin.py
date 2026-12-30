"""Freeze an unsigned manifest-review candidate; never overwrite earlier evidence."""

if not __debug__:
    raise SystemExit("Packaging requires Python assertions")

import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

R = Path(__file__).resolve().parents[1]
D = R / "release/plugin-candidates/checksum-manifest-0.1.0-candidate-01"
ID = "com.zicode.devtools.checksum-manifest"
CAP = "devtools.checksum-manifest.review"


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


assert not D.exists() and not Path(str(D) + "-verification.json").exists(), (
    "Immutable candidate already exists"
)
schema = {
    "type": "object",
    "properties": {
        "manifest": {"type": "string", "title": "SHA256SUMS 清单内容", "maxLength": 32768},
        "files": {
            "type": "array",
            "title": "已计算的文件名与 SHA-256（JSON 数组）",
            "maxItems": 64,
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "maxLength": 32768},
                    "sha256": {"type": "string", "minLength": 64, "maxLength": 64},
                },
                "required": ["name", "sha256"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["manifest", "files"],
    "additionalProperties": False,
}
description = "只核对明确提供的清单文本及文件名/SHA-256；不会打开文件或检查目录。未提供摘要标记为未提供，不推断磁盘缺失。清单最多64项/32KiB，请求及结果48KiB。"
manifest = {
    "schemaVersion": 2,
    "id": ID,
    "name": "ZiDevTools Checksum Manifest",
    "displayName": "ZiDevTools 校验清单",
    "description": description,
    "version": "0.1.0",
    "publisher": "zicode",
    "license": "MIT",
    "engines": {"zicode": ">=0.5.3 <1.0.0", "pluginApi": "^1.0.0"},
    "requiredProfiles": {"tool.directory.v1": "=1.0.0-preview.1", "output.schema.v1": "=1.0.0-rc.1"},
    "activationEvents": ["onCapability:" + CAP],
    "runtime": {"wasi": "runtime/tools.wasm"},
    "contributes": {
        "activities": [],
        "views": [],
        "commands": [],
        "piTools": [],
        "capabilities": [
            {
                "id": CAP,
                "title": "SHA256SUMS 清单核对",
                "description": description,
                "inputSchema": schema,
                "maxResultBytes": 49152,
                "directory": {
                    "categoryId": "files",
                    "aliases": ["checksum", "SHA256SUMS", "校验清单"],
                    "description": description,
                },
            }
        ],
    },
    "permissions": {"required": [], "optional": []},
}
cases = []


def add(name, text, files, expected=None, error=None):
    inp = {"manifest": text, "files": files}
    request = {"pluginId": ID, "sceneId": "programming", "capabilityId": CAP, "commandId": None, "input": inp}
    response = json.loads(
        subprocess.check_output(
            [str(R / "target/debug/zi-manifest-wasi.exe")],
            input=json.dumps(request, ensure_ascii=False).encode(),
        )
    )
    if error:
        assert response["ok"] is False and response["error"]["code"] == error, (name, response)
    else:
        assert response["ok"] is True, (name, response)
        assert json.loads(response["data"]["text"]) == {"schemaVersion": 1, "entries": expected}, (
            name,
            response,
            expected,
        )
    cases.append({"id": name, "capabilityId": CAP, "input": inp, "nativeExpected": response})


def row(name, hash, status):
    return {"name": name, "expected": hash.lower(), "status": status}


a = "a" * 64
b = "b" * 64
add("match-case", f"{a.upper()}  A.txt\n", [{"name": "a.TXT", "sha256": a}], [row("A.txt", a, "match")])
add("mismatch", f"{a}  a.txt\n", [{"name": "a.txt", "sha256": b}], [row("a.txt", a, "mismatch")])
add("not-provided", f"{a}  未提供.txt\n", [], [row("未提供.txt", a, "not_provided")])
add(
    "crlf-blank",
    f"\r\n{a}  中文 文件.txt\r\n\r\n",
    [{"name": "中文 文件.txt", "sha256": a}],
    [row("中文 文件.txt", a, "match")],
)
add(
    "64-entries",
    "".join(f"{a}  {i}.txt\n" for i in range(64)),
    [],
    [row(f"{i}.txt", a, "not_provided") for i in range(64)],
)
longname = "x" * (32768 - 67)
add("32k-manifest", f"{a}  {longname}\n", [], [row(longname, a, "not_provided")])
for name, text in [
    ("empty", ""),
    ("path", f"{a}  ../secret\n"),
    ("device", f"{a}  CON.txt\n"),
    ("duplicate", f"{a}  A\n{b}  a\n"),
    ("bad-hash", "bad  a.txt\n"),
    ("65-entries", "".join(f"{a}  {i}.txt\n" for i in range(65))),
    ("over-manifest", f"{a}  " + ("x" * 32703)),
]:
    add(name, text, [], error="INVALID_MANIFEST")
add("provided-path", f"{a}  a\n", [{"name": "../a", "sha256": a}], error="INVALID_INPUT")
add(
    "provided-duplicate",
    f"{a}  a\n",
    [{"name": "A", "sha256": a}, {"name": "a", "sha256": a}],
    error="INVALID_INPUT",
)
T = D
T.mkdir(parents=True)
dump(T / "plugin.json", manifest)
dump(
    T / "catalog.json",
    {
        "contract": "zicode.devtools-plugin/1.0.0-rc.1",
        "packageId": ID,
        "packageVersion": "0.1.0",
        "tools": [
            {
                "sourceToolId": "checksum-manifest",
                "sourceVersion": "1.0.0",
                "capabilityId": CAP,
                "title": "SHA256SUMS 清单核对",
                "scope": description,
            }
        ],
    },
)
dump(T / "fixtures.json", {"schemaVersion": 1, "independentSemanticAssertions": True, "cases": cases})
(T / "README.md").write_text(
    "# SHA256SUMS 清单核对\n\n"
    + description
    + "\n\n这是完整文件工作流的计算候选。Studio 文件快照/同目录边界、实际缺失和读取错误、清单生成/安全另存尚未接入，不计完整迁移。与原生共用 zi-files-core；不依赖兄弟仓库源码或 EXE，不含权限、凭据或网络接口。\n",
    encoding="utf-8",
)
(D / "runtime").mkdir()
shutil.copyfile(R / "target/wasm32-wasip1/plugin/zi-manifest-wasi.wasm", D / "runtime/tools.wasm")
shutil.copyfile(R / "LICENSE", D / "LICENSE")
(D / "NOTICE").write_text(
    "ZiDevTools checksum manifest adapter and zi-files-core (MIT). serde, serde_json and sha2 retain upstream MIT/Apache-compatible licenses. No native executable or private configuration is included.\n",
    encoding="utf-8",
)
dump(
    D / "provenance.json",
    {
        "sourceRevision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=R, text=True).strip(),
        "dirty": True,
        "builtAt": datetime.now(timezone.utc).isoformat(),
        "core": "zi-files-core/0.1.0",
        "adapter": "zi-manifest-wasi/0.1.0",
        "signature": "unsigned",
        "limits": {
            "deadlineMs": 5000,
            "fuel": 10000000,
            "memoryMiB": 64,
            "requestBytes": 49152,
            "resultBytes": 49152,
        },
    },
)
files = [
    {
        "path": p.relative_to(D).as_posix(),
        "size": p.stat().st_size,
        "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
    }
    for p in sorted(D.rglob("*"))
    if p.is_file()
]
dump(
    Path(str(D) + "-verification.json"),
    {
        "schemaVersion": 1,
        "pluginId": ID,
        "packageVersion": "0.1.0",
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
print(
    json.dumps(
        {"candidate": str(D), "fixtures": len(cases), "wasmBytes": (D / "runtime/tools.wasm").stat().st_size}
    )
)
