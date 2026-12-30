"""Build a self-contained unsigned stable-compute package from local Rust output."""

if not __debug__:
    raise SystemExit("Packaging requires Python assertions")

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

from compare_vectors import VERSION
from compare_vectors import cases as existing_cases

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "release/plugin-candidates/compare-0.1.0-candidate-02"
ID = "com.zicode.devtools.compare"
OPS = [
    (
        "json.path",
        "JSON 路径查询",
        "json-path",
        "data",
        {"text": 8192, "query": 4096},
        ["JSONPath", "路径查询", "JSON query"],
    ),
    (
        "json.diff.ordered",
        "JSON 对比（数组按顺序）",
        "json-diff",
        "data",
        {"left": 8192, "right": 8192},
        ["JSON diff", "结构化对比", "数组顺序"],
    ),
    (
        "json.diff.unordered",
        "JSON 对比（数组忽略顺序）",
        "json-diff",
        "data",
        {"left": 8192, "right": 8192},
        ["JSON unordered", "无序数组对比"],
    ),
    (
        "regex.matches",
        "正则表达式匹配",
        "regex",
        "text",
        {"text": 8192, "pattern": 4096},
        ["regex", "正则", "捕获组"],
    ),
    (
        "text.diff",
        "文本差异对比",
        "diff",
        "text",
        {"left": 8192, "right": 8192},
        ["text diff", "文本对比", "unified diff"],
    ),
]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=path.name == "fixtures.json", indent=2) + "\n", encoding="utf-8"
    )


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate input field")
        result[key] = value
    return result


assert not DEST.exists() and not Path(str(DEST) + "-verification.json").exists(), (
    "Candidate is immutable: choose a new candidate before rebuilding"
)
DEST.mkdir(parents=True)
(DEST / "runtime").mkdir()
module = ROOT / "target/wasm32-wasip1/plugin/zi-studio-compare-wasi.wasm"
assert module.stat().st_size <= 2 * 1024 * 1024
shutil.copyfile(module, DEST / "runtime/tools.wasm")
capabilities = []
pi_tools = []
catalog = []
versions = {
    row["id"]: row["tool_version"]
    for row in json.loads((ROOT / "docs/tools.json").read_text(encoding="utf-8"))["tools"]
}
for suffix, title, source, category, fields, aliases in OPS:
    capability = "devtools.compare." + suffix
    schema = {
        "type": "object",
        "properties": {key: {"type": "string", "maxLength": size} for key, size in fields.items()},
        "required": list(fields),
        "additionalProperties": False,
    }
    capabilities.append(
        dict(
            id=capability,
            title=title,
            inputSchema=schema,
            directory=dict(
                categoryId=category,
                aliases=aliases,
                description=title + "；仅处理显式提供的有界文本，不读取文件或网络。",
            ),
        )
    )
    pi_tools.append(
        dict(
            name="devtools_compare_" + suffix.replace(".", "_"),
            title=title,
            description=title + " on explicitly provided bounded text.",
            capability=capability,
            inputSchema=schema,
        )
    )
    catalog.append(
        dict(
            sourceToolId=source,
            sourceVersion=versions[source],
            capabilityId=capability,
            title=title,
            scope="Standalone shared core within plugin text-field byte limits; does not include file input, saving, or full native input sizes.",
        )
    )
