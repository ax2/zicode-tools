"""Freeze an independent random-string plugin with production WASI only."""

if not __debug__:
    raise SystemExit("Packaging requires Python assertions")

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

R = Path(__file__).resolve().parents[1]
ID = "com.zicode.devtools.random"
p = argparse.ArgumentParser()
p.add_argument("--candidate-name", default="random-0.1.0-candidate-01")
p.add_argument("--verify-only", action="store_true")
a = p.parse_args()
assert re.fullmatch(r"random-0\.1\.0-candidate-\d{2}", a.candidate_name)
D = R / "release/plugin-candidates" / a.candidate_name


def dump(path, value):
    path.write_bytes((json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())


def index():
    return [
        {
            "path": f.relative_to(D).as_posix(),
            "size": f.stat().st_size,
            "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
        }
        for f in sorted(D.rglob("*"))
        if f.is_file()
    ]


if a.verify_only:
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
assert not D.exists() and not Path(str(D) + "-verification.json").exists(), "Use a fresh immutable candidate"
native = R / ("target/release/zi-random-wasi.exe" if os.name == "nt" else "target/release/zi-random-wasi")
wasm = R / "target/wasm32-wasip1/plugin/zi-random-wasi.wasm"
default_alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_"


def wire(mode, fields):
    return {
        "pluginId": ID,
        "sceneId": "programming",
        "capabilityId": "devtools.random." + mode,
        "commandId": None,
        "input": fields,
    }


def invoke(mode, fields):
    return json.loads(
        subprocess.check_output(
            [str(native)], input=json.dumps(wire(mode, fields), ensure_ascii=False).encode(), timeout=5
        )
    )


def expected(fields):
    chars = sorted(set(fields.get("alphabet", default_alphabet)))
    state = int(fields.get("seed", "42"))
    mask = (1 << 64) - 1
    rows = []
    for _ in range(fields.get("count", 5)):
        row = ""
        for _ in range(fields.get("length", 24)):
            state = (state + 0x9E3779B97F4A7C15) & mask
            z = state
            z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & mask
            z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & mask
            row += chars[(z ^ (z >> 31)) % len(chars)]
        rows.append(row)
    return rows


positive = [
    ("defaults", {}),
    ("minimum", {"length": 1, "count": 1, "alphabet": "ab", "seed": "0"}),
    ("original-vector", {"length": 8, "count": 2, "alphabet": "cbaabc", "seed": "42"}),
    ("maximum-u64", {"length": 20, "count": 3, "alphabet": "abc", "seed": "18446744073709551615"}),
    ("leading-zero-seed", {"length": 10, "count": 2, "seed": "00042"}),
    ("above-js-safe-integer", {"length": 16, "count": 3, "seed": "9007199254740993"}),
    ("unicode-sorted-deduplicated", {"length": 48, "count": 3, "alphabet": "😃😀字a字😀", "seed": "7"}),
    ("escaped-characters", {"length": 64, "count": 3, "alphabet": '"\\', "seed": "99"}),
    ("maximum-length", {"length": 256, "count": 1}),
    ("maximum-count", {"length": 1, "count": 100}),
    (
        "all-256-characters",
        {"length": 256, "count": 1, "alphabet": "".join(chr(v) for v in range(0x1F600, 0x1F700))},
    ),
    ("rejection-129", {"length": 256, "count": 2, "alphabet": "".join(chr(v) for v in range(0x400, 0x481))}),
]
negative = [
    ("length-zero", {"length": 0}, True),
    ("length-too-large", {"length": 257}, True),
    ("count-zero", {"count": 0}, True),
    ("count-too-large", {"count": 101}, True),
    ("length-fraction", {"length": 1.5}, True),
    ("length-string", {"length": "24"}, True),
    ("alphabet-empty", {"alphabet": ""}, False),
    ("one-distinct-character", {"alphabet": "aaaa"}, False),
    ("space", {"alphabet": "a b"}, False),
    ("control", {"alphabet": "a\nb"}, False),
    ("unicode-space", {"alphabet": "a\u2003b"}, False),
    ("257-distinct", {"alphabet": "".join(chr(v) for v in range(0x400, 0x501))}, False),
    ("seed-overflow", {"seed": "18446744073709551616"}, False),
    ("seed-negative", {"seed": "-1"}, False),
    ("seed-empty", {"seed": ""}, False),
    ("seed-plus", {"seed": "+1"}, False),
    ("seed-fraction", {"seed": "1.5"}, False),
    ("seed-spaces", {"seed": " 42"}, False),
    ("seed-numeric", {"seed": 42}, True),
    ("seed-null", {"seed": None}, True),
    ("unknown-field", {"private": "not-echoed"}, True),
    ("null-input", None, True),
    ("array-input", [], True),
]
fixtures = []
for mode in ["seeded", "secure"]:
    for name, fields in positive:
        result = invoke(mode, fields)
        assert result["ok"] and result["error"] is None
        values = json.loads(result["data"]["text"])["values"]
        assert len(values) == fields.get("count", 5)
        assert all(
            len(v) == fields.get("length", 24) and set(v) <= set(fields.get("alphabet", default_alphabet))
            for v in values
        )
        if mode == "seeded":
            assert values == expected(fields)
        fixtures.append(
            {
                "id": mode + "-" + name,
                "capabilityId": "devtools.random." + mode,
                "input": fields,
                "ok": True,
                "nativeExpected": result if mode == "seeded" else None,
                "hostRejects": False,
            }
        )
    for name, fields, host_rejects in negative:
        result = invoke(mode, fields)
        assert not result["ok"] and result["data"] is None and result["error"]["code"] == "INVALID_INPUT"
        assert "not-echoed" not in json.dumps(result)
        fixtures.append(
            {
                "id": mode + "-" + name,
                "capabilityId": "devtools.random." + mode,
                "input": fields,
                "ok": False,
                "nativeExpected": result,
                "hostRejects": host_rejects,
            }
        )
properties = {
    "length": {"type": "integer", "title": "每条长度", "minimum": 1, "maximum": 256, "default": 24},
    "count": {"type": "integer", "title": "生成数量", "minimum": 1, "maximum": 100, "default": 5},
    "alphabet": {
        "type": "string",
        "title": "字符集（去重后2–256个非空白字符）",
        "maxLength": 8192,
        "default": default_alphabet,
    },
    "seed": {"type": "string", "title": "测试种子（安全模式忽略）", "maxLength": 20, "default": "42"},
}
schema = {"type": "object", "properties": properties, "additionalProperties": False}
caps = []
for mode, title, description in [
    (
        "secure",
        "安全随机字符串",
        "使用系统安全随机源生成字符串；seed不参与生成。长度1–256、数量1–100，字符集去重排序后2–256个非空白、非控制字符。",
    ),
    (
        "seeded",
        "可复现随机字符串",
        "相同参数和种子生成相同测试数据；不得用作密码或令牌。种子为0至18446744073709551615的十进制文本，保留全部64位。",
    ),
]:
    caps.append(
        {
            "id": "devtools.random." + mode,
            "title": title,
            "description": description,
            "inputSchema": schema,
            "maxResultBytes": 131072,
            "directory": {
                "categoryId": "data",
                "aliases": ["random", "随机", "随机字符串", "seed", "测试数据", "随机种子"],
                "description": description,
            },
        }
    )
manifest = {
    "schemaVersion": 2,
    "id": ID,
    "name": "ZiDevTools 随机字符串",
    "displayName": "ZiDevTools 随机字符串",
    "description": "安全随机与明确非安全的可复现测试字符串；完整长度、数量、字符集和u64种子范围。",
    "version": "0.1.0",
    "publisher": "zicode",
    "license": "MIT",
    "engines": {"zicode": ">=0.5.3 <1.0.0", "pluginApi": "^1.0.0"},
    "requiredProfiles": {"tool.directory.v1": "=1.0.0-preview.1", "output.schema.v1": "=1.0.0-rc.1"},
    "activationEvents": ["onCapability:" + c["id"] for c in caps],
    "runtime": {"wasi": "runtime/tools.wasm"},
    "contributes": {
        "activities": [],
        "views": [],
        "commands": [],
        "capabilities": caps,
        "piTools": [
            {
                "name": "devtools_random_" + mode,
                "title": c["title"],
                "description": c["description"],
                "capability": c["id"],
                "inputSchema": schema,
            }
            for mode, c in zip(["secure", "seeded"], caps)
        ],
    },
    "permissions": {
        "required": [],
        "optional": [{"name": "pi.tools.register", "reason": "允许将随机字符串注册到本机AI工具目录。"}],
    },
}
templates = D
templates.mkdir(parents=True)
dump(templates / "plugin.json", manifest)
dump(
    templates / "catalog.json",
    {
        "contract": "zicode.devtools-plugin/1.0.0-rc.1",
        "packageId": ID,
        "packageVersion": "0.1.0",
        "tools": [
            {
                "sourceToolId": "random",
                "sourceVersion": "1.0.2",
                "capabilityId": c["id"],
                "title": c["title"],
                "scope": c["description"],
            }
            for c in caps
        ],
    },
)
dump(
    templates / "fixtures.json",
    {
        "schemaVersion": 1,
        "independentImplementation": "Python original SplitMix64 and scalar-sorted alphabet; secure output validated by shape and membership, never exact-byte comparison.",
        "cases": fixtures,
    },
)
(templates / "README.md").write_bytes(
    """# 随机字符串

工具页搜索“随机”，选择“安全随机字符串”或“可复现随机字符串”。参数均可省略：长度24、数量5、默认64字符集、种子42。需要自定义时填写后点击执行；打开不会自动生成。结果JSON包含模式说明和values数组，可用Studio已有选择/复制功能。安全模式忽略种子。种子模式用于测试数据，不得用作密码或令牌；种子按十进制文本传输，最大18446744073709551615不会被JavaScript浮点数舍入。

长度1–256、数量1–100，字符集按Unicode标量排序去重后2–256个非空白/非控制字符；支持非BMP字符。输入字符集最多8192字符/32768 UTF-8字节，请求48KiB。原生与WASI共享zi-random-core，原种子SplitMix64序列保留；安全模式使用getrandom/WASI random_get，缓冲取数并拒绝偏置尾区，随机源失败不返回部分结果或种子回退。

使用现有output.schema.v1公开结果预算131072字节覆盖最大生成范围；原5秒、10M fuel、64MiB不变。最大Unicode或转义结果在手动工具页完整返回。Studio已保存结果接力有独立64KiB文本上限：超限时生成结果仍可显示和选择，不能据此声称已保存/可接力。不自动保存、调用模型或访问文件/网络/进程；可选Pi注册另授权。unsigned本机候选，不发布；其他平台与签名不作为本机可用阻挡。
""".encode()
)
(D / "runtime").mkdir()
shutil.copyfile(wasm, D / "runtime/tools.wasm")
shutil.copyfile(R / "LICENSE", D / "LICENSE")
(D / "NOTICE").write_bytes(
    b"ZiDevTools random core/adapter (MIT); getrandom 0.3.4, cfg-if, wasi, serde and serde_json retain upstream licenses. Production WASI random_get only, no native EXE, credentials, model or network delegation.\n"
)
dump(
    D / "provenance.json",
    {
        "sourceRevision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=R, text=True).strip(),
        "dirty": True,
        "builtAt": datetime.now(timezone.utc).isoformat(),
        "core": "zi-random-core/0.1.0",
        "adapter": "zi-random-wasi/0.1.0",
        "sourceToolVersion": "1.0.2",
        "entropy": "getrandom/0.3.4; WASI Preview1 random_get; buffered rejection sampling",
        "seededAlgorithm": "original SplitMix64; decimal u64 transport",
        "signature": "unsigned",
        "limits": {
            "deadlineMs": 5000,
            "fuel": 10000000,
            "memoryMiB": 64,
            "requestBytes": 49152,
            "resultBytes": 131072,
            "alphabetCodePoints": 8192,
            "alphabetUtf8Bytes": 32768,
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
            "fixtures": len(fixtures),
        }
    )
)
