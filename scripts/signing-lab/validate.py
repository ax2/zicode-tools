"""Read-only checks of public package manifests, isolated registry states and desktop logs."""

import base64
import hashlib
import json
import sys
import zipfile
from pathlib import Path

if not __debug__:
    raise RuntimeError("Assertions required")
workspace = Path(sys.argv[1])
p = workspace / "current"


def get(path):
    return json.loads(path.read_bytes())


def sha(b):
    return hashlib.sha256(b).hexdigest()


def check_key(identity):
    k, pub = identity
    assert sha(base64.b64decode(pub, validate=True)) == k
    return k


service = get(p / "service.json")
signer = service["testFingerprint"]
assert service["vaultStopped"] and not service["production"]
assert len(service["signatures"]) == 8 and len(service["denied"]) == 18
packs = get(p / "packages.json")
assert len(packs) == 8 and all(a["signer"] == signer for a in packs)
old = [x for x in get(workspace / "prior/packages.json") if x["i"] == 0]
oldsigner = old[0]["signer"]
assert signer != oldsigner and len(old) == 4
result = {}
for mode in ("same", "changed"):
    q = p / mode
    pl = workspace / ("profile-" + mode) / "data/plugins"
    states = get(pl / "trust/publishers.json")["publishers"]
    assert states[signer]["revoked"]
    if mode == "changed":
        assert states[oldsigner]["revoked"]
    events = [
        json.loads(s)
        for s in (q / "events.jsonl").read_text(encoding="utf8").splitlines()
    ]

    def of(stage):
        return [x for x in events if x["stage"] == stage]

    assert not of("error")
    expected = (
        "control base upgrade restart rollback forward revoke retired"
        if mode == "same"
        else "base switch review restart revoke retired"
    )
    phases = [x["phase"] for x in of("passed")]
    assert phases == expected.split(), phases
    if mode == "same":
        assert len(of("preflight")) == 8
    else:
        assert len(of("same-version-denied")) == 1
        assert len([x for x in of("untrusted") if x["phase"] == "switch"]) == 2
        for s in ["switched", "restart-unapproved"]:
            row = of(s)[0]
            assert len(row["plugins"]) == 4 and all(
                not a["enabled"] and not any(a["grants"].values())
                for a in row["plugins"]
            )
    assert len(of("blocked")) == 2
    for stage in phases[1:]:
        reg = get(q / (stage + "-registry.json"))["scenes"]
        assert set(reg) == {"programming"} and len(reg["programming"]) == 4
        for plugin, d in reg["programming"].items():
            if stage in ("revoke", "retired"):
                assert not d["enabled"] and not d["permissions"]
            elif stage != "switch":
                target = oldsigner if mode == "changed" and stage == "base" else signer
                assert (
                    d["authorizationSource"]["kind"] == "signed"
                    and check_key(d["authorizationSource"]["identity"]) == target
                )
                assert d["enabled"]
                assert bool(
                    d["permissions"].get("pi.tools.register")
                ) == plugin.endswith("json-object")
                assert bool(d["permissions"].get("resource.read")) == plugin.endswith(
                    "regex-replace"
                )
    rounds = 3 if mode == "same" else 2
    assert (
        len(of("object")) == len(of("control")) == rounds
        and len(of("utc")) == rounds * 4
    )
    assert all(e["bytes"] == [19] and e["ok"] for e in of("control"))
    assert all(e["type"] == "application/json" for e in of("object"))
    assert {e["utc"] for e in of("utc")} == {"05:30", "06:30"}
    count = 0
    for d in packs:
        folder = p
        if mode == "changed" and d["i"] == 0:
            d = next(x for x in old if x["n"] == d["n"])
            folder = workspace / "prior"
        current = d["version"] in ("0.1.2", "0.2.1")
        pid = "com.zicode.devtools." + d["n"]
        loc = (
            pl / "signed" / pid
            if current
            else pl / "signed-versions" / pid / d["version"]
        )
        z = folder / "test-only" / d["file"]
        assert sha(z.read_bytes()) == d["hash"]
        with zipfile.ZipFile(z) as ar:
            manifest = ar.read("package.json")
            assert sha(manifest) == d["manifestSha256"]
            expected = {x["path"]: x["sha256"] for x in json.loads(manifest)["files"]}
        actual = {
            f.relative_to(loc).as_posix(): sha(f.read_bytes())
            for f in loc.rglob("*")
            if f.is_file()
        }
        assert expected == actual, (pid, len(expected), len(actual))
        count += len(actual)
    assert count == 204
    result[mode] = dict(phases=phases, files=count, workerRounds=rounds, revoked=True)
print(json.dumps(result))
(p / "desktop-report.json").write_text(json.dumps(result, indent=2))
