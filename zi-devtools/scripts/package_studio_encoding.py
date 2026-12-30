"""Build versioned unsigned plugin directories from this repository only.

Prepare binaries with:
  cargo build -p zi-encoding-wasi --release
  cargo build -p zi-encoding-wasi --target wasm32-wasip1 --profile plugin
Use a fresh --candidate-name for each rebuild; existing candidates are immutable.
"""

if not __debug__:
    raise SystemExit("Packaging requires Python assertions")

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(
    description="Package the independent encoding WASI adapter, or verify an immutable candidate without writing."
)
parser.add_argument("--candidate-name", default="encoding-0.4.0-candidate-03")
parser.add_argument("--verify-only", action="store_true")
args = parser.parse_args()
if not re.fullmatch(r"encoding-0\.[1234]\.0-candidate-[0-9]{2}", args.candidate_name):
    parser.error("Expected encoding-0.[1234].0-candidate-NN")
candidate = root / "release/plugin-candidates" / args.candidate_name
if args.verify_only:
    receipt = json.loads(
        candidate.with_name(candidate.name + "-verification.json").read_text(encoding="utf-8")
    )
    actual = [
        {
            "path": p.relative_to(candidate).as_posix(),
            "size": p.stat().st_size,
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
        }
        for p in sorted(p for p in candidate.rglob("*") if p.is_file())
    ]
    assert actual == receipt["files"], "Candidate bytes differ from the external receipt"
    assert len(actual) == receipt["fileCount"] and sum(x["size"] for x in actual) == receipt["totalBytes"]
    assert (
        hashlib.sha256(json.dumps(actual, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
        == receipt["directoryIndexSha256"]
    )
    print(json.dumps({"verified": True, "files": len(actual), "candidate": args.candidate_name}))
    sys.exit(0)
assert args.candidate_name.startswith("encoding-0.4.0-"), "Legacy candidates can only be verified"
assert not candidate.exists() and not Path(str(candidate) + "-verification.json").exists(), (
    "Candidate bytes are immutable; use a new candidate for any rebuild"
)
folder = candidate
folder.mkdir(parents=True)


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def obj(properties, required=None):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties) if required is None else required,
        "additionalProperties": False,
    }


def string(n=512):
    return {"type": "string", "maxLength": n}


def integer(a, b):
    return {"type": "integer", "minimum": a, "maximum": b}


