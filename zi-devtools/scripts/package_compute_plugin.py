if not __debug__:
    raise SystemExit("Packaging requires Python assertions")

import base64
import hashlib
import io
import json
import shutil
import subprocess
from pathlib import Path

from PIL import Image

R = Path(__file__).resolve().parents[1]
ID = "com.zicode.devtools.compute"
D = R / "release/plugin-candidates/compute-0.2.0-candidate-01"
OPS = [
    (
        "ascii.table",
        "ASCII 码表",
        "ascii-codes",
        "输入十进制、0x 十六进制、单个字符或名称，留空列出全部。选项留空。",
    ),
    (
        "symbols.search",
        "特殊字符与表情",
        "symbol-library",
        "输入查询词，留空列出全部；选项填全部、标点与排版、数学与单位、箭头与状态、表情或颜文字。",
    ),
    (
        "art.banner",
        "ASCII 标题字符画",
        "ascii-art",
        "输入最多40字符的标题；选项填单个填充字符或留空。结果含字符画和不支持字符计数。",
    ),
    (
        "art.image",
        "图片转 ASCII 字符画",
        "ascii-art",
        "输入 PNG/JPEG/WebP 的纯 Base64，最多8192字节、65536像素；选项填8至120的输出宽度，默认80。",
    ),
    (
        "qr.png",
        "二维码 PNG",
        "qr",
        "输入最多2048 UTF-8字节，选项留空；返回包含PNG dataUrl的JSON，可复制保存或在浏览器查看。",
    ),
    *[
        (
            f"quality.{f}",
            f"{f.upper()} 数据质量检查",
            "data-schema",
            "输入数据，选项留空；报告空值、空白、重复行和类型分布。",
        )
        for f in ["json", "csv", "tsv"]
    ],
    *[
        (
            f"transform.{op}",
            title,
            "data-transform",
            '输入CSV/TSV/JSON表格；选项为JSON，例如 {"format":"csv","column":"name","value":"新值"}。选择保留列时填写keep列名数组。返回预览和可复制CSV，原输入不修改。',
        )
        for op, title in [
            ("trim", "列去首尾空白"),
            ("lower", "列转小写"),
            ("upper", "列转大写"),
            ("empty_null", "列空字符串转null"),
            ("fill_null", "列填充null"),
            ("rename", "修改列名"),
            ("text", "列转文本"),
            ("integer", "列转整数"),
            ("number", "列转数字"),
            ("bool", "列转布尔值"),
            ("select", "选择保留列"),
        ]
    ],
    *[
        (
            f"merge.{op}",
            title,
            "csv-merge",
            '输入左表；选项为JSON，例如 {"format":"csv","right":"id,team\\n1,A","left_key":"id","right_key":"id"}。支持csv、tsv、json；返回报告、结果表与可复制CSV。',
        )
        for op, title in [
            ("left", "CSV 左连接"),
            ("inner", "CSV 内连接"),
            ("append", "CSV 按同名列追加"),
            ("columns", "CSV 按行号拼列"),
        ]
    ],
]
OPS.extend(
    [
        (
            "table.json",
            "表格转 JSON",
            "data",
            '输入CSV/TSV/JSON；选项JSON例如 {"format":"csv"}。可增加query关键词、sort列名、descending布尔值，返回可复制JSON与行数报告。',
        ),
        (
            "table.csv",
            "表格转 CSV",
            "data",
            '输入CSV/TSV/JSON；选项JSON例如 {"format":"json"}。可增加query关键词、sort列名、descending布尔值，返回带正确引号转义的CSV与行数报告。',
        ),
        (
            "table.query",
            "表格筛选与排序",
            "data",
            '输入表格；选项JSON例如 {"format":"csv","query":"Alice","sort":"age","descending":false,"output":"json"}。output支持csv/tsv/json；CSV字段保持文本，JSON数值按数值排序。不读取文件。',
        ),
    ]
)
cases = []


def add(op, text, options="", error=False, label=None):
    cases.append(
        dict(
            id=label or f"{op}-{len(cases)}",
            capabilityId="devtools.compute." + op,
            input=dict(text=text, options=options),
            expectedError="INVALID_INPUT" if error else None,
        )
    )


