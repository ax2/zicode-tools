"""Build a clean unsigned Windows JSON candidate. Keep raw measurements outside it."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from provider_provenance import inspect

ROOT = Path(__file__).resolve().parents[1]


def stable_reports(proof, fuel, cold, engine):
    # Only remove per-run diagnostics after checking every validation outcome.
    if not proof.get("nativeCompared") or cold["diagnosticOnly"] or cold["remaining"]:
        raise ValueError("Native comparison and completed non-diagnostic cold run required")
    if cold["engine"] != engine or fuel["engineProvenance"] != engine:
        raise ValueError("Engine identity mismatch")
    rows = proof["cases"]
    ids = [case["id"] for case in rows]
    if len(ids) != len(set(ids)) or len(ids) < 10 or fuel["failures"] or cold["failures"]:
        raise ValueError("Duplicate, failed or incomplete cases")
    for case, budget, launch in zip(rows, fuel["cases"], cold["rows"], strict=True):
        if not (case["id"] == budget["id"] == launch["id"]
                and case["expectedSha256"] == budget["expectedSha256"] == launch["resultSha256"]
                and case["requestSha256"] == budget["requestSha256"]
                and budget["passBudget"] and launch["passed"] and launch["closed"]
                and launch["exitCode"] == 0 and budget["elapsedMs"] < 5000
                and launch["elapsedMs"] < 5000):
            raise ValueError("Failed or mismatched proof for " + case["id"])
    portable_engine = {k: v for k, v in engine.items() if k != "dllPath"}

    def stable(row):
        return {k: v for k, v in row.items() if k != "pid" and not k.endswith("Ms")}

    return (dict(proof, cases=list(map(stable, rows))),
            dict(fuel, cases=list(map(stable, fuel["cases"])), engineProvenance=portable_engine),
            dict(cold, rows=list(map(stable, cold["rows"])), engine=portable_engine),
            portable_engine)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine-provenance", type=Path, required=True)
    parser.add_argument("--candidate", required=True, help="New two-digit candidate suffix")
    args = parser.parse_args()
    if sys.platform != "win32" or not __debug__:
        parser.error("Use Windows Python with assertions enabled")
    if not re.fullmatch(r"[0-9]{2}", args.candidate):
        parser.error("Use a two-digit candidate suffix")
    version = json.loads((ROOT / "plugins/json-object/plugin.json").read_bytes())["version"]
    name = f"json-object-{version}-candidate-{args.candidate}"
    target = ROOT / "target" / name
    dest = ROOT / "release/plugin-candidates" / name
    receipt = dest.with_name(name + "-verification.json")
    if target.exists() or dest.exists() or receipt.exists():
        parser.error("Use a fresh checkout with no prior output")
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT):
        parser.error("Commit the inputs before building")
    target.mkdir(parents=True)
    engine_file = target / "engine.json"
    engine_file.write_bytes(args.engine_provenance.read_bytes())
    env = dict(os.environ, CARGO_TARGET_DIR=str(target), PYTHONDONTWRITEBYTECODE="1")
    env.pop("CARGO_ENCODED_RUSTFLAGS", None)
    env.pop("PYTHONOPTIMIZE", None)
    flags = [f"--remap-path-prefix={ROOT.parent}=workspace",
             f"--remap-path-prefix={ROOT}=zi-devtools"]
    if env.get("CARGO_HOME"):
        flags.append("--remap-path-prefix=" + env["CARGO_HOME"] + "=cargo")

    def run(*cmd):
        subprocess.run(cmd, check=True, cwd=ROOT, env=env)

    def script(name, *params):
        run(sys.executable, "-B", ROOT / "scripts" / name, *params)

    script("sync_json_object_plugin.py", "--check")
    build = ["cargo", "build", "--locked", "--offline", "--profile", "plugin", "-p", "zi-json-object-wasi"]
    env["CARGO_ENCODED_RUSTFLAGS"] = "\x1f".join(flags + ["-Clink-arg=/Brepro"])
    run(*build, "--target", "x86_64-pc-windows-msvc")
    env["CARGO_ENCODED_RUSTFLAGS"] = "\x1f".join(flags)
    run(*build, "--target", "wasm32-wasip1")
    native = target / "x86_64-pc-windows-msvc/plugin/zi-json-object-wasi.exe"
    wasm = target / "wasm32-wasip1/plugin/zi-json-object-wasi.wasm"
    cases = target / "cases"
    proof, fuel, cold = (target / f"{part}.json" for part in ("functional", "fuel", "cold"))
    script("verify_json_object_wasi.py", "--wasm", wasm, "--native", native,
           "--cases-dir", cases, "--output", proof)
    for tool, output in [("verify_json_object_fuel.py", fuel), ("verify_diagnostics_cold.py", cold)]:
        script(tool, "--wasm", wasm, "--fixtures", cases,
               "--engine-provenance", engine_file, "--output", output)
    script("package_json_object_plugin.py", "--reproducible", "--wasm", wasm, "--native", native,
           "--cases-dir", cases, "--proof", proof, "--fuel-proof", fuel, "--cold-proof", cold,
           "--engine-provenance", engine_file, "--output", dest)
    evidence = inspect(dest, receipt)
    (target / "operations.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print("Unsigned receipt SHA-256:", evidence["receiptSha256"])


if __name__ == "__main__":
    main()