inspect_profile = "resource.wasi.encoding-inspect.v1"
convert_profile = "resource.wasi.encoding-utf8.v1"
multi_target_profile = "resource.wasi.encoding-convert.v1"
package_version = "0.4.0"
charsets = ["utf8", "utf16le", "utf16be", "gb18030", "big5", "shiftjis", "windows1252"]
error = obj(
    {"ok": {"type": "boolean", "const": False}, "error": obj({"code": string(64), "message": string(256)})}
)
inspect = obj(
    {
        "ok": {"type": "boolean", "const": True},
        "operation": {"type": "string", "const": "inspect"},
        "sourceByteCount": integer(1, 8 * 1024 * 1024),
        "encoding": string(40),
        "encodingLabel": string(80),
        "certain": {"type": "boolean"},
        "note": string(1024),
        "strictlyDecodable": {"type": "boolean"},
        "preview": string(1024),
    }
)
converted = obj(
    {
        "ok": {"type": "boolean", "const": True},
        "operation": {"type": "string", "const": "to_utf8"},
        "sourceByteCount": integer(1, 8 * 1024 * 1024),
        "sourceEncoding": {"type": "string", "enum": charsets},
        "targetEncoding": {"type": "string", "const": "utf8"},
        "outputByteCount": integer(0, 16 * 1024 * 1024),
        "bom": {"type": "boolean"},
        "characterCount": integer(0, 8 * 1024 * 1024),
        "preview": string(1024),
    }
)
multi_target = obj(
    {
        **converted["properties"],
        "operation": {"type": "string", "const": "convert"},
        "targetEncoding": {"type": "string", "enum": charsets},
        "bytePreviewHex": string(128),
    }
)
profiles = {
    "resource.input.types.v1": "=1.0.0-preview.1",
    "resource.output.types.v1": "=1.0.0-preview.1",
    "output.schema.v1": "=1.0.0-rc.1",
    "tool.directory.v1": "=1.0.0-preview.1",
    inspect_profile: "=1.0.0-preview.1",
    convert_profile: "=1.0.0-preview.1",
    multi_target_profile: "=1.0.0-preview.1",
}
caps = []
for suffix, title, schema, result, profile in [
    ("inspect", "检测文件编码", obj({}), inspect, inspect_profile),
    (
        "to_utf8",
        "文件转为 UTF-8",
        obj(
            {
                "sourceEncoding": {
                    "type": "string",
                    "title": "源编码（按检测结果选择并核对预览）",
                    "enum": charsets,
                },
                "bom": {"type": "boolean", "title": "输出UTF-8 BOM", "default": False},
            },
            ["sourceEncoding"],
        ),
        converted,
        convert_profile,
    ),
    (
        "convert",
        "转换文件编码",
        obj(
            {
                "sourceEncoding": {"type": "string", "title": "源编码", "enum": charsets},
                "targetEncoding": {"type": "string", "title": "目标编码", "enum": charsets},
                "bom": {"type": "boolean", "title": "写入 BOM（仅 UTF-8 或 UTF-16）", "default": False},
            },
            ["sourceEncoding", "targetEncoding"],
        ),
        multi_target,
        multi_target_profile,
    ),
]:
    caps.append(
        {
            "id": "devtools.encoding." + suffix,
            "title": title,
            "description": ("检查最多 8 MiB" if suffix == "inspect" else "转换最多 8 MiB")
            + "。需要明确选择并授权文件，不修改原文件。",
            "executionProfile": profile,
            "inputSchema": schema,
            "outputSchema": {"type": "object", "oneOf": [result, error]},
            "maxResultBytes": 8192,
            "resourceInputMimeTypes": ["text/plain", "application/octet-stream", "text/csv"],
            "directory": {
                "categoryId": "text",
                "aliases": [
                    title,
                    *(
                        ["UTF8", "转 UTF-8"]
                        if suffix == "to_utf8"
                        else ["文件编码", "编码转换", "GBK UTF16 UTF8", "file encoding"]
                    ),
                ],
                "description": "严格检查全文，转换结果可查看并确认另存。",
            },
        }
    )
manifest = {
    "schemaVersion": 2,
    "id": "com.zicode.devtools.encoding",
    "name": "ZiDevTools File Encoding",
    "displayName": "ZiDevTools 文件编码",
    "description": "检测已授权文件的编码，或严格转换到所选目标编码；不修改源文件。",
    "version": package_version,
    "publisher": "zicode",
    "license": "MIT",
    "engines": {"zicode": ">=0.4.2 <1.0.0", "pluginApi": "^1.0.0"},
    "requiredProfiles": profiles,
    "activationEvents": ["onCapability:" + c["id"] for c in caps],
    "runtime": {
        "wasi": "runtime/tools.wasm",
        "resourceInputProfile": "resource.wasi.input.draft2",
        "resourceOutputProfile": "resource.wasi.output.draft1",
    },
    "contributes": {"activities": [], "views": [], "capabilities": caps, "commands": [], "piTools": []},
    "permissions": {
        "required": [
            {
                "name": "resource.read",
                "reason": "每次调用只读取您明确选择并确认的一项文件快照；不会修改源文件。",
            }
        ],
        "optional": [],
    },
}
dump(folder / "plugin.json", manifest)
revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=root))
scope = "编码检查支持非空文件至 8 MiB，并对整个文件严格解码验证，预览最多 256 字符。文件编码转换支持 8 MiB 输入、16 MiB 输出，手选七种源和目标编码并明确确认另存。"
catalog = {
    "contract": "zicode.devtools-plugin/1.0.0-rc.1",
    "packageId": manifest["id"],
    "packageVersion": package_version,
    "source": {"revision": revision, "dirty": dirty},
    "requiredProfiles": profiles,
    "tools": [
        {
            "sourceToolId": "encoding-detect",
            "toolId": c["id"],
            "capabilityId": c["id"],
            "version": "1.2.0",
            "status": "candidate",
            "profile": "resource.wasi.input.draft2",
            "title": c["title"],
            "scope": scope,
        }
        for c in caps
    ],
    "deliveryStatus": "unsigned_provider_candidate_not_host_accepted",
}
dump(folder / "catalog.json", catalog)
(folder / "README.md").write_text(
    "# ZiDevTools 文件编码本机候选\n\n"
    + scope
    + "\n\nStudio 中搜索“检测文件编码”“文件转为 UTF-8”或“转换文件编码”。转换可选 UTF-8、UTF-16 LE/BE、GB18030、Big5、Shift_JIS 和 Windows-1252。UTF-8 和 UTF-16 可选择加 BOM。转换后有严格回读核验、目标字节预览及 SHA-256，保存需明确确认。\n\n多目标入口要求 Studio 支持 resource.wasi.encoding-convert.v1。候选未签名，待 Windows Host 验证。\n",
    encoding="utf-8",
)
cases = []


