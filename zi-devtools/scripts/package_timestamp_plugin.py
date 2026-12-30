"""Package deterministic explicit-zone timestamp tools from this repository only.

Build zi-timestamp-wasi --release and --target wasm32-wasip1 --profile plugin first.
Python zoneinfo provides independent semantic fixture checks; no network is used.
"""

if not __debug__:
    raise SystemExit("Packaging requires Python assertions")

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

R = Path(__file__).resolve().parents[1]
ID = "com.zicode.devtools.timestamp"
PREFIX = "devtools.timestamp."
parser = argparse.ArgumentParser()
parser.add_argument("--candidate-name", default="timestamp-0.1.0-candidate-01")
parser.add_argument("--verify-only", action="store_true")
args = parser.parse_args()
if not re.fullmatch(r"timestamp-0\.1\.0-candidate-[0-9]{2}", args.candidate_name):
    parser.error("Expected timestamp-0.1.0-candidate-NN")
D = R / "release/plugin-candidates" / args.candidate_name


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
native = R / (
    "target/release/zi-timestamp-wasi.exe" if os.name == "nt" else "target/release/zi-timestamp-wasi"
)
cases = []


def from_seconds(seconds, zone):
    return (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds)).astimezone(zone)


def format_offset(seconds):
    sign = "+" if seconds >= 0 else "-"
    seconds = abs(seconds)
    hour, remain = divmod(seconds, 3600)
    minute, second = divmod(remain, 60)
    return f"{sign}{hour:02}:{minute:02}" + (f":{second:02}" if second else "")


