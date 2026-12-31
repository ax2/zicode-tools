"""Real native/Studio Worker conformance; no production CLI delegation."""

import argparse
import hashlib
import json
import struct
import subprocess
import time
import uuid
from pathlib import Path

LIMIT = 2 * 1024 * 1024
TEMPLATE = 64 * 1024
PROFILE = "resource.wasi.regex.replace.v1"


def sha(value):
    return hashlib.sha256(value).hexdigest()


def fixtures():
    rows = []

    def add(name, pattern, text, replacement, expected=None, matches=None, error=None):
        rows.append(
            dict(
                name=name,
                pattern=pattern,
                text=text.encode() if isinstance(text, str) else text,
                replacement=replacement.encode() if isinstance(replacement, str) else replacement,
                expected=expected.encode() if isinstance(expected, str) else expected,
                matches=matches,
                error=error,
            )
        )

    add(
        "numbered and named Unicode captures",
        r"(?P<name>\p{L}+)-(\d+)",
        "甲-7🙂乙-42",
        "${name}:$2",
        "甲:7🙂乙:42",
        2,
    )
    add("whole capture", r"(a)(b)", "ab ab", "$0:$2$1", "ab:ba ab:ba", 2)
    add("escaped dollar", "a", "aa", "$$$0", "$a$a", 2)
    add("unknown capture empty", "(a)", "a", "$missing:$99", ":", 1)
    add("unmatched optional capture empty", "(a)?b", "b ab", "$1!", "! a!", 2)
    add("greedy reference name", "(a)", "a", "$1x", "", 1)
    add("braced reference suffix", "(a)", "a", "${1}x", "ax", 1)
    add("unclosed brace literal", "a", "a", "${1", "${1", 1)
    add("bare dollar literal", "a", "a", "$!", "$!", 1)
    add("empty template", "a", "aa", "", "", 2)
    add("empty source and template", "x", "", "", "", 0)
    add("empty pattern Unicode boundaries", "", "中🙂", "-", "-中-🙂-", 3)
    add("empty everything", "", "", "", "", 1)
    add("case insensitive", "(?i)abc", "AbC abc", "x", "x x", 2)
    add("multiline anchors", "(?m)^x$", "x\ny\nx", "z", "z\ny\nz", 2)
    add("dotall", "(?s)a.*b", "a\n\tb", "z", "z", 1)
    add("NUL source and replacement", "\x00", "a\x00b", "\x00\x00", "a\x00\x00b", 1)
    add("CRLF preserved", "a", "a\r\nb", "c", "c\r\nb", 1)
    add("no match unchanged", "never", "中🙂\n", "$0", "中🙂\n", 0)
    add("1000 matches", "a", "a" * 1000, "b", "b" * 1000, 1000)
    add("1001 matches refused", "a", "a" * 1001, "b", error="INVALID_INPUT")
    add("1000 empty matches", "", "a" * 999, "", "a" * 999, 1000)
    add("1001 empty matches refused", "", "a" * 1000, "", error="INVALID_INPUT")
    add("pattern at 4096 bytes", "a" * 4096, "a" * 4096, "x", "x", 1)
    add("pattern over 4096 bytes", "a" * 4097, "", "", error="INPUT_TOO_LARGE")
    add("Unicode pattern byte boundary", "中" * 1365 + "a", "", "", "", 0)
    add("Unicode pattern over byte boundary", "中" * 1366, "", "", error="INPUT_TOO_LARGE")
    add("template at 64KiB", "a", "a", "x" * TEMPLATE, "x" * TEMPLATE, 1)
    add("template over 64KiB", "a", "a", "x" * (TEMPLATE + 1), error="INPUT_TOO_LARGE")
    add("Unicode template at byte boundary", "a", "a", "🙂" * (TEMPLATE // 4), "🙂" * (TEMPLATE // 4), 1)
    add("maximum unchanged source", "never", b"x" * LIMIT, "", b"x" * LIMIT, 0)
    add("maximum Unicode source", "never", "🙂" * (LIMIT // 4), "", "🙂" * (LIMIT // 4), 0)
    add("maximum escaped source raw output", "never", b"\x00" * LIMIT, "", b"\x00" * LIMIT, 0)
    add("source over 2MiB", "never", b"x" * (LIMIT + 1), "", error="INPUT_TOO_LARGE")
    add("result at 2MiB", "a", "a" * 32, "x" * TEMPLATE, b"x" * LIMIT, 32)
    add("result over 2MiB refused", "a", "a" * 33, "x" * TEMPLATE, error="INVALID_INPUT")
    add("result Unicode at 2MiB", "a", "a" * 32, "🙂" * (TEMPLATE // 4), "🙂" * (LIMIT // 4), 32)
    for name, pattern in [
        ("invalid bracket", "["),
        ("unsupported lookahead", "(?=a)"),
        ("unsupported backreference", r"(a)\1"),
    ]:
        add(name, pattern, "a", "x", error="INVALID_INPUT")
    add("invalid source UTF8", "x", b"\xff", "x", error="INVALID_INPUT")
    add("invalid template UTF8", "x", "x", b"\xff", error="INVALID_INPUT")
    return rows


def frame(module, item, profile=PROFILE):
    materials = [item["text"], item["replacement"]]
    request = dict(
        workerPath="unused-snapshot-path",
        workerKind="wasi",
        pluginId="com.zicode.devtools.regex-replace",
        capabilityId="devtools.regex.replace.resources",
        commandId=None,
        sceneId="programming",
        input=dict(pattern=item["pattern"]),
        resourceOutputProfile="resource.wasi.output.draft1",
    )
    if profile:
        request["executionProfile"] = profile
    header = dict(
        profile="resource.wasi.input.draft2",
        request=request,
        module=dict(byteLength=len(module), sha256=sha(module)),
        resources=[
            dict(
                resourceId=str(uuid.uuid4()), contentVersion=sha(b), mimeType="text/plain", byteLength=len(b)
            )
            for b in materials
        ],
    )
    encoded = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode()
    return b"ZIRW\0\0\0\2" + struct.pack("<I", len(encoded)) + encoded + module + b"".join(materials)


def worker(exe, module, item, profile=PROFILE):
    started = time.monotonic()
    result = subprocess.run(
        [str(exe), "--zicode-plugin-worker"],
        input=frame(module, item, profile),
        capture_output=True,
        timeout=15,
    )
    elapsed = round((time.monotonic() - started) * 1000, 2)
    raw = result.stdout
    if raw.startswith(b"ZIWO\0\0\0\1"):
        length = struct.unpack("<I", raw[8:12])[0]
        h = json.loads(raw[12 : 12 + length])
        assert h["schemaVersion"] == 1 and h["profile"] == "resource.wasi.output.draft1"
        at = 12 + length
        blobs = []
        for i, d in enumerate(h["resources"]):
            value = raw[at : at + d["byteLength"]]
            assert d["index"] == i and d["mimeType"] == "text/plain"
            assert len(value) == d["byteLength"] and sha(value) == d["contentVersion"]
            blobs.append(value)
            at += len(value)
        assert at == len(raw) and result.returncode == 0
        return h["result"], blobs, elapsed
    return json.loads(raw), [], elapsed


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--worker", type=Path, required=True)
    p.add_argument("--module", type=Path, required=True)
    p.add_argument("--native", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--execution-profile", choices=(PROFILE, "resource.wasi.regex.review.v1"), default=PROFILE)
    args = p.parse_args()
    module = args.module.read_bytes()
    report = dict(
        executionProfile=args.execution_profile,
        workerSha256=sha(args.worker.read_bytes()),
        moduleSha256=sha(module),
        nativeSha256=sha(args.native.read_bytes()),
        cases=[],
        passed=False,
    )
    try:
        for item in fixtures():
            row = dict(
                name=item["name"],
                patternBytes=len(item["pattern"].encode()),
                sourceBytes=len(item["text"]),
                templateBytes=len(item["replacement"]),
            )
            report["cases"].append(row)
            result, blobs, elapsed = worker(args.worker, module, item, profile=args.execution_profile)
            row["workerMs"] = elapsed
            assert elapsed < 10000, ("production deadline exceeded", row)
            if item["error"]:
                assert result.get("ok") is False and result.get("error", {}).get("code") == item["error"], (
                    result
                )
                assert not blobs, "Failure published partial result"
            else:
                assert result["ok"] and result["matches"] == item["matches"], result
                assert result["inputUnchanged"] is True
                assert result["inputByteLength"] == len(item["text"])
                assert blobs == [item["expected"]]
                assert result["outputByteLength"] == len(item["expected"])
                row["outputSha256"] = sha(blobs[0])
            try:
                native_request = json.dumps(
                    dict(
                        pattern=item["pattern"],
                        text=item["text"].decode(),
                        replacement=item["replacement"].decode(),
                    ),
                    ensure_ascii=False,
                ).encode()
            except UnicodeDecodeError:
                row["native"] = "invalid UTF8 byte input covered by crate unit tests"
            else:
                n = subprocess.run([str(args.native)], input=native_request, capture_output=True, timeout=10)
                assert n.returncode == 0, n.stderr[:200]
                native = json.loads(n.stdout)
                if item["error"]:
                    assert (
                        native.get("ok") is False and native.get("error", {}).get("code") == item["error"]
                    ), native
                else:
                    assert native["ok"] and native["matches"] == item["matches"]
                    assert native["output"].encode() == blobs[0]
                row["native"] = "full-byte parity"
            row["passed"] = True
            print(json.dumps(row), flush=True)
        # Measure the unchanged default 10M fuel against the identical production module/input.
        fixture = next(c for c in fixtures() if c["name"] == "maximum unchanged source")
        old, blobs, elapsed = worker(args.worker, module, fixture, profile=None)
        report["defaultBudgetEvidence"] = dict(result=old, blobs=len(blobs), durationMs=elapsed)
        assert old.get("ok") is False and "fuel" in old.get("error", "").lower(), old
        report["passed"] = True
    finally:
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(dict(passed=report["passed"], count=len(report["cases"]))))


if __name__ == "__main__":
    main()