def add(
    name, data, cap="to_utf8", parameters=None, expected_text=None, expected_error=None, expected_bytes=None
):
    request = {
        "capabilityId": "devtools.encoding." + cap,
        "input": parameters
        if parameters is not None
        else ({} if cap == "inspect" else {"sourceEncoding": "utf8"}),
        "bytesBase64": base64.b64encode(data).decode(),
    }
    raw = subprocess.check_output(
        [
            str(
                root
                / (
                    "target/release/zi-encoding-wasi.exe"
                    if os.name == "nt"
                    else "target/release/zi-encoding-wasi"
                )
            )
        ],
        input=json.dumps(request, ensure_ascii=False).encode(),
        cwd=root,
    )
    expected = json.loads(raw)
    if expected_error:
        assert expected["error"]["code"] == expected_error, (name, expected)
    if expected_text is not None:
        out = base64.b64decode(expected["outputBase64"])
        assert out == expected_text.encode("utf-8"), (name, out)
    if expected_bytes is not None:
        assert base64.b64decode(expected["outputBase64"]) == expected_bytes, (name, expected)
    cases.append({"id": name, **request, "nativeExpected": expected})


texts = [
    ("utf8", "utf-8", "中文 😀\r\n"),
    ("utf16le", "utf-16-le", "中文 😀\r\n"),
    ("utf16be", "utf-16-be", "中文 😀\r\n"),
    ("gb18030", "gb18030", "测试订单\r\n"),
    ("big5", "big5", "繁體中文\r\n"),
    ("shiftjis", "shift_jis", "日本語\r\n"),
    ("windows1252", "cp1252", "Café €\r\n"),
]
for slug, codec, text in texts:
    data = text.encode(codec)
    add("convert-" + slug, data, parameters={"sourceEncoding": slug}, expected_text=text)
    add("inspect-" + slug, data, cap="inspect")
for slug, bom, codec in [
    ("utf8", b"\xef\xbb\xbf", "utf-8"),
    ("utf16le", b"\xff\xfe", "utf-16-le"),
    ("utf16be", b"\xfe\xff", "utf-16-be"),
]:
    data = bom + "ZiCode 中文\r\n".encode(codec)
    add("bom-" + slug, data, parameters={"sourceEncoding": slug}, expected_text="ZiCode 中文\r\n")
    add("inspect-bom-" + slug, data, cap="inspect")
for slug, codec, text in texts:
    add(
        "target-" + slug,
        text.encode("utf-8"),
        cap="convert",
        parameters={"sourceEncoding": "utf8", "targetEncoding": slug},
        expected_bytes=text.encode(codec),
    )
