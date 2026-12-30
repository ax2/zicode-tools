"""Build an immutable local candidate; all algorithms and binaries come from this repository."""

if not __debug__:
    raise SystemExit("Packaging requires Python assertions")

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

R = Path(__file__).resolve().parents[1]
ID = "com.zicode.devtools.timezone"
PREFIX = "devtools.timezone."
parser = argparse.ArgumentParser()
parser.add_argument("--candidate-name", default="timezone-0.1.0-candidate-01")
parser.add_argument("--verify-only", action="store_true")
args = parser.parse_args()
if not re.fullmatch(r"timezone-0\.1\.0-candidate-[0-9]{2}", args.candidate_name):
    parser.error("Use timezone-0.1.0-candidate-NN")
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
    assert (
        actual == receipt["files"]
        and len(actual) == receipt["fileCount"]
        and sum(f["size"] for f in actual) == receipt["totalBytes"]
    )
    assert (
        hashlib.sha256(json.dumps(actual, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
        == receipt["directoryIndexSha256"]
    )
    print(json.dumps({"verified": True, "files": len(actual)}))
    raise SystemExit()
assert not D.exists() and not Path(str(D) + "-verification.json").exists(), (
    "Candidate is immutable; choose another number"
)
native = R / ("target/release/zi-timezone-wasi.exe" if os.name == "nt" else "target/release/zi-timezone-wasi")
cases = []


def offset(value):
    seconds = int(value.utcoffset().total_seconds())
    sign = "+" if seconds >= 0 else "-"
    seconds = abs(seconds)
    hour, rest = divmod(seconds, 3600)
    minute, second = divmod(rest, 60)
    return f"{sign}{hour:02}:{minute:02}" + (f":{second:02}" if second else "")


def stamp(utc):
    return utc.isoformat(timespec="seconds").replace("+00:00", "Z")


def candidates(local, zone):
    values = {}
    for fold in [0, 1]:
        utc = local.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
        if utc.astimezone(zone).replace(tzinfo=None) == local:
            values[utc] = None
    return sorted(values)


def independent(op, fields):
    local = datetime.fromisoformat(fields["localTime"].strip())
    zone = ZoneInfo(fields["sourceZone"].strip())
    instants = candidates(local, zone)

    def candidate(utc):
        value = utc.astimezone(zone)
        return {"utc": stamp(utc), "offset": offset(value), "abbreviation": value.tzname()}

    if op == "check":
        if len(instants) == 1:
            result = {"status": "unique", "meaning": "该本地时间唯一", "candidate": candidate(instants[0])}
        elif len(instants) == 2:
            result = {
                "status": "ambiguous",
                "meaning": "该本地时间出现两次，请在转换时明确选择较早或较晚",
                "earlier": candidate(instants[0]),
                "later": candidate(instants[1]),
            }
        else:

            def nearby(direction):
                for distance in range(1, 1441):
                    value = local + timedelta(minutes=direction * distance)
                    if candidates(value, zone):
                        return value.strftime("%Y-%m-%d %H:%M:%S")
                return None

            result = {
                "status": "nonexistent",
                "meaning": "该本地时间不存在；附近时间按一分钟间隔检查，保留输入的秒",
                "previousValid": nearby(-1),
                "nextValid": nearby(1),
            }
        return {
            "sourceZone": fields["sourceZone"].strip(),
            "localTime": local.strftime("%Y-%m-%d %H:%M:%S"),
            "result": result,
        }
    if not instants or len(instants) == 2 and fields.get("ambiguity") not in ["较早时刻", "较晚时刻"]:
        raise ValueError("Selection required or nonexistent")
    utc = instants[-1] if fields.get("ambiguity") == "较晚时刻" else instants[0]
    rows = []
    for name in fields["targetZones"].splitlines():
        name = name.strip()
        if not name:
            continue
        value = utc.astimezone(ZoneInfo(name))
        rows.append(
            {
                "zone": name,
                "localTime": value.strftime("%Y-%m-%d %H:%M:%S"),
                "offset": offset(value),
                "abbreviation": value.tzname(),
            }
        )
    return {
        "sourceZone": fields["sourceZone"].strip(),
        "sourceLocal": local.strftime("%Y-%m-%d %H:%M:%S"),
        "utc": stamp(utc),
        "sourceOffset": offset(utc.astimezone(zone)),
        "targets": rows,
    }


def add(name, op, fields, error=False, host_reject=False, semantic=True):
    request = {
        "pluginId": ID,
        "sceneId": "programming",
        "capabilityId": PREFIX + op,
        "commandId": None,
        "input": fields,
    }
    result = json.loads(
        subprocess.check_output([str(native)], input=json.dumps(request, ensure_ascii=False).encode())
    )
    assert result["ok"] is (not error), (name, result)
    if not error and semantic:
        assert json.loads(result["data"]["text"]) == independent(op, fields), (name, result)
    if error:
        assert result["error"]["code"] == "INVALID_INPUT"
    cases.append(
        {
            "id": name,
            "capabilityId": PREFIX + op,
            "input": fields,
            "nativeExpected": result,
            "hostRejects": host_reject,
            "independentPythonSemanticCheck": not error and semantic,
        }
    )


def inp(local="2026-01-01 09:00", source="Asia/Shanghai", targets=None, choice=None):
    value = {"localTime": local, "sourceZone": source}
    if targets is not None:
        value["targetZones"] = targets
    if choice is not None:
        value["ambiguity"] = choice
    return value


for name, local, source in [
    ("unique-minutes", "2026-01-01 09:00", "Asia/Shanghai"),
    ("unique-seconds", "2026-01-01 09:00:37", "Asia/Shanghai"),
    ("new-york-fold", "2026-11-01 01:30", "America/New_York"),
    ("new-york-gap", "2026-03-08 02:30", "America/New_York"),
    ("new-york-gap-seconds", "2026-03-08 02:30:37", "America/New_York"),
    ("lord-howe-fold", "2026-04-05 01:45", "Australia/Lord_Howe"),
    ("lord-howe-gap", "2026-10-04 02:15", "Australia/Lord_Howe"),
    ("apia-skipped-day", "2011-12-30 12:00", "Pacific/Apia"),
    ("berlin-fold", "2026-10-25 02:30", "Europe/Berlin"),
    ("paris-historical", "1900-01-01 00:09:21", "Europe/Paris"),
]:
    add(name, "check", inp(local, source))
for name, local, source, targets, choice in [
    ("multiple-rollover", "2026-01-01 09:00", "Asia/Shanghai", "America/Los_Angeles\nEurope/London", None),
    (
        "eight-targets",
        "2026-07-01 12:00:27",
        "UTC",
        "Asia/Shanghai\nAmerica/New_York\nEurope/London\nAustralia/Lord_Howe\nPacific/Apia\nAsia/Kathmandu\nPacific/Kiritimati\nAmerica/Adak",
        None,
    ),
    ("fold-earlier", "2026-11-01 01:30", "America/New_York", "UTC\nAsia/Shanghai", "较早时刻"),
    ("fold-later", "2026-11-01 01:30", "America/New_York", "UTC\nAsia/Shanghai", "较晚时刻"),
    ("half-hour-earlier", "2026-04-05 01:45", "Australia/Lord_Howe", "UTC", "较早时刻"),
    ("half-hour-later", "2026-04-05 01:45", "Australia/Lord_Howe", "UTC", "较晚时刻"),
    ("historical-target-seconds", "1900-01-01 00:00", "UTC", "Europe/Paris", None),
    ("historical-source-seconds", "1900-01-01 00:09:21", "Europe/Paris", "UTC\nAsia/Shanghai", None),
    ("nepal-1970", "1970-01-01 00:00", "UTC", "Asia/Kathmandu", None),
    ("nepal-modern", "2026-01-01 00:00", "UTC", "Asia/Kathmandu", None),
    ("leap-date", "2028-02-29 23:59:59", "Pacific/Kiritimati", "America/Adak\nUTC", None),
    ("whitespace", " 2026-01-01 09:00 ", " Asia/Shanghai ", " \nUTC\r\n Europe/London \n", None),
    ("max-time", "2026-01-01 09:00" + " " * 48, "UTC", "UTC", None),
    ("max-source", "2026-01-01 09:00", "UTC" + " " * 125, "UTC", None),
    ("max-target-text", "2026-01-01 09:00", "UTC", "UTC" + " " * 1021, None),
]:
    add(name, "convert", inp(local, source, targets, choice))
for name, fields in [
    ("fold-no-choice", inp("2026-11-01 01:30", "America/New_York", "UTC")),
    ("fold-require-choice", inp("2026-11-01 01:30", "America/New_York", "UTC", "要求明确选择")),
    ("gap-no-adjust", inp("2026-03-08 02:30", "America/New_York", "UTC", "较早时刻")),
    ("apia-no-adjust", inp("2011-12-30 12:00", "Pacific/Apia", "UTC")),
    ("no-target", inp()),
    ("empty-target", inp(targets=" \n ")),
    ("duplicate-target", inp(targets="UTC\nUTC")),
    (
        "too-many-targets",
        inp(
            targets="UTC\nAsia/Shanghai\nEurope/London\nAmerica/New_York\nAsia/Tokyo\nAsia/Kathmandu\nAustralia/Lord_Howe\nPacific/Apia\nPacific/Kiritimati"
        ),
    ),
    ("unknown-source", inp(source="private-zone", targets="UTC")),
    ("unknown-target", inp(targets="private-target")),
    ("invalid-date", inp(local="2026-02-29 00:00", targets="UTC")),
    ("offset-not-local", inp(local="2026-01-01T00:00:00Z", targets="UTC")),
    ("invalid-choice", inp(targets="UTC", choice="auto")),
]:
    add(name, "convert", fields, error=True, host_reject=name in ["invalid-choice", "no-target"])
for name, op, fields in [
    ("over-time", "check", inp(local="0" * 65)),
    ("over-source", "check", inp(source="U" * 129)),
    ("over-target", "convert", inp(targets="U" * 1025)),
    ("unknown-property", "check", dict(inp(), path="not-read")),
    ("check-extra-conversion-field", "check", inp(targets="UTC")),
    ("missing-source", "check", {"localTime": "2026-01-01 00:00"}),
    ("null-source", "check", {"localTime": "2026-01-01 00:00", "sourceZone": None}),
    ("null-choice", "convert", dict(inp(targets="UTC"), ambiguity=None)),
]:
    add(name, op, fields, error=True, host_reject=True)
base = {
    "localTime": {
        "type": "string",
        "title": "来源日期时间",
        "description": "YYYY-MM-DD HH:MM 或 YYYY-MM-DD HH:MM:SS，不含UTC偏移。",
        "maxLength": 64,
    },
    "sourceZone": {
        "type": "string",
        "title": "来源时区（IANA 名称）",
        "description": "例如 Asia/Shanghai、America/New_York；不读取系统时区。",
        "maxLength": 128,
    },
}
titles = {"check": "本地时间有效性检查", "convert": "多时区时间转换"}
descriptions = {
    "check": "检查明确IANA时区的本地时间是否唯一、重复或不存在；显示两个重复候选，或前后有效分钟，不自动调整输入。",
    "convert": "将本地时间转换到最多8个IANA时区，每行一个；夏令时重复时刻需明确选择较早/较晚，不存在时间拒绝猜测。显示UTC、各地时间、偏移和缩写。",
}
caps = []
pis = []
for op in ["check", "convert"]:
    properties = dict(base)
    required = ["localTime", "sourceZone"]
    if op == "convert":
        properties.update(
            targetZones={"type": "string", "title": "目的时区（每行一个，最多8个）", "maxLength": 1024},
            ambiguity={
                "type": "string",
                "title": "重复时刻的选择",
                "description": "只有本地时间出现两次时才需要；未提供会要求明确选择。",
                "enum": ["要求明确选择", "较早时刻", "较晚时刻"],
            },
        )
        required.append("targetZones")
    schema = {"type": "object", "properties": properties, "required": required, "additionalProperties": False}
    caps.append(
        {
            "id": PREFIX + op,
            "title": titles[op],
            "description": descriptions[op],
            "inputSchema": schema,
            "maxResultBytes": 49152,
            "directory": {
                "categoryId": "data",
                "aliases": ["时区工作台", "时区转换", "IANA", "timezone", "夏令时", "跨时区会议"],
                "description": descriptions[op],
            },
        }
    )
    pis.append(
        {
            "name": "devtools_timezone_" + op,
            "title": titles[op],
            "description": descriptions[op],
            "capability": PREFIX + op,
            "inputSchema": schema,
        }
    )
manifest = {
    "schemaVersion": 2,
    "id": ID,
    "name": "ZiDevTools Timezone",
    "displayName": "ZiDevTools 时区工作台",
    "description": "共享原生离线IANA算法，最多8目的时区转换与夏令时有效性检查。",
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
            {"name": "pi.tools.register", "reason": "允许将明确输入的本地时区计算注册到AI工具目录。"}
        ],
    },
}
source = next(
    t
    for t in json.loads((R / "docs/tools.json").read_text(encoding="utf-8"))["tools"]
    if t["id"] == "time-zone"
)
assert source["tool_version"] == "0.1.3"
catalog = {
    "contract": "zicode.devtools-plugin/1.0.0-rc.1",
    "packageId": ID,
    "packageVersion": "0.1.0",
    "tools": [
        {
            "sourceToolId": "time-zone",
            "sourceVersion": source["tool_version"],
            "capabilityId": c["id"],
            "title": c["title"],
            "scope": c["description"],
        }
        for c in caps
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
        "independentImplementation": "Python datetime/zoneinfo including fold roundtrips and bounded linear gap search (Rust uses bounded logarithmic search)",
        "cases": cases,
    },
)
writeup = """# 时区工作台

Studio工具页搜索“时区”，选择“多时区时间转换”或“本地时间有效性检查”。来源时间明确填写 YYYY-MM-DD HH:MM[:SS]；来源和目的时区使用IANA名称，例如Asia/Shanghai、America/New_York，每行一个目的时区，最多8个。重复时刻选择较早/较晚，不存在时间不自动调整。

检查操作显示唯一UTC、两个重复候选的UTC/实际偏移/缩写，或前后有效分钟；附近搜索沿用原生最多1440分钟、以一分钟间隔保留输入秒的规则，不声称秒级最近边界。转换保留目的顺序，空行忽略，重复目的拒绝，与原生UI添加规则一致。历史亚分钟偏移保留秒。

共享zi-time-zone-core；原生UI与插件用同一算法，chrono-tz固定0.10.4离线规则，不宣称当前法规已在线核验。值64UTF-8字节、来源时区128、目的列表1024、最多8个目的时区；请求/结果48KiB，原5秒/10M fuel/64MiB不变。unsigned本地候选，无文件/网络/宿主时钟/系统设置/任务创建或模型调用。完整原生UI与全部边界另记验收，不能把固定样例当完整工具。
"""
(templates / "README.md").write_bytes(writeup.encode())
(D / "runtime").mkdir()
shutil.copyfile(R / "target/wasm32-wasip1/plugin/zi-timezone-wasi.wasm", D / "runtime/tools.wasm")
shutil.copyfile(R / "LICENSE", D / "LICENSE")
(D / "NOTICE").write_bytes(
    b"ZiDevTools timezone (MIT), shared zi-time-zone-core; chrono, chrono-tz 0.10.4 offline IANA data, num-traits, phf, siphasher, serde and serde_json retain their licenses. No native executable, credentials or sibling source.\n"
)
dump(
    D / "provenance.json",
    {
        "sourceRevision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=R, text=True).strip(),
        "dirty": True,
        "builtAt": datetime.now(timezone.utc).isoformat(),
        "core": "zi-time-zone-core/0.1.0",
        "adapter": "zi-timezone-wasi/0.1.0",
        "sourceToolVersion": source["tool_version"],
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
        }
    )
)
