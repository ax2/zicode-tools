"""Independent Python vectors -> native adapter -> real Studio production Worker.
No Host sources/configuration or user files are imported. Explicit Worker EXE only.
"""

import argparse
import colorsys
import hashlib
import ipaddress
import itertools
import json
import random
import subprocess
import time
from pathlib import Path

R = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument("--worker-exe", type=Path, required=True)
p.add_argument("--output", type=Path, required=True)
a = p.parse_args()
packages = {
    "transforms": R / "release/plugin-candidates/transforms-0.1.1-candidate-01",
    "inspect": R / "release/plugin-candidates/inspect-0.1.3-candidate-01",
}
native = {
    "transforms": R / "target/release/zi-text-wasi.exe",
    "inspect": R / "target/release/zi-inspect-wasi.exe",
}
cases = []


def add(source, name, operation, text, expected=None, error=None, host_rejects=False):
    group = "transforms" if source == "number" else "inspect"
    cases.append(
        {
            "id": source + "-" + name,
            "sourceToolId": source,
            "pluginId": "com.zicode.devtools." + group,
            "capabilityId": "devtools." + group + "." + operation,
            "input": {"text": text},
            "expectedText": expected,
            "expectedError": error,
            "hostRejects": host_rejects,
        }
    )


def number_result(n):
    sign = "-" if n < 0 else ""
    x = abs(n)
    return f"十进制  {n}\n二进制  {sign}0b{x:b}\n八进制  {sign}0o{x:o}\n十六进制  {sign}0x{x:X}"


def digits(n, b):
    return format(abs(n), {2: "b", 8: "o", 10: "d", 16: "X"}[b])


rng = random.Random(20261027)
values = [
    0,
    1,
    -1,
    255,
    -255,
    2**53 - 1,
    2**53,
    2**53 + 1,
    -(2**53 + 1),
    2**63 - 1,
    2**63,
    -(2**63),
    2**127 - 1,
    -(2**127),
] + [rng.randrange(-(2**127), 2**127) for _ in range(8)]
for base in [2, 8, 10, 16]:
    op = "number.from" + str(base)
    prefix = {2: "0b", 8: "0o", 10: "", 16: "0X"}[base]
    for i, n in enumerate(values):
        raw = ("-" if n < 0 else "+" if i % 3 == 0 else "") + (prefix if i % 2 else "") + digits(n, base)
        if i % 4 == 0:
            raw = "\u3000" + raw + "\n"
        add("number", f"base{base}-value{i}", op, raw, number_result(n))
    for n in [0, 123, -123]:
        add(
            "number",
            f"base{base}-underscores-{n}",
            op,
            ("-" if n < 0 else "") + prefix + "_".join(digits(n, base)),
            number_result(n),
        )
    for label, raw in [
        ("digit", {2: "2", 8: "8", 10: "f", 16: "G"}[base]),
        ("wide-digits", "１２３"),
        ("inner-space", "1 0"),
        ("empty", ""),
        ("only-sign", "-"),
        ("positive-overflow", digits(2**127, base)),
        ("negative-overflow", "-" + digits(-(2**127) - 1, base)),
    ]:
        add("number", f"base{base}-bad-{label}", op, raw, error="INVALID_INPUT")
add("number", "negative-zero", "number.from10", "-0", number_result(0))
add("number", "max-raw-zero", "number.from10", "0" * 8192, number_result(0))
add("number", "max-raw-underscores", "number.from16", "_" * 8189 + "0xF", number_result(15))
add("number", "max-utf8-whitespace", "number.from10", "\u3000" * 2730 + " 0", number_result(0))


def color_result(rgb):
    red, green, blue = rgb
    h, l, s = colorsys.rgb_to_hls(red / 255, green / 255, blue / 255)
    return f"HEX  #{red:02X}{green:02X}{blue:02X}\nRGB  rgb({red}, {green}, {blue})\nHSL  hsl({h * 360:.0f}, {s * 100:.0f}%, {l * 100:.0f}%)"


colors = (
    list(itertools.product([0, 128, 255], repeat=3))
    + [(v, v, v) for v in [1, 127, 254]]
    + [(rng.randrange(256), rng.randrange(256), rng.randrange(256)) for _ in range(16)]
)
for i, rgb in enumerate(colors):
    add("color", f"rgb{i}", "color.convert", f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}", color_result(rgb))
for text in ["000", "fff", "f80", "abc", "123", "369", "FFF", "AbC"]:
    rgb = tuple(int(c * 2, 16) for c in text)
    add("color", "short-" + text, "color.convert", text, color_result(rgb))
add("color", "trim-multiple-hash", "color.convert", " \t###f80\n", color_result((255, 136, 0)))
add("color", "max-raw-ascii", "color.convert", " " * 8188 + "#f80", color_result((255, 136, 0)))
add("color", "max-raw-hashes", "color.convert", "#" * 8189 + "fff", color_result((255, 255, 255)))
for i, text in enumerate(
    ["", "#1234", "#12345678", "#GGG", "rgb(255,0,0)", "hsl(0,100%,50%)", "＃fff", "#ff ff", "##"]
):
    add("color", f"bad{i}", "color.convert", text, error="INVALID_INPUT")


