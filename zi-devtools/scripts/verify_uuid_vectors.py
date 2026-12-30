"""Verify shared deterministic UUID formatting through native and actual Studio Worker.

The conformance example has explicit bytes, is not the production generator, and is never packaged.
"""

import argparse
import hashlib
import json
import subprocess
import uuid
from pathlib import Path

R = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument("--worker-exe", type=Path, required=True)
p.add_argument("--output", type=Path, required=True)
args = p.parse_args()
native = R / "target/release/examples/uuid_vectors.exe"
wasm = R / "target/wasm32-wasip1/plugin/examples/uuid_vectors.wasm"
production = R / "target/wasm32-wasip1/plugin/zi-uuid-wasi.wasm"
assert args.worker_exe.is_file() and native.is_file() and wasm.is_file() and production.is_file()
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(wasm) != sha(production), "Never package the deterministic conformance adapter as the generator"
vectors = [
    ("all-zero", [0] * 16),
    ("all-ff", [255] * 16),
    ("rfc9562-a4", list(bytes.fromhex("919108f752d133205bacf847db4148a8"))),
]
for i in range(16):
    value = [0] * 16
    value[i] = 255
    vectors.append((f"octet-{i}", value))
rows = []
for name, value in vectors:
    input = {"bytes": value}
    wire = {
        "pluginId": "com.zicode.devtools.uuid-conformance",
        "sceneId": "programming",
        "capabilityId": "devtools.uuid.vector",
        "commandId": None,
        "input": input,
    }
    raw = json.dumps(wire).encode()
    n = json.loads(
        subprocess.check_output(
            [str(native)], input=raw, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW
        )
    )
    worker = {"workerPath": str(wasm), "workerKind": "wasi", **wire}
    process = subprocess.run(
        [str(args.worker_exe), "--zicode-plugin-worker"],
        input=json.dumps(worker).encode(),
        capture_output=True,
        timeout=5,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    result = json.loads(process.stdout)
    assert process.returncode == 0 and result["ok"], (name, result)
    assert result["result"] == n, (name, result, n)
    expected = str(uuid.UUID(bytes=bytes(value), version=4))
    assert n["ok"] and n["data"]["text"] == expected, (name, n, expected)
    rows.append(
        {"id": name, "nativeWorkerParity": True, "pythonReferenceMatched": True, "expected": expected}
    )
    print(json.dumps({"case": name, "passed": True}))
report = {
    "passed": True,
    "cases": len(rows),
    "rows": rows,
    "productionModuleSha256": sha(production),
    "conformanceModuleSha256": sha(wasm),
    "workerExecutableSha256": sha(args.worker_exe),
    "execution": "Actual installed Studio --zicode-plugin-worker, default compute fuel/memory; parent enforces five-second deadline",
    "scope": "Fixed byte formatting parity only; production entropy and Host admission are verified separately",
    "conformanceExamplePackaged": False,
}
args.output.write_bytes((json.dumps(report, indent=2) + "\n").encode())
print(json.dumps({"passed": True, "fixedVectorCases": len(rows)}))