add(
    "target-utf16-bom",
    "😀\r\n".encode(),
    cap="convert",
    parameters={"sourceEncoding": "utf8", "targetEncoding": "utf16be", "bom": True},
    expected_bytes=b"\xfe\xff" + "😀\r\n".encode("utf-16-be"),
)
add(
    "target-unmappable",
    "中文".encode(),
    cap="convert",
    parameters={"sourceEncoding": "utf8", "targetEncoding": "windows1252"},
    expected_error="ENCODE_FAILED",
)
add(
    "target-invalid-bom",
    b"A",
    cap="convert",
    parameters={"sourceEncoding": "utf8", "targetEncoding": "big5", "bom": True},
    expected_error="INVALID_BOM",
)
add("ascii-uncertain", b"plain ASCII", cap="inspect")
add("utf16-no-bom-hint", b"A\0B\0", cap="inspect")
add("bom-only-to-empty", b"\xef\xbb\xbf", parameters={"sourceEncoding": "utf8"}, expected_text="")
add("with-output-bom", "中文".encode(), parameters={"sourceEncoding": "utf8", "bom": True})
for name, data, parameters, error in [
    ("empty", b"", {"sourceEncoding": "utf8"}, "EMPTY_RESOURCE"),
    ("wrong-bom", b"\xff\xfeA\0", {"sourceEncoding": "utf8"}, "DECODE_FAILED"),
    ("odd-utf16", b"\xff\xfeA", {"sourceEncoding": "utf16le"}, "DECODE_FAILED"),
    ("bad-utf8", b"\xff", {"sourceEncoding": "utf8"}, "DECODE_FAILED"),
    ("nul-binary", b"A\0B", {"sourceEncoding": "utf8"}, "DECODE_FAILED"),
    ("control-binary", b"A\x01B", {"sourceEncoding": "utf8"}, "DECODE_FAILED"),
]:
    add(name, data, parameters=parameters, expected_error=error)
add("exact-128k", b"a" * 131072, expected_text="a" * 131072)
add("over-128k", b"a" * 131073, expected_text="a" * 131073)
dump(folder / "fixtures.json", {"schemaVersion": 1, "nativeAlgorithmParity": True, "cases": cases})

(candidate / "runtime").mkdir()
shutil.copyfile(root / "target/wasm32-wasip1/plugin/zi-encoding-wasi.wasm", candidate / "runtime/tools.wasm")
shutil.copyfile(root / "LICENSE", candidate / "LICENSE")
(candidate / "NOTICE").write_text(
    "ZiDevTools encoding adapter, MIT. Shared algorithms: zi-encoding-core; third-party encoding_rs, chardetng, anyhow, serde, serde_json and base64 retain their upstream licenses. Local unsigned candidate; no credentials or native executable are included.\n",
    encoding="utf-8",
)
dump(
    candidate / "provenance.json",
    {
        "sourceRevision": revision,
        "dirty": dirty,
        "builtAt": datetime.now(timezone.utc).isoformat(),
        "adapter": "zi-encoding-wasi/0.1.0",
        "core": "zi-encoding-core/0.1.0",
        "signature": "unsigned",
        "wasmTarget": "wasm32-wasip1",
        "profile": "plugin",
    },
)
rows = []
for path in sorted(p for p in candidate.rglob("*") if p.is_file()):
    rows.append(
        {
            "path": path.relative_to(candidate).as_posix(),
            "size": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    )
index = hashlib.sha256(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
receipt = {
    "schemaVersion": 1,
    "pluginId": manifest["id"],
    "packageVersion": package_version,
    "signatureVerified": False,
    "files": rows,
    "fileCount": len(rows),
    "totalBytes": sum(x["size"] for x in rows),
    "directoryIndexSha256": index,
    "directoryIndexEncoding": {
        "hash": "SHA-256",
        "encoding": "UTF-8",
        "content": "files array in listed order",
        "objectKeyOrder": ["path", "size", "sha256"],
        "ensureAscii": False,
        "separators": [",", ":"],
        "trailingNewline": False,
    },
}
dump(candidate.with_name(candidate.name + "-verification.json"), receipt)
print(
    json.dumps(
        {
            "candidate": str(candidate),
            "cases": len(cases),
            "wasmBytes": (candidate / "runtime/tools.wasm").stat().st_size,
            "files": len(rows),
            "sourceRevision": revision,
        }
    )
)
