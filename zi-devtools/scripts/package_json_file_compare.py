"""Create a frozen, unsigned JSON-file compare candidate from this repository."""

if not __debug__:
    raise SystemExit("Packaging requires Python assertions")

import argparse
import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = "com.zicode.devtools.compare-json-file"
PROFILE = "resource.wasi.json-file-compare.v1"
PREVIEW = "=1.0.0-preview.1"
VERSION = "0.1.0"
LIMIT = 1024 * 1024
OPERATIONS = [
    ("path", "json-path", "JSON 文件路径查询", ["JSONPath", "JSON 文件查询"]),
    (
        "diff.ordered",
        "json-diff",
        "JSON 文件对比（数组按顺序）",
        ["JSON diff", "JSON 文件对比", "数组按下标"],
    ),
    ("diff.unordered", "json-diff", "JSON 文件对比（数组忽略顺序）", ["JSON unordered", "无序 JSON 对比"]),
]
SCOPE = "每项输入最多 1 MiB 的 UTF-8 JSON。仅在确认文件并执行后读取，输出保留为可另存的 JSON，最多 8 MiB。"
LICENSES = "ZiDevTools adapter and shared zi-json-core are MIT. Base64, anyhow, serde and serde_json retain their upstream licenses."


def object_schema(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def capability(suffix, title, aliases):
    count = 1 if suffix == "path" else 2
    success = object_schema(
        {
            "ok": {"type": "boolean", "const": True},
            "schemaVersion": {"type": "integer", "const": 1},
            "material": {"type": "string", "const": "json-file-result"},
            "sourceByteCounts": {
                "type": "array",
                "minItems": count,
                "maxItems": count,
                "items": {"type": "integer", "minimum": 0, "maximum": LIMIT},
            },
            "outputByteCount": {"type": "integer", "minimum": 2, "maximum": 8 * LIMIT},
        }
    )
    failure = object_schema(
        {
            "ok": {"type": "boolean", "const": False},
            "error": object_schema({"code": {"type": "string", "maxLength": 40}}),
        }
    )
    definition = dict(
        id="devtools.compare.json-file." + suffix,
        title=title,
        executionProfile=PROFILE,
        maxResultBytes=2048,
        inputSchema=object_schema(
            {"query": {"type": "string", "minLength": 1, "maxLength": 4096}} if count == 1 else {}
        ),
        outputSchema={"type": "object", "oneOf": [success, failure]},
        resourceInputMimeTypes=["application/octet-stream", "application/json", "text/plain"],
        directory=dict(categoryId="data", aliases=aliases, description=SCOPE),
    )
    if count == 2:
        definition.update(resourceInputMin=2, resourceInputMax=2)
    return definition


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def sha(value):
    return hashlib.sha256(value).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", required=True, help="Two-digit candidate number")
    parser.add_argument(
        "--module", type=Path, default=ROOT / "target/wasm32-wasip1/plugin/zi-json-compare-file-wasi.wasm"
    )
    args = parser.parse_args()
    if len(args.candidate) != 2 or not args.candidate.isascii() or not args.candidate.isdigit():
        parser.error("candidate number must be two ASCII digits")
    dest = ROOT / "release/plugin-candidates" / f"compare-json-file-{VERSION}-candidate-{args.candidate}"
    if (
        dest.exists()
        or dest.with_name(dest.name + "-verification.json").exists()
        or not 0 < args.module.stat().st_size <= 2 * LIMIT
    ):
        parser.error("candidate already exists or module exceeds the supported size")
    capabilities = [capability(suffix, title, aliases) for suffix, _, title, aliases in OPERATIONS]
    manifest = dict(
        schemaVersion=2,
        id=PLUGIN,
        name="ZiDevTools JSON File Compare",
        displayName="ZiDevTools JSON 文件查询与对比",
        description=SCOPE,
        version=VERSION,
        publisher="zicode",
        license="MIT",
        engines={"zicode": ">=0.6.3 <1.0.0", "pluginApi": "^1.0.0"},
        requiredProfiles={
            "resource.input.types.v1": PREVIEW,
            "resource.output.types.v1": PREVIEW,
            "output.schema.v1": "=1.0.0-rc.1",
            "tool.directory.v1": PREVIEW,
            PROFILE: PREVIEW,
        },
        activationEvents=["onCapability:" + item["id"] for item in capabilities],
        runtime={
            "wasi": "runtime/tools.wasm",
            "resourceInputProfile": "resource.wasi.input.draft2",
            "resourceOutputProfile": "resource.wasi.output.draft1",
        },
        contributes=dict(activities=[], views=[], capabilities=capabilities, commands=[], piTools=[]),
        permissions={
            "required": [{"name": "resource.read", "reason": "读取本次明确选择和确认的 JSON 文件快照。"}],
            "optional": [],
        },
    )
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip())
    (dest / "runtime").mkdir(parents=True)
    shutil.copyfile(args.module, dest / "runtime/tools.wasm")
    shutil.copyfile(ROOT / "LICENSE", dest / "LICENSE")
    (dest / "NOTICE").write_text(LICENSES + "\n", encoding="utf-8")
    (dest / "README.md").write_text(
        "# JSON 文件查询与对比\n\n"
        + SCOPE
        + "\n\n查询支持字段、索引和通配符。对比输出 JSON Pointer，有序和无序两种模式均保留重复数组元素。\n",
        encoding="utf-8",
    )
    dump(dest / "plugin.json", manifest)
    versions = {
        tool["id"]: tool["tool_version"]
        for tool in json.loads((ROOT / "docs/tools.json").read_text(encoding="utf-8"))["tools"]
    }
    dump(
        dest / "catalog.json",
        dict(
            contract="zicode.devtools-plugin/1.0.0-rc.1",
            packageId=PLUGIN,
            packageVersion=VERSION,
            tools=[
                dict(
                    sourceToolId=source,
                    sourceVersion=versions[source],
                    capabilityId=item["id"],
                    title=item["title"],
                    scope=SCOPE,
                )
                for (_, source, _, _), item in zip(OPERATIONS, capabilities)
            ],
        ),
    )
    dump(
        dest / "provenance.json",
        dict(
            sourceRevision=revision,
            dirty=dirty,
            signature="unsigned",
            builtAt=datetime.now(timezone.utc).isoformat(),
            wasmTarget="wasm32-wasip1",
            wasmProfile="plugin",
            moduleSha256=sha(args.module.read_bytes()),
        ),
    )
    files = []
    for path in sorted(dest.rglob("*")):
        if path.is_file():
            content = path.read_bytes()
            files.append(dict(path=path.relative_to(dest).as_posix(), size=len(content), sha256=sha(content)))
    index = sha(json.dumps(files, ensure_ascii=False, separators=(",", ":")).encode())
    dump(
        dest.with_name(dest.name + "-verification.json"),
        dict(
            schemaVersion=1,
            pluginId=PLUGIN,
            packageVersion=VERSION,
            signatureVerified=False,
            directoryIndexSha256=index,
            files=files,
            fileCount=len(files),
            totalBytes=sum(item["size"] for item in files),
            directoryIndexEncoding=dict(
                hash="SHA-256",
                encoding="UTF-8",
                content="files array in listed order",
                objectKeyOrder=["path", "size", "sha256"],
                ensureAscii=False,
                separators=[",", ":"],
                trailingNewline=False,
            ),
        ),
    )
    print(json.dumps(dict(candidate=str(dest), directoryIndexSha256=index, files=len(files))))


if __name__ == "__main__":
    main()
