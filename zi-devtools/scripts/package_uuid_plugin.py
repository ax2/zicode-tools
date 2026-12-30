"""Package the real UUID generator, never the deterministic conformance example."""

if not __debug__:
    raise SystemExit("Packaging requires Python assertions")

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path

R = Path(__file__).resolve().parents[1]
ID = "com.zicode.devtools.uuid"
CAP = "devtools.uuid.generate"
p = argparse.ArgumentParser()
p.add_argument("--candidate-name", default="uuid-0.1.0-candidate-01")
p.add_argument("--verify-only", action="store_true")
args = p.parse_args()
assert re.fullmatch(r"uuid-0\.1\.0-candidate-\d{2}", args.candidate_name)
D = R / "release/plugin-candidates" / args.candidate_name


def dump(path, v):
    path.write_bytes((json.dumps(v, ensure_ascii=False, indent=2) + "\n").encode())


def index():
    return [
        {
            "path": p.relative_to(D).as_posix(),
            "size": p.stat().st_size,
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
        }
        for p in sorted(D.rglob("*"))
        if p.is_file()
    ]


if args.verify_only:
    receipt = json.loads(Path(str(D) + "-verification.json").read_text(encoding="utf-8"))
    files = index()
    assert (
        files == receipt["files"]
        and len(files) == receipt["fileCount"]
        and sum(f["size"] for f in files) == receipt["totalBytes"]
    )
    assert (
        hashlib.sha256(json.dumps(files, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
        == receipt["directoryIndexSha256"]
    )
    print(json.dumps({"verified": True, "files": len(files)}))
    raise SystemExit()
assert not D.exists() and not Path(str(D) + "-verification.json").exists(), (
    "Choose a fresh immutable candidate"
)
native = R / ("target/release/zi-uuid-wasi.exe" if os.name == "nt" else "target/release/zi-uuid-wasi")
wasm = R / "target/wasm32-wasip1/plugin/zi-uuid-wasi.wasm"
test_wasm = R / "target/wasm32-wasip1/plugin/examples/uuid_vectors.wasm"
assert wasm.read_bytes() != test_wasm.read_bytes()


def invoke(input):
    wire = {"pluginId": ID, "sceneId": "programming", "capabilityId": CAP, "commandId": None, "input": input}
    return json.loads(subprocess.check_output([str(native)], input=json.dumps(wire).encode()))


def validate(value):
    assert re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", value)
    parsed = uuid.UUID(value)
    assert parsed.version == 4 and parsed.variant == uuid.RFC_4122 and str(parsed) == value


samples = []
for _ in range(32):
    result = invoke({})
    assert result["ok"] and result["error"] is None
    validate(result["data"]["text"])
    samples.append(result["data"]["text"])
assert len(set(samples)) == 32
negative = []
for name, input in [
    ("caller-seed", {"seed": 42}),
    ("caller-count", {"count": 1}),
    ("caller-entropy", {"bytes": [0] * 16}),
    ("unknown-property", {"path": "not-read"}),
    ("array-input", []),
    ("null-input", None),
    ("string-input", "not-read"),
]:
    result = invoke(input)
    assert result["ok"] is False and result["data"] is None and result["error"]["code"] == "INVALID_INPUT"
    negative.append({"id": name, "input": input, "nativeExpected": result, "hostRejects": True})
schema = {"type": "object", "properties": {}, "additionalProperties": False}
description = "点击执行生成一个随机UUID v4，无需参数；使用WASI安全随机接口，不接受调用者种子，随机源失败时不返回固定或种子结果。"
cap = {
    "id": CAP,
    "title": "生成 UUID v4",
    "description": description,
    "inputSchema": schema,
    "maxResultBytes": 1024,
    "directory": {
        "categoryId": "data",
        "aliases": ["UUID", "GUID", "UUIDv4", "随机标识符", "唯一标识符"],
        "description": description,
    },
}
manifest = {
    "schemaVersion": 2,
    "id": ID,
    "name": "ZiDevTools UUID",
    "displayName": "ZiDevTools UUID",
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
        "capabilities": [cap],
        "commands": [],
        "piTools": [
            {
                "name": "devtools_uuid_generate",
                "title": cap["title"],
                "description": description,
                "capability": CAP,
                "inputSchema": schema,
            }
        ],
    },
    "permissions": {
        "required": [],
        "optional": [{"name": "pi.tools.register", "reason": "允许将UUID生成注册到本机AI工具目录。"}],
    },
}
catalog = {
    "contract": "zicode.devtools-plugin/1.0.0-rc.1",
    "packageId": ID,
    "packageVersion": "0.1.0",
    "tools": [
        {
            "sourceToolId": "uuid",
            "sourceVersion": "1.0.2",
            "capabilityId": CAP,
            "title": cap["title"],
            "scope": "生成一个随机UUID v4；无输入、无调用者种子，随机源失败明确返回错误。",
        }
    ],
}
templates = D
templates.mkdir(parents=True)
dump(templates / "plugin.json", manifest)
dump(templates / "catalog.json", catalog)
dump(
    templates / "fixtures.json",
    {
        "schemaVersion": 1,
        "positive": {
            "input": {},
            "repetitions": 32,
            "assertions": [
                "canonical lowercase hyphenated UUID",
                "version=4",
                "RFC variant",
                "no repeats in this sample only",
            ],
            "nativeGeneratedSamples": samples,
            "comparison": "Random native/WASI outputs are not expected to be byte-identical. Fixed formatting parity is separately checked using a conformance example never packaged.",
        },
        "negative": negative,
    },
)
(templates / "README.md").write_bytes(
    """# UUID v4

Studio工具页搜索“UUID”，打开“生成 UUID v4”后点击执行。无需填写参数。结果为小写带连字符的UUIDv4，可使用Studio已有结果复制/选择功能。打开工具不会自动生成；每次主动执行使用新的安全随机数据。UUID是标识符，不声明绝对无碰撞或随机性认证。

原生与WASI共用zi-uuid-core：使用getrandom填充16字节，uuid::Builder设置版本/variant位。原生使用系统随机源，WASI使用random_get；当前Studio默认安全RNG每上下文随机初始化。无固定种子、时间戳/计数器或随机源失败回退。不接受种子、数量、字节等输入字段，失败返回INTERNAL_ERROR而不生成结果。

原5秒/10M fuel/64MiB预算不变，请求48KiB、结果1024字节。包内仅生产生成器；固定字节向量验收example不打包。没有文件/网络/进程/持久状态、模型调用或任务创建；可选Pi注册须另授权。unsigned本机候选，不发布。其他平台和正式签名另记，不能替代当前Windows验收。
""".encode()
)
(D / "runtime").mkdir()
shutil.copyfile(wasm, D / "runtime/tools.wasm")
shutil.copyfile(R / "LICENSE", D / "LICENSE")
(D / "NOTICE").write_bytes(
    b"ZiDevTools UUID adapter and core (MIT); uuid 1.26.1, getrandom 0.3.4, cfg-if, wasi, serde and serde_json retain upstream licenses. Uses standard WASI random_get, no native executable or conformance example included.\n"
)
dump(
    D / "provenance.json",
    {
        "sourceRevision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=R, text=True).strip(),
        "dirty": True,
        "builtAt": datetime.now(timezone.utc).isoformat(),
        "core": "zi-uuid-core/0.1.0",
        "adapter": "zi-uuid-wasi/0.1.0",
        "sourceToolVersion": "1.0.2",
        "entropy": "getrandom/0.3.4; WASI Preview1 random_get",
        "conformanceExamplePackaged": False,
        "signature": "unsigned",
        "limits": {
            "deadlineMs": 5000,
            "fuel": 10000000,
            "memoryMiB": 64,
            "requestBytes": 49152,
            "resultBytes": 1024,
        },
    },
)
files = index()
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
        {
            "candidate": str(D),
            "files": len(files),
            "wasmBytes": wasm.stat().st_size,
            "nativeGeneratedSamples": len(samples),
            "negativeCases": len(negative),
            "conformanceExamplePackaged": False,
        }
    )
)
