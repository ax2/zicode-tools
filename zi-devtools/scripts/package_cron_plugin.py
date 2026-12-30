"""Package the shared Cron core adapter; existing candidates are immutable.

Build zi-cron-wasi with --release and --target wasm32-wasip1 --profile plugin first.
No scheduler is created or consulted. All fixture reference times are explicit.
"""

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
parser = argparse.ArgumentParser()
parser.add_argument("--candidate-name", default="cron-0.1.0-candidate-02")
parser.add_argument("--verify-only", action="store_true")
args = parser.parse_args()
if not re.fullmatch(r"cron-0\.1\.0-candidate-[0-9]{2}", args.candidate_name):
    parser.error("Expected cron-0.1.0-candidate-NN")
D = R / "release/plugin-candidates" / args.candidate_name
ID = "com.zicode.devtools.cron"
CAP = "devtools.cron.preview"


def dump(path, value):
    path.write_bytes((json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())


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
    actual = index()
    assert actual == receipt["files"]
    assert len(actual) == receipt["fileCount"]
    assert sum(f["size"] for f in actual) == receipt["totalBytes"]
    assert (
        hashlib.sha256(json.dumps(actual, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
        == receipt["directoryIndexSha256"]
    )
    print(json.dumps({"verified": True, "files": len(actual)}))
    raise SystemExit()
assert not D.exists() and not Path(str(D) + "-verification.json").exists(), (
    "Immutable candidate exists; choose a fresh candidate"
)
cases = []
native = R / ("target/release/zi-cron-wasi.exe" if os.name == "nt" else "target/release/zi-cron-wasi")


def add(
    name,
    expression,
    reference="2026-01-01T00:00:00Z",
    first=None,
    count=None,
    error=False,
    input_override=None,
):
    request = {
        "pluginId": ID,
        "sceneId": "programming",
        "capabilityId": CAP,
        "commandId": None,
        "input": input_override
        if input_override is not None
        else {"expression": expression, "reference": reference},
    }
    response = json.loads(
        subprocess.check_output([str(native)], input=json.dumps(request, ensure_ascii=False).encode())
    )
    assert response["ok"] is (not error), (name, response)
    if not error:
        report = json.loads(response["data"]["text"])
        times = report["next"]
        assert 1 <= len(times) <= 10
        parsed = [datetime.fromisoformat(t) for t in times]
        start = datetime.fromisoformat(reference.strip().replace("Z", "+00:00"))
        assert all(t > start for t in parsed) and parsed == sorted(set(parsed))
        if first:
            assert times[0] == first, (name, times[0], first)
        if count is not None:
            assert len(times) == count, (name, len(times), count)
    else:
        assert response["error"]["code"] == "INVALID_INPUT"
    cases.append({"id": name, "capabilityId": CAP, "input": request["input"], "nativeExpected": response})


add("every-minute", "* * * * *", first="2026-01-01T00:01:00+00:00", count=10)
add(
    "weekdays-offset",
    "*/15 9-10 * * 1-5",
    "2026-09-25T10:45:00+08:00",
    first="2026-09-28T09:00:00+08:00",
    count=10,
)
add(
    "ranges-list",
    "0,30 9-10 * * 1-5",
    "2026-09-25T10:30:00+08:00",
    first="2026-09-28T09:00:00+08:00",
    count=10,
)
add("leap-day", "0 0 29 2 *", first="2028-02-29T00:00:00+00:00", count=1)
add("century-not-leap", "0 0 29 2 *", "2100-01-01T00:00:00Z", first="2104-02-29T00:00:00+00:00", count=1)
add("century-leap", "0 0 29 2 *", "1999-12-31T00:00:00Z", first="2000-02-29T00:00:00+00:00", count=2)
add("sunday-zero", "0 0 * * 0", first="2026-01-04T00:00:00+00:00")
add("sunday-seven", "0 0 * * 7", first="2026-01-04T00:00:00+00:00")
add("dom-dow-union", "0 0 1 * 1", first="2026-01-05T00:00:00+00:00")
add("weekday-filter", "0 0 * * 1", first="2026-01-05T00:00:00+00:00")
add("start-step", "5/20 0 * * *", "2026-01-01T00:05:00Z", first="2026-01-01T00:25:00+00:00")
add("fractional-reference", "* * * * *", "2026-01-01T00:00:59.999+05:45", first="2026-01-01T00:01:00+05:45")
add("negative-offset", "0 0 * * *", "2026-01-01T23:59:59-03:30", first="2026-01-02T00:00:00-03:30")
add("year-rollover", "0 0 * * *", "2026-12-31T23:59:59+14:00", first="2027-01-01T00:00:00+14:00")
add("minute-59", "*/59 * * * *", "2026-01-01T00:58:00Z", first="2026-01-01T00:59:00+00:00")
add("dense-after-day-end", "* * * * *", "2026-01-01T23:59:59Z", first="2026-01-02T00:00:00+00:00")
add("max-expression-bytes", "* * * * *" + " " * 1015, first="2026-01-01T00:01:00+00:00")
add("max-reference-bytes", "* * * * *", "2026-01-01T00:00:00Z" + " " * 80, first="2026-01-01T00:01:00+00:00")
for name, expression in [
    ("empty", ""),
    ("four-fields", "0 0 * *"),
    ("six-fields", "0 0 * * * *"),
    ("zero-step", "*/0 * * * *"),
    ("minute-range", "60 * * * *"),
    ("hour-range", "0 24 * * *"),
    ("day-range", "0 0 0 * *"),
    ("month-range", "0 0 * 13 *"),
    ("weekday-range", "0 0 * * 8"),
    ("reverse-range", "0 0 3-1 * *"),
    ("month-name", "0 0 * JAN *"),
    ("weekday-name", "0 0 * * MON"),
    ("last-day", "0 0 L * *"),
    ("empty-list-item", "0,,2 * * * *"),
    ("multiple-step", "*/2/3 * * * *"),
    ("step-overflow", "*/4294967296 * * * *"),
    ("impossible-date", "0 0 31 2 *"),
    ("over-expression", "*" * 1025),
]:
    add(name, expression, error=True)
for name, reference in [
    ("empty-reference", ""),
    ("timezone-required", "2026-01-01T00:00:00"),
    ("invalid-date", "2026-02-30T00:00:00Z"),
    ("over-reference", "x" * 101),
]:
    add(name, "* * * * *", reference, error=True)
add(
    "unknown-property",
    "",
    error=True,
    input_override={"expression": "* * * * *", "reference": "2026-01-01T00:00:00Z", "path": "not-read"},
)
add("missing-reference", "", error=True, input_override={"expression": "* * * * *"})
schema = {
    "type": "object",
    "properties": {
        "expression": {"type": "string", "title": "Cron 表达式（分 时 日 月 周）", "maxLength": 1024},
        "reference": {
            "type": "string",
            "title": "参考时间（含时区，例如 2026-10-26T09:00:00+08:00）",
            "maxLength": 100,
        },
    },
    "required": ["expression", "reference"],
    "additionalProperties": False,
}
description = "预览五字段Cron之后最多10个运行时间；支持数字、列表、范围和步长。明确填写RFC3339参考时间，保留其固定UTC偏移，扫描沿用原生最多1830天；只计算预览。"
manifest = {
    "schemaVersion": 2,
    "id": ID,
    "name": "ZiDevTools Cron Preview",
    "displayName": "ZiDevTools Cron 预览",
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
        "capabilities": [
            {
                "id": CAP,
                "title": "Cron 运行时间预览",
                "description": description,
                "inputSchema": schema,
                "maxResultBytes": 49152,
                "directory": {
                    "categoryId": "data",
                    "aliases": ["cron", "Cron表达式", "运行时间", "表达式预览"],
                    "description": description,
                },
            }
        ],
        "commands": [],
        "piTools": [
            {
                "name": "devtools_cron_preview",
                "title": "Cron 运行时间预览",
                "description": description,
                "capability": CAP,
                "inputSchema": schema,
            }
        ],
    },
    "permissions": {
        "required": [],
        "optional": [
            {"name": "pi.tools.register", "reason": "允许将明确输入的Cron时间计算注册给本机AI工具目录。"}
        ],
    },
}
catalog = {
    "contract": "zicode.devtools-plugin/1.0.0-rc.1",
    "packageId": ID,
    "packageVersion": "0.1.0",
    "tools": [
        {
            "sourceToolId": "cron",
            "sourceVersion": "1.0.2",
            "capabilityId": CAP,
            "title": "Cron 运行时间预览",
            "scope": description,
        }
    ],
}
templates = D
templates.mkdir(parents=True)
dump(templates / "plugin.json", manifest)
dump(templates / "catalog.json", catalog)
dump(templates / "fixtures.json", {"schemaVersion": 1, "independentSemanticAssertions": True, "cases": cases})
(templates / "README.md").write_bytes(
    (
        "# Cron 运行时间预览\n\n"
        + description
        + "\n\nStudio工具页搜索“Cron”。例如表达式 `*/15 9-10 * * 1-5`，参考时间 `2026-09-25T10:45:00+08:00`，首项为 `2026-09-28T09:00:00+08:00`。输入没有默认当前时钟，参考时间不能为空。\n\n与原生工具共用zi-cron-core；固定偏移不模拟夏令时，日/周匹配和五年扫描保持原实现。没有文件、网络或任务创建接口。原生界面保留空参考时间取UTC当前时刻的便捷路径。运行预算保持5秒/10M fuel/64MiB，请求/结果48KiB。unsigned本机候选，正式签名与其他平台另有验收。\n"
    ).encode()
)
(D / "runtime").mkdir()
shutil.copyfile(R / "target/wasm32-wasip1/plugin/zi-cron-wasi.wasm", D / "runtime/tools.wasm")
shutil.copyfile(R / "LICENSE", D / "LICENSE")
(D / "NOTICE").write_bytes(
    b"ZiDevTools Cron adapter (MIT), shared zi-cron-core, chrono, num-traits, anyhow, serde and serde_json retain their upstream MIT/Apache-compatible licenses. No native executable, credentials or sibling source is included.\n"
)
dump(
    D / "provenance.json",
    {
        "sourceRevision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=R, text=True).strip(),
        "dirty": True,
        "builtAt": datetime.now(timezone.utc).isoformat(),
        "core": "zi-cron-core/0.1.0",
        "adapter": "zi-cron-wasi/0.1.0",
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
            "fixtures": len(cases),
            "files": len(files),
            "wasmBytes": (D / "runtime/tools.wasm").stat().st_size,
        }
    )
)
