"""Package an independent timezone View over the existing verified WASI runtime."""

if not __debug__:
    raise SystemExit("Packaging requires Python assertions")

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

R = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument("--candidate-name", default="timezone-0.2.0-candidate-01")
p.add_argument("--verify-only", action="store_true")
args = p.parse_args()
assert re.fullmatch(r"timezone-0\.2\.0-candidate-\d{2}", args.candidate_name)
D = R / "release/plugin-candidates" / args.candidate_name
base = R / "release/plugin-candidates/timezone-0.1.0-candidate-01"
templates = R / "plugins/timezone"


def dump(path, value):
    path.write_bytes((json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def index(root):
    return [
        {
            "path": p.relative_to(root).as_posix(),
            "size": p.stat().st_size,
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
        }
        for p in sorted(root.rglob("*"))
        if p.is_file()
    ]


def verify(root):
    receipt = json.loads(Path(str(root) + "-verification.json").read_text(encoding="utf-8"))
    actual = index(root)
    assert (
        actual == receipt["files"]
        and len(actual) == receipt["fileCount"]
        and sum(f["size"] for f in actual) == receipt["totalBytes"]
    )
    assert (
        hashlib.sha256(json.dumps(actual, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
        == receipt["directoryIndexSha256"]
    )
    return receipt


if args.verify_only:
    verify(D)
    print(json.dumps({"verified": True, "files": len(index(D))}))
    raise SystemExit()
assert not D.exists() and not Path(str(D) + "-verification.json").exists(), "Use a fresh immutable candidate"
verify(base)
manifest = json.loads((base / "plugin.json").read_text(encoding="utf-8"))
manifest["version"] = "0.2.0"
manifest["description"] = "离线时区工作台：目的时区列表、可读时间表格、重复时刻选择，使用同一已验证WASI核心。"
manifest["requiredProfiles"].update(
    {"tool.open.v1": "=1.0.0-preview.1", "view.operation.directory.v1": "=1.0.0-preview.1"}
)
manifest["activationEvents"].insert(0, "onView:devtools.timezone.main")
manifest["contributes"]["activities"] = [{"id": "devtools.timezone", "title": "时区工作台", "order": 872}]
manifest["contributes"]["views"] = [
    {
        "id": "devtools.timezone.main",
        "activity": "devtools.timezone",
        "location": "main",
        "title": "时区工作台",
        "entry": "views/main.html",
    }
]
manifest["contributes"]["viewOperations"] = [
    {
        "id": "devtools.timezone.workbench",
        "title": "时区工作台",
        "viewId": "devtools.timezone.main",
        "sourceToolId": "time-zone",
        "directory": {
            "categoryId": "data",
            "aliases": ["多时区表格", "跨时区会议", "时区转换界面", "timezone workbench"],
            "description": "打开时区列表和可读结果表格；保留当前输入，不自动检查或转换。",
        },
    }
]
catalog = json.loads((base / "catalog.json").read_text(encoding="utf-8"))
catalog["packageVersion"] = "0.2.0"
catalog["tools"].append(
    {
        "sourceToolId": "time-zone",
        "sourceVersion": "0.1.3",
        "operationId": "devtools.timezone.workbench",
        "kind": "view-operation",
        "title": "时区工作台",
        "scope": "只打开专用时区界面；计算通过原两项公开WASI能力显式执行。",
    }
)
D.mkdir(parents=True)
dump(D / "plugin.json", manifest)
dump(D / "catalog.json", catalog)
readme = """# 时区工作台 0.2.0

Studio工具页搜索“时区工作台”，打开同名入口即可使用目的时区列表、较早/较晚候选和结果表格。原“多时区时间转换”“本地时间有效性检查”参数表单仍保留；专用界面只通过公开SDK调用同一两项WASI能力，不复制算法或访问网络。

填写来源日期时间与IANA时区，添加最多8个目的时区，再点击转换。重复时间需明确选择较早/较晚；不存在时显示前后有效分钟并保留输入。打开和定位不自动计算。结果以中文列标题表格显示，可选中复制，原始JSON默认折叠。编辑后清除旧结果，返回中的旧结果不会覆盖新输入。未添加的时区输入先提示处理，避免悄悄忽略。

来源时间64UTF-8字节、来源时区128、目的列表1024；原5秒/10M fuel/64MiB、48KiB结果不变。规则来自chrono-tz0.10.4离线数据，历史秒级偏移保留；附近有效时间以一分钟间隔、保留输入秒，不声称秒级最近边界。只在当前窗口保存草稿，关闭/离开使用Studio的未保存提示；清空需本页确认，可取消。不写文件、笔记、系统设置或持久化数据库，不调用模型、不创建任务。

此包复用冻结timezone-0.1.0-candidate-01的WASM字节，新增View和一个只定位入口。完整工具验收范围另见本地交付记录；unsigned本机候选，不发布。
"""
(D / "README.md").write_bytes(readme.encode())
for name in ["fixtures.json", "LICENSE", "NOTICE"]:
    shutil.copyfile(base / name, D / name)
(D / "runtime").mkdir()
shutil.copyfile(base / "runtime/tools.wasm", D / "runtime/tools.wasm")
(D / "views").mkdir()
shutil.copyfile(templates / "views/main.html", D / "views/main.html")
runtime_sha = hashlib.sha256((D / "runtime/tools.wasm").read_bytes()).hexdigest()
dump(
    D / "provenance.json",
    {
        "sourceRevision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=R, text=True).strip(),
        "dirty": True,
        "builtAt": datetime.now(timezone.utc).isoformat(),
        "interfaceOnlyUpdate": True,
        "runtimeSourceCandidate": base.name,
        "runtimeSha256": runtime_sha,
        "core": "zi-time-zone-core/0.1.0",
        "adapter": "zi-timezone-wasi/0.1.0",
        "sourceToolVersion": "0.1.3",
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
files = index(D)
dump(
    Path(str(D) + "-verification.json"),
    {
        "schemaVersion": 1,
        "pluginId": manifest["id"],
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
        {
            "candidate": str(D),
            "version": "0.2.0",
            "files": len(files),
            "runtimeUnchanged": (base / "runtime/tools.wasm").read_bytes()
            == (D / "runtime/tools.wasm").read_bytes(),
            "runtimeSha256": runtime_sha,
        }
    )
)