manifest = dict(
    schemaVersion=2,
    id=ID,
    name="ZiDevTools Compare",
    displayName="ZiDevTools 查询与对比",
    description="JSON路径查询、有序/无序JSON对比、正则匹配及文本差异；复用独立工具共享Rust核心。",
    version="0.1.0",
    publisher="zicode",
    engines={"zicode": ">=0.5.3 <1.0.0", "pluginApi": "^1.0.0"},
    requiredProfiles={"tool.directory.v1": "=1.0.0-preview.1"},
    activationEvents=["onCapability:" + c["id"] for c in capabilities],
    runtime={"wasi": "runtime/tools.wasm"},
    contributes={
        "activities": [],
        "views": [],
        "capabilities": capabilities,
        "commands": [],
        "piTools": pi_tools,
    },
    permissions={
        "required": [],
        "optional": [
            {"name": "pi.tools.register", "reason": "显式授权后允许当前场景AI使用这五项本地计算操作。"}
        ],
    },
)
write_json(DEST / "plugin.json", manifest)
write_json(
    DEST / "catalog.json",
    dict(contract="zicode.devtools-plugin/1.0.0-rc.1", packageId=ID, packageVersion="0.1.0", tools=catalog),
)
portable = []
excluded = []
for name, body, expected in existing_cases:
    try:
        request = json.loads(body, object_pairs_hook=unique)
        result = json.loads(expected)
    except (ValueError, UnicodeError):
        excluded.append(name)
        continue
    if request.get("contractVersion") != VERSION:
        excluded.append(name)
        continue
    if request.get("pluginId") != ID or request.get("commandId") is not None or not request.get("sceneId"):
        excluded.append(name)
        continue
    portable.append(
        dict(
            id=name,
            capabilityId=request.get("capabilityId"),
            input=request.get("input"),
            expectedText=result["data"]["text"] if result["ok"] else None,
            expectedError=None if result["ok"] else result["error"]["code"],
        )
    )
write_json(DEST / "fixtures.json", {"cases": portable, "excludedWireOnlyCases": excluded})
shutil.copyfile(ROOT / "LICENSE", DEST / "LICENSE")
(DEST / "licenses").mkdir()
for name in ["LICENSE-MIT", "LICENSE-APACHE"]:
    shutil.copyfile(ROOT / "vendor/regex-automata" / name, DEST / "licenses" / ("regex-automata-" + name))
(DEST / "NOTICE").write_text(
    "Independent ZiDevTools package. Shared zi-json-core, zi-regex-core, zi-diff-core and explicit stable-compute adapter. Uses serde/serde_json, regex and similar under their MIT/Apache-2.0 licenses. No Studio sources, credentials, user data or executables are included.\n",
    encoding="utf-8",
)
revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
write_json(
    DEST / "provenance.json",
    dict(
        revision=revision,
        dirty=True,
        moduleSha256=digest(module.read_bytes()),
        contract="1.0.0-rc.1",
        internalAdapterContract=VERSION,
        status="unsigned candidate; runtime verification pending",
        fields={"text": 8192, "left": 8192, "right": 8192, "query": 4096, "pattern": 4096},
        limits={
            "requestBytes": 49152,
            "resultBytes": 49152,
            "workerDeadlineMs": 5000,
            "memoryMiB": 64,
            "fuel": 10000000,
        },
    ),
)
(DEST / "README.md").write_text(
    "# 查询与对比本地候选\n\n五项操作使用现有独立算法。对外只接受Studio冻结compute输入与1.0.0-rc.1结果，内部显式适配proposal.3共享实现，不要求Host协商旧实验协议。\n\n纯文本字段最多8192 UTF-8字节，查询/正则4096字节，完整请求和结果48KiB。运行受现有5秒/10M fuel/64MiB限制，复杂合法输入可能因预算被拒绝；不冒充独立版完整范围。Host生成多字段表单，无额外View。用户授权后可注册Pi工具。\n",
    encoding="utf-8",
)
files = []
for path in sorted(DEST.rglob("*")):
    if path.is_file():
        data = path.read_bytes()
        files.append(dict(path=path.relative_to(DEST).as_posix(), size=len(data), sha256=digest(data)))
receipt = dict(
    schemaVersion=1,
    pluginId=ID,
    packageVersion="0.1.0",
    signatureVerified=False,
    files=files,
    fileCount=len(files),
    totalBytes=sum(f["size"] for f in files),
    directoryIndexSha256=digest(json.dumps(files, ensure_ascii=False, separators=(",", ":")).encode()),
    directoryIndexEncoding=dict(
        hash="SHA-256",
        encoding="UTF-8",
        content="files array in listed order",
        objectKeyOrder=["path", "size", "sha256"],
        ensureAscii=False,
        separators=[",", ":"],
        trailingNewline=False,
    ),
)
write_json(Path(str(DEST) + "-verification.json"), receipt)
print(
    json.dumps(
        dict(
            package=str(DEST),
            operations=5,
            cases=len(portable),
            files=len(files),
            moduleBytes=module.stat().st_size,
        )
    )
)
