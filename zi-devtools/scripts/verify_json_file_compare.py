"""Exercise the JSON resource ABI through the Windows Studio Worker."""

import argparse
import base64
import hashlib
import json
import struct
import subprocess
import time
from pathlib import Path

PLUGIN = "com.zicode.devtools.compare-json-file"
PROFILE = "resource.wasi.json-file-compare.v1"
LIMIT = 1024 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def invoke_worker(executable, module, capability, params, files, **override):
    request = dict(
        workerPath="",
        workerKind="wasi",
        pluginId=PLUGIN,
        capabilityId=capability,
        sceneId="programming",
        executionProfile=PROFILE,
        input=params,
        resourceOutputProfile="resource.wasi.output.draft1",
    )
    request.update(override)
    frame = compact(
        dict(
            profile="resource.wasi.input.draft2",
            request=request,
            module=dict(byteLength=len(module), sha256=digest(module)),
            resources=[
                dict(
                    resourceId=f"aaaaaaaa-aaaa-4aaa-8aaa-{index:012d}",
                    contentVersion=digest(data),
                    mimeType="application/octet-stream",
                    byteLength=len(data),
                )
                for index, data in enumerate(files)
            ],
        )
    )
    result = subprocess.run(
        [str(executable), "--zicode-plugin-worker"],
        input=b"ZIRW\0\0\0\x02" + struct.pack("<I", len(frame)) + frame + module + b"".join(files),
        capture_output=True,
        timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    data = result.stdout
    if data[:8] != b"ZIWO\0\0\0\x01":
        assert result.returncode != 0, (result.returncode, data[:512])
        return json.loads(data), None, False
    assert result.returncode == 0
    end = 12 + struct.unpack_from("<I", data, 8)[0]
    header, body = json.loads(data[12:end]), data[end:]
    assert header["schemaVersion"] == 1 and header["profile"] == "resource.wasi.output.draft1"
    if header["resources"]:
        assert header["resources"] == [
            dict(index=0, mimeType="application/json", byteLength=len(body), contentVersion=digest(body))
        ]
        return header["result"], body, True
    assert not body
    return header["result"], None, True


def fixtures():
    def case(name, suffix, files, expected=None, query=None, error=None):
        return (
            name,
            "devtools.compare.json-file." + suffix,
            {} if query is None else {"query": query},
            files,
            expected,
            error,
        )

    left = compact({"a/b~": [3, 2, 2]})
    right = compact({"a/b~": [2, 3, 2]})
    yield case(
        "path-wildcard",
        "path",
        [compact({"rows": [{"val": 1}, {"val": "字"}, {}]})],
        [1, "字"],
        "$.rows[*].val",
    )
    yield case("path-quoted-key-and-index", "path", [left], [2], '$["a/b~"][1]')
    yield case("path-empty-match", "path", [b"{}"], [], "$.missing")
    yield case(
        "ordered-pointer",
        "diff.ordered",
        [left, right],
        {
            "equal": False,
            "arrayOrder": "by index",
            "changes": [
                {"path": "/a~1b~0/0", "kind": "changed", "before": 3, "after": 2},
                {"path": "/a~1b~0/1", "kind": "changed", "before": 2, "after": 3},
            ],
        },
    )
    yield case(
        "unordered-equivalent",
        "diff.unordered",
        [left, right],
        {"equal": True, "arrayOrder": "ignored (duplicates retained)", "changes": []},
    )
    yield case(
        "unordered-duplicate-multiplicity",
        "diff.unordered",
        [left, b'{"a/b~":[3,2]}'],
        {
            "equal": False,
            "arrayOrder": "ignored (duplicates retained)",
            "changes": [
                {"path": "/a~1b~0", "kind": "changed", "before": [3, 2, 2], "after": [3, 2]},
            ],
        },
    )
    yield case("exact-1mib", "path", [b'"' + b"a" * (LIMIT - 2) + b'"'], ["a" * (LIMIT - 2)], "$")
    yield case(
        "two-exact-1mib",
        "diff.ordered",
        [b'"' + marker * (LIMIT - 2) + b'"' for marker in [b"x", b"y"]],
        {
            "equal": False,
            "arrayOrder": "by index",
            "changes": [
                {"path": "", "kind": "changed", "before": "x" * (LIMIT - 2), "after": "y" * (LIMIT - 2)},
            ],
        },
    )
    pairs = 262142
    dense_left = b"[" + b"1,0," * pairs + b"1,0]   "
    dense_right = b"[" + b"0,1," * pairs + b"0,1]   "
    assert len(dense_left) == len(dense_right) == LIMIT
    yield case(
        "two-exact-1mib-dense-unordered",
        "diff.unordered",
        [dense_left, dense_right],
        {"equal": True, "arrayOrder": "ignored (duplicates retained)", "changes": []},
    )
    yield case("over-1mib", "path", [b"0" + b" " * LIMIT], query="$", error="INPUT_TOO_LARGE")
    yield case("invalid-utf8", "path", [b'{"x":"\xff"}'], query="$", error="INVALID_UTF8")
    yield case("invalid-json", "diff.ordered", [b"[]", b"{"], error="INVALID_JSON_OR_QUERY")
    yield case("unsupported-filter", "path", [left], query="$[?(@.x)]", error="INVALID_JSON_OR_QUERY")
    yield case("invalid-file-count", "diff.ordered", [b"{}"], error="INVALID_REQUEST")
    yield case(
        "over-match-limit", "path", [compact([0] * 10001)], query="$[*]", error="INVALID_JSON_OR_QUERY"
    )
    nested = [0] * 40_000
    for _ in range(100):
        nested = [nested]
    yield case("near-8mib-result", "path", [compact(nested)], [nested], "$")
    exact = ["x" * 87597] + [0] * 39999
    for _ in range(100):
        exact = [exact]
    yield case("exact-8mib-result", "path", [compact(exact)], [exact], "$")
    just_over = ["x" * 87598] + [0] * 39999
    for _ in range(100):
        just_over = [just_over]
    yield case(
        "one-byte-over-result-limit", "path", [compact(just_over)], query="$", error="RESULT_TOO_LARGE"
    )
    nested = [0] * 50_000
    for _ in range(100):
        nested = [nested]
    yield case("over-8mib-result", "path", [compact(nested)], query="$", error="RESULT_TOO_LARGE")


def main():
    parser = argparse.ArgumentParser()
    for field in ["worker", "native", "module", "output"]:
        parser.add_argument("--" + field, type=Path, required=True)
    args = parser.parse_args()
    module = args.module.read_bytes()
    receipt = dict(workerSha256=digest(args.worker.read_bytes()), moduleSha256=digest(module), cases=[])
    for name, capability, params, files, expected, error in fixtures():
        started = time.monotonic()
        native = subprocess.run(
            [str(args.native)],
            input=compact(
                dict(
                    capabilityId=capability,
                    input=params,
                    filesBase64=[base64.b64encode(data).decode() for data in files],
                )
            ),
            capture_output=True,
            timeout=15,
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        native_result = json.loads(native.stdout)
        actual, body, binary = invoke_worker(args.worker, module, capability, params, files)
        if error:
            assert native_result == {"ok": False, "error": {"code": error}}, name
            assert body is None and actual["ok"] is False, (name, actual)
            if binary:
                assert native_result == actual, (name, actual)
            else:
                assert (name, actual["error"]) in [
                    ("over-1mib", "resource_input_too_large"),
                    (
                        "invalid-file-count",
                        "JSON comparison requires the matching capability and resource count",
                    ),
                ], (name, actual)
        else:
            assert binary and body is not None and actual["ok"], (name, actual)
            assert json.loads(body) == expected, name
            assert body == base64.b64decode(native_result["outputBase64"]), name
            if name == "exact-8mib-result":
                assert len(body) == 8 * LIMIT
            assert actual == native_result["report"], (name, actual)
            assert actual["sourceByteCounts"] == list(map(len, files)) and actual["outputByteCount"] == len(
                body
            ), name
        row = dict(
            name=name,
            inputBytes=list(map(len, files)),
            outputBytes=len(body or b""),
            milliseconds=round((time.monotonic() - started) * 1000, 1),
            passed=True,
        )
        receipt["cases"].append(row)
        print(json.dumps(row), flush=True)
    wrong, body, binary = invoke_worker(
        args.worker,
        module,
        "devtools.compare.json-file.path",
        {"query": "$"},
        [b"{}"],
        pluginId="com.zicode.other",
    )
    assert not binary and not body and not wrong["ok"], wrong
    old, body, binary = invoke_worker(
        args.worker, module, "devtools.compare.json-file.path", {"query": "$"}, [b"{}"], executionProfile=None
    )
    assert binary and not body and old == {"ok": False, "error": {"code": "OUTPUT_FAILED"}}, old
    receipt["policyChecks"] = ["wrong-plugin-denied", "legacy-json-output-denied"]
    args.output.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
