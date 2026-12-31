"""Read-only checks of public package manifests, isolated registry states and desktop logs."""

import base64
import hashlib
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import history  # noqa: E402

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


def verify_files(pl, folder, entries, archived=False):
    count = 0
    for d in entries:
        pid = "com.zicode.devtools." + d["n"]
        loc = (
            pl / "signed-versions" / pid / d["version"]
            if archived
            else pl / "signed" / pid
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
        assert len(expected) == len(json.loads(manifest)["files"])
        assert expected == actual, (pid, len(expected), len(actual))
        count += len(actual)
    return count


def package_set(folder, index):
    items = [x for x in get(folder / "packages.json") if x["i"] == index]
    assert len(items) == 4 and {x["n"] for x in items} == set(history.PERMISSIONS)
    assert len({x["signer"] for x in items}) == 1
    return items


prior = workspace / "prior"
for folder in (p, prior):
    service = get(folder / "service.json")
    assert service["testOnly"] and service["vaultStopped"] and not service["production"]
    assert len(service["signatures"]) == 8 and len(service["denied"]) == 18
    assert all(
        x["signer"] == service["testFingerprint"] for x in get(folder / "packages.json")
    )
assert (
    get(p / "service.json")["testFingerprint"]
    != get(prior / "service.json")["testFingerprint"]
)
result = {}
historical = (p / "old").exists() or (workspace / "profile-old").exists()
modes = ["same", "changed"]
if historical:
    original = workspace / "profile-old/data/plugins"
    inventory = history.inventory(original)
    assert len(inventory) == 108 and inventory == get(p / "original.json")
    events = [
        json.loads(s)
        for s in (p / "old/events.jsonl").read_text(encoding="utf8").splitlines()
    ]
    assert [x["phase"] for x in events if x["stage"] == "passed"] == ["issue", "reopen"]
    assert sum(x["stage"] == "untrusted" for x in events) == 1
    assert sum(x["stage"] == "install" for x in events) == 4
    for phase in ("issue", "reopen"):
        path = p / "old" / (phase + "-registry.json")
        assert sha(path.read_bytes()) == inventory["registry.json"]
        history.check_registry(get(path), phase)
    assert verify_files(original, p, package_set(p, 0)) == 102
    result["old"] = dict(
        registry=inventory["registry.json"], files=len(inventory), content=102
    )
    if (workspace / "legacy").exists() or (p / "legacy").exists():
        history.check_legacy(workspace / "legacy/plugins")
        modes.append("legacy")
for mode in modes:
    before_dir = prior if not historical and mode == "changed" else p
    after_dir = prior if historical and mode == "changed" else p
    if mode == "legacy":
        before_dir = workspace / "legacy"
    before = package_set(before_dir, 0)
    after = package_set(after_dir, 1)
    oldsigner = before[0]["signer"]
    signer = after[0]["signer"]
    assert (oldsigner == signer) == (mode == "same")
    q = p / mode
    pl = workspace / ("profile-" + mode) / "data/plugins"
    states = get(pl / "trust/publishers.json")["publishers"]
    assert states[signer]["revoked"]
    if mode != "same":
        assert states[oldsigner]["revoked"]
    events = [
        json.loads(s)
        for s in (q / "events.jsonl").read_text(encoding="utf8").splitlines()
    ]

    def of(stage):
        return [x for x in events if x["stage"] == stage]

    assert not of("error")
    if historical:
        expected = (
            "migrate persist upgrade restart rollback forward revoke retired"
            if mode == "same"
            else "migrate persist switch review restart revoke retired"
        )
    else:
        expected = (
            "control base upgrade restart rollback forward revoke retired"
            if mode == "same"
            else "base switch review restart revoke retired"
        )
    phases = [x["phase"] for x in of("passed")]
    assert phases == expected.split(), phases
    if mode == "same":
        assert len(of("preflight")) == (0 if historical else 8)
    else:
        assert len(of("same-version-denied")) == (0 if mode == "legacy" else 1)
        assert len([x for x in of("untrusted") if x["phase"] == "switch"]) == (
            1 if mode == "legacy" else 2
        )
        for s in ["switched", "restart-unapproved"]:
            row = of(s)[0]
            assert len(row["plugins"]) == 4 and all(
                not a["enabled"] and not any(a["grants"].values())
                for a in row["plugins"]
            )
    assert len(of("blocked")) == 2
    for stage in phases if historical else phases[1:]:
        document = get(q / (stage + "-registry.json"))
        if historical:
            history.check_registry(document, stage, oldsigner, signer)
            continue
        reg = document["scenes"]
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
    count = verify_files(pl, before_dir, before, True) + verify_files(
        pl, after_dir, after
    )
    assert count == (200 if mode == "legacy" else 204)
    result[mode] = dict(phases=phases, files=count, workerRounds=rounds, revoked=True)
print(json.dumps(result))
(p / "desktop-report.json").write_text(json.dumps(result, indent=2))