def cidr_result(addr, prefix):
    network = ipaddress.ip_network(f"{addr}/{prefix}", strict=False)
    first, last = int(network.network_address), int(network.broadcast_address)
    count = network.num_addresses
    if prefix < 31:
        first += 1
        last -= 1
        usable = count - 2
    else:
        usable = count
    return f"网络地址  {network.network_address}/{prefix}\n子网掩码  {network.netmask}\n地址上界  {network.broadcast_address}\n地址总数  {count}\n可用地址  {usable}\n可用范围  {ipaddress.IPv4Address(first)} — {ipaddress.IPv4Address(last)}\n\n/31 按 RFC 3021 点对点链路计算；/32 表示单一主机。"


for prefix in range(33):
    for name, addr in [("zero", "0.0.0.0"), ("last", "255.255.255.255"), ("host", "198.51.100.151")]:
        add("cidr", f"prefix{prefix}-{name}", "cidr.inspect", f"{addr}/{prefix}", cidr_result(addr, prefix))
raw = "198.51.100.151/24"
add("cidr", "max-raw-ascii", "cidr.inspect", " " * (8192 - len(raw)) + raw, cidr_result("198.51.100.151", 24))
add("cidr", "trim", "cidr.inspect", "\u3000 127.0.0.1/32\n", cidr_result("127.0.0.1", 32))
for i, text in enumerate(
    [
        "",
        "::1/64",
        "1.1.1.1",
        "1.1.1.1/33",
        "1.1.1.1/-1",
        "256.1.1.1/8",
        "01.1.1.1/8",
        "1.1.1.1/ 24",
        "1.1.1.1/2/3",
        "1.1.1.1/x",
        "1.1.1.1/4294967296",
    ]
):
    add("cidr", f"bad{i}", "cidr.inspect", text, error="INVALID_INPUT")
for source, op in [("number", "number.from10"), ("color", "color.convert"), ("cidr", "cidr.inspect")]:
    add(source, "transport-ascii-over", op, "a" * 8193, error="INPUT_TOO_LARGE", host_rejects=True)
    add(source, "transport-utf8-over", op, "\u3000" * 2731 + "0", error="INPUT_TOO_LARGE")
report = {
    "startedAt": time.time(),
    "passed": False,
    "algorithmReferences": {
        "number": "Python arbitrary precision int formatting and independent signed128 bounds",
        "color": "Python standard-library colorsys.rgb_to_hls",
        "cidr": "Python standard-library ipaddress IPv4Network, every prefix0..32",
    },
    "workerExeSha256": hashlib.sha256(a.worker_exe.read_bytes()).hexdigest(),
    "modules": {
        group: hashlib.sha256((path / "runtime/tools.wasm").read_bytes()).hexdigest()
        for group, path in packages.items()
    },
    "cases": [],
}
try:
    for i, sample in enumerate(cases):
        group = sample["pluginId"].rsplit(".", 1)[1]
        wire = {
            "pluginId": sample["pluginId"],
            "sceneId": "programming",
            "capabilityId": sample["capabilityId"],
            "commandId": None,
            "input": sample["input"],
        }
        data = json.dumps(wire, ensure_ascii=False).encode()
        result = json.loads(
            subprocess.check_output(
                [str(native[group])], input=data, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW
            )
        )
        if sample["expectedError"]:
            assert (
                result["ok"] is False
                and result["data"] is None
                and result["error"]["code"] == sample["expectedError"]
            ), (sample["id"], result)
        else:
            assert (
                result["ok"] is True
                and result["error"] is None
                and result["data"]["text"] == sample["expectedText"]
            ), (sample["id"], result, sample["expectedText"])
        process = subprocess.run(
            [str(a.worker_exe), "--zicode-plugin-worker"],
            input=json.dumps(
                {"workerPath": str(packages[group] / "runtime/tools.wasm"), "workerKind": "wasi", **wire},
                ensure_ascii=False,
            ).encode(),
            capture_output=True,
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        worker = json.loads(process.stdout)
        assert process.returncode == 0 and worker["ok"] and worker["result"] == result, (
            sample["id"],
            worker,
            result,
        )
        report["cases"].append(
            {
                **sample,
                "nativeExpected": result,
                "nativeWasiParity": True,
                "independentExpectedChecked": sample["expectedText"] is not None,
                "passed": True,
            }
        )
        if (i + 1) % 25 == 0:
            print(json.dumps({"completed": i + 1, "total": len(cases)}), flush=True)
    report["passed"] = True
    report["completedAt"] = time.time()
    report["counts"] = {
        source: sum(s["sourceToolId"] == source for s in cases) for source in ["number", "color", "cidr"]
    }
finally:
    a.output.write_bytes((json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode())
print(json.dumps({"passed": report["passed"], "cases": len(report["cases"]), "counts": report.get("counts")}))