add("ascii.table", "")
add("ascii.table", "0x41")
add("ascii.table", "65")
add("ascii.table", "A")
add("ascii.table", "NUL")
add("ascii.table", "no-such-character")
add("ascii.table", "x", "invalid", True)
add("symbols.search", "")
add("symbols.search", "箭头", "箭头与状态")
add("symbols.search", "不存在")
add("symbols.search", "", "invalid", True)
add("art.banner", "Hi 42")
add("art.banner", "中?", "*")
add("art.banner", "x" * 41, error=True)
add("art.banner", "ok", "xx", True)
im = Image.new("RGBA", (8, 8), (0, 0, 0, 255))
b = io.BytesIO()
im.save(b, format="PNG")
black = base64.b64encode(b.getvalue()).decode()
add("art.image", black, "8")
add("art.image", black, "120")
add("art.image", "not base64", "8", True)
add("art.image", black, "7", True)
add("qr.png", "Hello ZiCode")
add("qr.png", "中文 https://example.com")
add("qr.png", "", error=True)
add("qr.png", "x" * 2049, error=True)
quality = '[{"x":1},{"x":null},{"x":" "},{"x":1}]'
add("quality.json", quality)
add("quality.json", '{"x":1}', error=True)
add("quality.json", '[{"x":1},{"x":2,"y":true}]')
for f, sep in [("csv", ","), ("tsv", "\t")]:
    add("quality." + f, f"x{sep}y\n1{sep} \n1{sep} ")
    add("quality." + f, f"x{sep}x\n1{sep}2", error=True)
    add("quality." + f, f'x{sep}y\n"a{sep}b"{sep}z')
values = {
    "trim": "  a  ",
    "lower": "ÄBC",
    "upper": "aß",
    "empty_null": "",
    "fill_null": None,
    "rename": "a",
    "text": 42,
    "integer": "42",
    "number": "1.5",
    "bool": "true",
    "select": "x",
}
for op, value in values.items():
    options = dict(
        format="json",
        column="x",
        value="filled" if op == "fill_null" else "newname" if op == "rename" else "",
        keep=["x"] if op == "select" else [],
    )
    add("transform." + op, json.dumps([{"x": value, "y": 2}], ensure_ascii=False), json.dumps(options))
    wrong = options | {"column": "missing", "keep": ["missing"]}
    add("transform." + op, '[{"x":1}]', json.dumps(wrong), True)
add("transform.integer", '[{"x":"1.5"}]', '{"format":"json","column":"x"}', True)
add("transform.rename", '[{"x":1,"y":2}]', '{"format":"json","column":"x","value":"y"}', True)
add("transform.bool", '[{"x":"yes"}]', '{"format":"json","column":"x"}', True)
for op in ["left", "inner", "append", "columns"]:
    right = "id,name\n1,X\n1,Y" if op in ["left", "inner"] else "name,id\nX,3\nY,4"
    add(
        "merge." + op,
        "id,name\n1,A\n2,B",
        json.dumps(dict(format="csv", right=right, left_key="id", right_key="id")),
    )
    add(
        "merge." + op,
        "id,name\n1,A",
        json.dumps(dict(format="csv", right="bad\nX\nY", left_key="missing", right_key="missing")),
        True,
    )
add(
    "merge.left",
    '[{"id":1},{"id":"1"},{"id":null}]',
    json.dumps(
        dict(
            format="json",
            right='[{"id":1,"v":"number"},{"id":"1","v":"string"}]',
            left_key="id",
            right_key="id",
        )
    ),
)
for op in ["quality.json", "transform.trim", "merge.left"]:
    add(op, "bad", "{}", True)

table_start = len(cases)
for op in ["table.json", "table.csv", "table.query"]:
    add(op, 'id,name\n2,"a,b"\n10,中', '{"format":"csv"}')
    add(op, '[{"id":10,"name":"B"},{"id":2,"name":"A"},{"id":null}]', '{"format":"json","sort":"id"}')
    add(op, "id\tname\n1\t中\n2\t国", '{"format":"tsv","query":"不存在"}')
    add(op, '[{"x":true,"v":[1]},{"x":null}]', '{"format":"json","descending":true}')
    add(op, "x,x\n1,2", '{"format":"csv"}', True)
    add(op, "x\n1", '{"format":"csv","sort":"missing"}', True)
    add(op, "x\n1", '{"format":"xml"}', True)
    add(op, "[]", '{"format":"json"}', True)
    add(op, "x\n1", '{"format":"csv","descending":"yes"}', True)