def independent(op, value, zone):
    zone = ZoneInfo(zone.strip())
    value = value.strip()
    if op == "to_local":
        raw = int(value)
        seconds = raw if abs(raw) <= 10_000_000_000 else (1 if raw >= 0 else -1) * (abs(raw) // 1000)
        instant = from_seconds(seconds, zone)
        return (
            instant.strftime("%Y-%m-%d %H:%M:%S")
            + " "
            + format_offset(int(instant.utcoffset().total_seconds()))
        )
    if value.endswith("Z") or re.search(r"[+-]\d\d:\d\d(?::\d\d)?$", value):
        return str(math.floor(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()))
    naive = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    ticks = set()
    for fold in [0, 1]:
        candidate = naive.replace(tzinfo=zone, fold=fold)
        epoch = math.floor(candidate.timestamp())
        if from_seconds(epoch, zone).replace(tzinfo=None) == naive:
            ticks.add(epoch)
    if len(ticks) != 1:
        raise ValueError("ambiguous or nonexistent")
    return str(ticks.pop())


def add(name, op, value="", zone="UTC", error=False, host_reject=False, input_override=None, extended=False):
    fields = input_override if input_override is not None else {"value": value, "timeZone": zone}
    request = {
        "pluginId": ID,
        "sceneId": "programming",
        "capabilityId": PREFIX + op,
        "commandId": None,
        "input": fields,
    }
    response = json.loads(
        subprocess.check_output([str(native)], input=json.dumps(request, ensure_ascii=False).encode())
    )
    assert response["ok"] is (not error), (name, response)
    if not error and not extended:
        assert response["data"]["text"] == independent(op, value, zone), (name, response)
    if error:
        assert response["error"]["code"] == "INVALID_INPUT"
    cases.append(
        {
            "id": name,
            "capabilityId": PREFIX + op,
            "input": fields,
            "nativeExpected": response,
            "hostRejects": host_reject,
            "independentPythonSemanticCheck": not error and not extended,
        }
    )


for name, value, zone in [
    ("epoch-utc", "0", "UTC"),
    ("epoch-shanghai", "0", "Asia/Shanghai"),
    ("epoch-new-york", "0", "America/New_York"),
    ("negative-one", "-1", "UTC"),
    ("seconds-boundary", "10000000000", "UTC"),
    ("milliseconds-boundary", "10000000001", "UTC"),
    ("negative-seconds-boundary", "-10000000000", "UTC"),
    ("negative-milliseconds-boundary", "-10000000001", "UTC"),
    ("historical-second-offset", "-2208988800", "Europe/Paris"),
    ("nepal-historical", "0", "Asia/Kathmandu"),
    ("nepal-modern", "1782907200", "Asia/Kathmandu"),
    ("new-york-summer", "1782907200", "America/New_York"),
    ("berlin-summer", "1782907200", "Europe/Berlin"),
    ("lord-howe-summer", "1767225600", "Australia/Lord_Howe"),
    ("input-whitespace", " 0 ", "UTC"),
    ("max-value-bytes", "0" + " " * 127, "UTC"),
    ("max-zone-bytes", "0", "UTC" + " " * 125),
]:
    add(name, "to_local", value, zone)
for name, value, zone in [
    ("naive-shanghai", "1970-01-01 08:00:00", "Asia/Shanghai"),
    ("explicit-offset-wins", "1970-01-01T08:00:00+08:00", "America/New_York"),
    ("displayed-roundtrip", "1970-01-01 08:00:00 +08:00", "UTC"),
    ("historical-second-roundtrip", "1900-01-01 00:09:21 +00:09:21", "UTC"),
    ("displayed-negative-second-offset", "1900-01-01 00:00:00 -00:09:21", "UTC"),
    ("fold-explicit-earlier", "2026-11-01T01:30:00-04:00", "America/New_York"),
    ("fold-explicit-later", "2026-11-01T01:30:00-05:00", "America/New_York"),
    ("positive-fraction", "1970-01-01T00:00:00.999Z", "UTC"),
    ("negative-fraction", "1969-12-31T23:59:59.500Z", "UTC"),
    ("leap-day", "2028-02-29 12:00:00", "Asia/Shanghai"),
    ("new-york-unique-summer", "2026-07-01 12:00:00", "America/New_York"),
]:
    add(name, "to_unix", value, zone)
for name, value, zone in [
    ("new-york-gap", "2026-03-08 02:30:00", "America/New_York"),
    ("new-york-fold", "2026-11-01 01:30:00", "America/New_York"),
    ("lord-howe-half-hour-gap", "2026-10-04 02:15:00", "Australia/Lord_Howe"),
    ("lord-howe-half-hour-fold", "2026-04-05 01:45:00", "Australia/Lord_Howe"),
    ("apia-skipped-day", "2011-12-30 12:00:00", "Pacific/Apia"),
]:
    try:
        independent("to_unix", value, zone)
    except ValueError:
        pass
    else:
        raise AssertionError("Independent zoneinfo unexpectedly accepted " + name)
    add(name, "to_unix", value, zone, error=True)
for name, op, value, zone in [
    ("empty-value", "to_local", "", "UTC"),
    ("not-integer", "to_local", "1.5", "UTC"),
    ("i64-overflow", "to_local", "9223372036854775808", "UTC"),
    ("i64-max", "to_local", "9223372036854775807", "UTC"),
    ("i64-min", "to_local", "-9223372036854775808", "UTC"),
    ("unknown-zone", "to_local", "0", "Not/AZone"),
    ("empty-zone", "to_local", "0", ""),
    ("invalid-date", "to_unix", "2026-02-30 00:00:00", "UTC"),
    ("invalid-offset-hour", "to_unix", "1970-01-01 00:00:00 +24:00", "UTC"),
    ("invalid-offset-minute", "to_unix", "1970-01-01 00:00:00 +00:60", "UTC"),
    ("invalid-offset-second", "to_unix", "1970-01-01 00:00:00 +00:00:60", "UTC"),
    ("invalid-offset-width", "to_unix", "1970-01-01 00:00:00 +0:00", "UTC"),
]:
    add(name, op, value, zone, error=True)
add("large-representable", "to_local", "8210266876799000", "Asia/Shanghai", extended=True)
add("over-value", "to_local", "0" * 129, error=True, host_reject=True)
add("over-zone", "to_local", "0", "U" * 129, error=True, host_reject=True)
add(
    "unknown-property",
    "to_local",
    error=True,
    host_reject=True,
    input_override={"value": "0", "timeZone": "UTC", "path": "not-read"},
)
add("missing-zone", "to_local", error=True, host_reject=True, input_override={"value": "0"})
add(
    "non-string-value",
    "to_local",
    error=True,
    host_reject=True,
    input_override={"value": 0, "timeZone": "UTC"},
)
schema = {
    "type": "object",
    "properties": {
        "value": {"type": "string", "title": "输入值", "maxLength": 128},
        "timeZone": {"type": "string", "title": "时区（IANA 名称，如 Asia/Shanghai、UTC）", "maxLength": 128},
    },
    "required": ["value", "timeZone"],
    "additionalProperties": False,
}
descriptions = {
    "to_local": "输入整数时间戳和IANA时区；保留原生规则：绝对值大于100亿按毫秒除1000，其余按秒。输出日期时间和数值偏移，历史秒级偏移保留秒。",
    "to_unix": "输入 YYYY-MM-DD HH:MM:SS、RFC3339，或本工具带偏移显示结果，转换为Unix秒。无偏移时按IANA时区解释；显式偏移优先；夏令时重复或不存在的本地时间明确拒绝。",
}
titles = {"to_local": "时间戳转日期时间", "to_unix": "日期时间转时间戳"}
caps = []
pis = []
source_version = next(
    t["tool_version"]
    for t in json.loads((R / "docs/tools.json").read_text(encoding="utf-8"))["tools"]
    if t["id"] == "timestamp"
)
for op in ["to_local", "to_unix"]:
    caps.append(
        {
            "id": PREFIX + op,
            "title": titles[op],
            "description": descriptions[op],
            "inputSchema": schema,
            "maxResultBytes": 49152,
            "directory": {
                "categoryId": "data",
                "aliases": ["时间戳", "Unix时间", "timestamp", "日期时间转换", "IANA时区"],
                "description": descriptions[op],
            },
        }
    )
    pis.append(
        {
            "name": "devtools_timestamp_" + op,
            "title": titles[op],
            "description": descriptions[op],
            "capability": PREFIX + op,
            "inputSchema": schema,
        }
    )
manifest = {
    "schemaVersion": 2,
    "id": ID,
    "name": "ZiDevTools Timestamp",
    "displayName": "ZiDevTools 时间戳",
    "description": "明确指定时区的时间戳双向转换，使用离线IANA规则；共享原生算法，不读取宿主时钟或系统设置。",
    "version": "0.1.0",
    "publisher": "zicode",
    "license": "MIT",
    "engines": {"zicode": ">=0.5.3 <1.0.0", "pluginApi": "^1.0.0"},
    "requiredProfiles": {"tool.directory.v1": "=1.0.0-preview.1", "output.schema.v1": "=1.0.0-rc.1"},
    "activationEvents": ["onCapability:" + cap["id"] for cap in caps],
    "runtime": {"wasi": "runtime/tools.wasm"},
    "contributes": {"activities": [], "views": [], "capabilities": caps, "commands": [], "piTools": pis},
    "permissions": {
        "required": [],
        "optional": [
            {"name": "pi.tools.register", "reason": "允许将用户明确提供的时间转换注册给本机AI工具目录。"}
        ],
    },
}
catalog = {
    "contract": "zicode.devtools-plugin/1.0.0-rc.1",
    "packageId": ID,
    "packageVersion": "0.1.0",
    "tools": [
        {
            "sourceToolId": "timestamp",
            "sourceVersion": source_version,
            "capabilityId": cap["id"],
            "title": cap["title"],
            "scope": cap["description"],
        }
        for cap in caps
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
        "independentImplementation": "Python datetime/zoneinfo for standard-range positive instants and DST rejection semantics",
        "cases": cases,
    },
)
(templates / "README.md").write_bytes(
    (
        """# 时间戳双向转换

Studio工具页搜索“时间戳”。选择“时间戳转日期时间”或“日期时间转时间戳”，明确填写输入值和IANA时区，例如Asia/Shanghai、UTC、America/New_York。无默认系统时区；离线时区规则来自固定chrono-tz 0.10.4，版本不表示当前法规已在线核验。

"""
        + descriptions["to_local"]
        + "\n\n"
        + descriptions["to_unix"]
        + """

共享zi-timestamp-core：原生包装层仍传系统Local时区；插件传用户明确指定的离线IANA时区。保留原秒/毫秒阈值和负毫秒向零整除行为；此旧自动推断有歧义，不是新增单位模式。显示结果可反向转换，历史亚分钟偏移不截断成分钟。夏令时重复/不存在时间不猜测，用户可明确提供带偏移时间再转换。

输入值和时区分别最多128 UTF-8字节，结果48KiB；原5秒/10M fuel/64MiB Worker预算不变。unsigned本机候选，不含文件、网络、时钟、系统设置、模型请求或任务创建操作。原生系统时区隐式入口和完整范围、所有平台另行验收。
"""
    ).encode()
)
(D / "runtime").mkdir()
shutil.copyfile(R / "target/wasm32-wasip1/plugin/zi-timestamp-wasi.wasm", D / "runtime/tools.wasm")
shutil.copyfile(R / "LICENSE", D / "LICENSE")
(D / "NOTICE").write_bytes(
    b"ZiDevTools timestamp adapter (MIT); shared zi-timestamp-core, chrono, chrono-tz 0.10.4 (IANA tz data), num-traits, phf, siphasher, anyhow, serde and serde_json retain their upstream licenses. No native executable, credentials or sibling source included.\n"
)
dump(
    D / "provenance.json",
    {
        "sourceRevision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=R, text=True).strip(),
        "dirty": True,
        "builtAt": datetime.now(timezone.utc).isoformat(),
        "core": "zi-timestamp-core/0.1.0",
        "adapter": "zi-timestamp-wasi/0.1.0",
        "sourceToolVersion": source_version,
        "timezoneDataCrate": "chrono-tz/0.10.4",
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
            "independentPositiveCases": sum(c["independentPythonSemanticCheck"] for c in cases),
            "files": len(files),
            "wasmBytes": (D / "runtime/tools.wasm").stat().st_size,
            "sourceVersion": source_version,
        }
    )
)
