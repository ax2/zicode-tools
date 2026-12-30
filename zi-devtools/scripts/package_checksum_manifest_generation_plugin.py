"""Freeze manifest generator candidate 0.2.0, keeping all prior directories intact."""

if not __debug__:
    raise SystemExit("Packaging requires Python assertions")

import copy
import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

R = Path(__file__).resolve().parents[1]
D = R / "release/plugin-candidates/checksum-manifest-0.2.0-candidate-01"
OLD = R / "release/plugin-candidates/checksum-manifest-0.1.0-candidate-01"
assert not D.exists() and not Path(str(D) + "-verification.json").exists(), "Immutable candidate exists"
ID = "com.zicode.devtools.checksum-manifest"
CAP = "devtools.checksum-manifest.generate"


def dump(p, v):
    p.write_text(json.dumps(v, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


m = json.loads((OLD / "plugin.json").read_text(encoding="utf-8"))
m["version"] = "0.2.0"
m["activationEvents"].append("onCapability:" + CAP)
schema = {
    "type": "object",
    "properties": {
        "files": copy.deepcopy(m["contributes"]["capabilities"][0]["inputSchema"]["properties"]["files"])
    },
    "required": ["files"],
    "additionalProperties": False,
}
description = "按明确提供的文件名和已计算SHA-256生成标准SHA256SUMS；最多64项/32KiB清单。不会读取或写入文件，另存需宿主单独预览确认。"
m["description"] += " 支持由已计算摘要生成清单。"
m["contributes"]["capabilities"].append(
    {
        "id": CAP,
        "title": "生成 SHA256SUMS 清单",
        "description": description,
        "inputSchema": schema,
        "maxResultBytes": 49152,
        "directory": {
            "categoryId": "files",
            "aliases": ["checksum", "SHA256SUMS", "生成清单"],
            "description": description,
        },
    }
)
catalog = json.loads((OLD / "catalog.json").read_text(encoding="utf-8"))
catalog["packageVersion"] = "0.2.0"
catalog["tools"].append(
    {
        "sourceToolId": "checksum-manifest",
        "sourceVersion": "1.0.0",
        "capabilityId": CAP,
        "title": "生成 SHA256SUMS 清单",
        "scope": description,
    }
)
cases = json.loads((OLD / "fixtures.json").read_text(encoding="utf-8"))["cases"]


def native(cap, inp):
    req = {"pluginId": ID, "sceneId": "programming", "capabilityId": cap, "commandId": None, "input": inp}
    return json.loads(
        subprocess.check_output(
            [str(R / "target/debug/zi-manifest-wasi.exe")], input=json.dumps(req, ensure_ascii=False).encode()
        )
    )


for c in cases:
    assert native(c["capabilityId"], c["input"]) == c["nativeExpected"], c["id"]


def add(name, files, expected=None, invalid=False, extra=None):
    inp = {"files": files, **(extra or {})}
    out = native(CAP, inp)
    if invalid:
        assert out["ok"] is False and out["error"]["code"] == "INVALID_INPUT", (name, out)
    else:
        assert out == {
            "contractVersion": "1.0.0-rc.1",
            "ok": True,
            "data": {"text": expected},
            "error": None,
        }, (name, out)
    cases.append({"id": name, "capabilityId": CAP, "input": inp, "nativeExpected": out})


a = "a" * 64
b = "b" * 64
add(
    "generate-sorted",
    [{"name": "z.txt", "sha256": b.upper()}, {"name": "a.txt", "sha256": a}],
    f"{a}  a.txt\n{b}  z.txt\n",
)
add("generate-unicode", [{"name": "中文 文件.txt", "sha256": a}], f"{a}  中文 文件.txt\n")
add(
    "generate-64",
    [{"name": f"{i:02}.txt", "sha256": a} for i in reversed(range(64))],
    "".join(f"{a}  {i:02}.txt\n" for i in range(64)),
)
add("generate-empty", [], invalid=True)
add("generate-duplicate", [{"name": "a", "sha256": a}, {"name": "A", "sha256": b}], invalid=True)
add("generate-path", [{"name": "../private", "sha256": a}], invalid=True)
add("generate-bad-hash", [{"name": "a", "sha256": "bad"}], invalid=True)
add("generate-over-output", [{"name": "x" * 32702, "sha256": a}], invalid=True)
add("generate-wrong-shape", [{"name": "a", "sha256": a}], extra={"manifest": "unwanted"}, invalid=True)
T = D
T.mkdir(parents=True)
dump(T / "plugin.json", m)
dump(T / "catalog.json", catalog)
dump(T / "fixtures.json", {"schemaVersion": 1, "independentSemanticAssertions": True, "cases": cases})
(T / "README.md").write_text(
    "# 校验清单核对与生成\n\n"
    + m["description"]
    + "\n\n生成与核对共用原生 zi-files-core。插件只计算，不读取目录或写入目标；可信父界面可提供确认文件快照的实际摘要，并独立确认保存。原生完整同目录64文件、物理文件身份/缺失/读取错误等仍待接入。当前为未签名候选，需真实Host/Worker与保存交互验收。\n",
    encoding="utf-8",
)
(D / "runtime").mkdir()
shutil.copyfile(R / "target/wasm32-wasip1/plugin/zi-manifest-wasi.wasm", D / "runtime/tools.wasm")
shutil.copyfile(R / "LICENSE", D / "LICENSE")
shutil.copyfile(OLD / "NOTICE", D / "NOTICE")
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
        "packageVersion": "0.2.0",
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
        {"candidate": str(D), "cases": len(cases), "wasmBytes": (D / "runtime/tools.wasm").stat().st_size}
    )
)