add(
    "table.query",
    "id,name\n1,Alice\n2,bob\n3,ALICE",
    '{"format":"csv","query":"alice","sort":"id","descending":true,"output":"tsv"}',
)
add("table.query", "x\n1", '{"format":"csv","output":"xml"}', True)
add("table.query", "x\n1", '{"format":"csv","unknown":true}', True)
add("table.csv", "x\n1", '{"format":"csv","output":"json"}', True)

assert not D.exists() and not Path(str(D) + "-verification.json").exists(), (
    "Immutable candidate exists; choose a new candidate"
)
D.mkdir(parents=True)
(D / "runtime").mkdir()
wasm = R / "target/wasm32-wasip1/plugin/zi-studio-compute-wasi.wasm"
assert wasm.stat().st_size <= 2 * 1024 * 1024, wasm.stat().st_size
shutil.copyfile(wasm, D / "runtime/tools.wasm")


def write(p, v):
    p.write_text(json.dumps(v, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


native = R / "target/debug/zi-studio-compute-wasi.exe"
for case in cases:
    req = dict(
        pluginId=ID,
        sceneId="programming",
        capabilityId=case["capabilityId"],
        commandId=None,
        input=case["input"],
    )
    result = json.loads(
        subprocess.check_output([str(native)], input=json.dumps(req, ensure_ascii=False).encode())
    )
    assert result["ok"] == (not case["expectedError"]), (case, result)
    if result["ok"]:
        case["expectedText"] = result["data"]["text"]
    else:
        assert result["error"]["code"] == case["expectedError"]

# The original compute 0.1.0 candidate 02 cases are immutable. Compare all
# inputs and expected outputs without requiring an old build directory.
baseline = json.dumps(cases[:table_start], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
assert hashlib.sha256(baseline.encode()).hexdigest() == "5bf08ea7147b37b87dc9ba83c512cadb75e23024c5f9e6c16bfeae751c703e63", "compute fixture drift"
first = json.loads(
    next(
        c["expectedText"]
        for c in cases[table_start:]
        if c["capabilityId"].endswith("table.json") and not c["expectedError"]
    )
)
assert json.loads(first["text"]) == [{"id": "2", "name": "a,b"}, {"id": "10", "name": "中"}]
query = json.loads(
    next(
        c["expectedText"]
        for c in reversed(cases)
        if c["capabilityId"].endswith("table.query") and not c["expectedError"]
    )
)
assert query["selectedRows"] == 2 and query["text"] == "id\tname\n3\tALICE\n1\tAlice\n"


# Independent semantic expectations, beyond adapter parity.
def text(op):
    return next(
        c["expectedText"]
        for c in cases
        if c["capabilityId"] == "devtools.compute." + op and not c["expectedError"]
    )


assert len(json.loads(text("ascii.table"))) == 128
assert "####" in json.loads(text("art.banner"))["art"]
assert text("art.image") == ("@" * 8 + "\n") * 4
assert json.loads(text("quality.json"))["duplicateRowsAfterFirst"] == 1
assert json.loads(text("quality.json"))["columns"][0]["missingOrNull"] == 1
for op, expected in [
    ("trim", "a"),
    ("lower", "äbc"),
    ("upper", "ASS"),
    ("empty_null", None),
    ("fill_null", "filled"),
    ("text", "42"),
    ("integer", 42),
    ("number", 1.5),
    ("bool", True),
]:
    assert json.loads(text("transform." + op))["data"]["rows"][0][0] == expected, op
assert json.loads(text("transform.rename"))["data"]["headers"][0] == "newname"
assert json.loads(text("transform.select"))["data"]["headers"] == ["x"]
for op, count in [("left", 3), ("inner", 2), ("append", 4), ("columns", 2)]:
    assert len(json.loads(text("merge." + op))["data"]["rows"]) == count
for c in cases:
    if c["capabilityId"].endswith("qr.png") and not c["expectedError"]:
        q = json.loads(c["expectedText"])
        image = Image.open(io.BytesIO(base64.b64decode(q["dataUrl"].split(",")[1]))).convert("RGBA")
        assert image.size == (q["width"], q["height"])
        assert image.getpixel((0, 0)) == (255, 255, 255, 255)
        assert image.getpixel((24, 24)) == (0, 0, 0, 255)
schema = dict(
    type="object",
    properties=dict(text=dict(type="string", maxLength=8192), options=dict(type="string", maxLength=16384)),
    required=["text"],
    additionalProperties=False,
)
caps = []
pis = []
catalog = []
versions = {
    t["id"]: t["tool_version"]
    for t in json.loads((R / "docs/tools.json").read_text(encoding="utf-8"))["tools"]
}
for op, title, source, description in OPS:
    cap = "devtools.compute." + op
    caps.append(
        dict(
            id=cap,
            title=title,
            inputSchema=schema,
            directory=dict(
                categoryId="data"
                if source in ["data", "data-schema", "data-transform", "csv-merge"]
                else "text",
                aliases=[source, op],
                description=description,
            ),
        )
    )
    pis.append(
        dict(
            name="devtools_compute_" + op.replace(".", "_"),
            title=title,
            description=description,
            capability=cap,
            inputSchema=schema,
        )
    )
    catalog.append(
        dict(
            sourceToolId=source,
            sourceVersion=versions[source],
            capabilityId=cap,
            title=title,
            scope=description,
        )
    )
write(
    D / "plugin.json",
    dict(
        schemaVersion=2,
        id=ID,
        name="ZiDevTools Compute",
        displayName="ZiDevTools 字符与表格工具",
        description="ASCII、符号、字符画、二维码、数据质量、列变换、CSV合并及表格筛选转换；共享原生Rust算法。",
        version="0.2.0",
        publisher="zicode",
        engines=dict(zicode=">=0.5.3 <1.0.0", pluginApi="^1.0.0"),
        requiredProfiles={"tool.directory.v1": "=1.0.0-preview.1"},
        activationEvents=["onCapability:" + c["id"] for c in caps],
        runtime=dict(wasi="runtime/tools.wasm"),
        contributes=dict(activities=[], views=[], capabilities=caps, commands=[], piTools=pis),
        permissions=dict(
            required=[],
            optional=[dict(name="pi.tools.register", reason="允许AI调用用户显式输入的本地字符和表格计算。")],
        ),
    ),
)
write(
    D / "catalog.json",
    dict(contract="zicode.devtools-plugin/1.0.0-rc.1", packageId=ID, packageVersion="0.2.0", tools=catalog),
)
write(D / "fixtures.json", dict(cases=cases, independentSemanticAssertions=True))
shutil.copyfile(R / "LICENSE", D / "LICENSE")
(D / "NOTICE").write_text(
    "Uses shared ZiDevTools Rust cores and serde, serde_json, csv, image, qrcode, png, base64 and their dependencies under MIT/Apache/BSD-compatible licenses. No host sources, data, credentials, executable delegation or network access.\n",
    encoding="utf-8",
)
(D / "README.md").write_text(
    "# 字符与表格工具\n\n8项源工具，26个有界纯计算操作。工具目录说明包含每项输入示例；Host生成text和options表单。默认只处理输入，结果支持复制。\n\ntext最多8192 UTF-8字节、options最多16384字节，请求/结果48KiB；图片采用Base64显式输入且最多65536像素，二维码最多2048字节。共享原生Rust算法，保留原生工具；不包括原生文件选择、保存、撤销和大输入工作流。unsigned本地目录，签名与其他平台不属于本次Windows可用条件。\n",
    encoding="utf-8",
)
write(
    D / "provenance.json",
    dict(
        revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=R, text=True).strip(),
        dirty=True,
        contract="1.0.0-rc.1",
        limits=dict(
            requestBytes=49152, resultBytes=49152, workerDeadlineMs=5000, fuel=10000000, memoryMiB=64
        ),
    ),
)
files = []
for p in sorted(D.rglob("*")):
    if p.is_file():
        b = p.read_bytes()
        files.append(
            dict(path=p.relative_to(D).as_posix(), size=len(b), sha256=hashlib.sha256(b).hexdigest())
        )
write(
    Path(str(D) + "-verification.json"),
    dict(
        schemaVersion=1,
        pluginId=ID,
        packageVersion="0.2.0",
        signatureVerified=False,
        files=files,
        fileCount=len(files),
        totalBytes=sum(f["size"] for f in files),
        directoryIndexSha256=hashlib.sha256(
            json.dumps(files, ensure_ascii=False, separators=(",", ":")).encode()
        ).hexdigest(),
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
print(
    json.dumps(dict(package=str(D), operations=len(OPS), fixtures=len(cases), wasmBytes=wasm.stat().st_size))
)
