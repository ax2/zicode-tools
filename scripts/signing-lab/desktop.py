"""Optional Windows WebView integration test, always in a new runtime copy."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path as P

# The entry point runs with python -I, so import only from this script directory.
sys.path.insert(0, str(P(__file__).resolve().parent))
import history  # noqa: E402

if not __debug__ or sys.platform != "win32":
    raise RuntimeError("Use Windows Python with assertions enabled")
workspace = P(sys.argv[1]).resolve()
assert re.fullmatch(r"signing-qa-[a-f0-9]{12}", workspace.name)
base = workspace / "current"
source = P(sys.argv[2]).resolve(strict=True)
desk = workspace / "desktop"
exe = desk / "zicode-studio-desktop.exe"
pinned = "e58c800b1cecc709d64c64d11680a373ade41cb59e33fe098966d82e60ea6cf2"
assert hashlib.sha256((source / exe.name).read_bytes()).hexdigest() == pinned
assert not workspace.is_relative_to(source)
desk.mkdir()
# Never copy profiles, WebView data, caches or the parent checkout.
for name in (
    "public",
    "pi",
    "extensions",
    "extras",
    "bun",
    "shell",
    "vendor",
    "packages",
    "portable-git",
    "node_modules",
):
    folder = source / name
    if not folder.exists():
        continue
    assert folder.resolve().parent == source
    copy = subprocess.run(
        [
            str(P(os.environ["SystemRoot"]) / "System32/robocopy.exe"),
            str(folder),
            str(desk / name),
            "/E",
            "/XJ",
            "/R:1",
            "/W:1",
            "/NP",
            "/XF",
            "*.pem",
            "*.key",
            ".env*",
            "*.pfx",
            "*.p12",
        ],
        stdout=subprocess.DEVNULL,
    )
    if copy.returncode >= 8:
        raise RuntimeError("Failed to copy " + name)
shutil.copyfile(source / exe.name, exe)
shutil.copyfile(source / "package.json", desk / "package.json")
assert hashlib.sha256(exe.read_bytes()).hexdigest() == pinned
assert json.loads((base / "service.json").read_bytes())["vaultStopped"]
historical = len(sys.argv) > 3


def loadpacks(folder):
    packs = json.loads((folder / "packages.json").read_bytes())
    for d in packs:
        file = folder / "test-only" / d["file"]
        assert (
            file.parent == folder / "test-only"
            and hashlib.sha256(file.read_bytes()).hexdigest() == d["hash"]
        )
        d["path"] = str(file)
    return packs


def run(mode, phases, runtime=desk):
    exe = runtime / "zicode-studio-desktop.exe"
    page = runtime / "public/index.html"
    original_html = page.read_bytes()
    html = original_html.decode("utf-8-sig")
    assert "</body>" in html
    root = base / mode
    root.mkdir()
    profile = workspace / ("profile-" + mode)
    assert not profile.exists()
    template = (P(__file__).parent / "probe.js").read_text(encoding="utf-8-sig")
    if historical and mode != "old":
        archive = workspace / "profile-old"
        saved = archive / "data/plugins"
        if mode == "legacy":
            saved = workspace / "legacy/plugins"
        profile.mkdir()
        shutil.copyfile(archive / "profile.json", profile / "profile.json")
        shutil.copytree(saved, profile / "data/plugins")
        assert history.inventory(saved) == history.inventory(profile / "data/plugins")
    packages = loadpacks(
        workspace / "prior" if historical and mode == "changed" else base
    )
    assert len(packages) == 8 and len(set(x["signer"] for x in packages)) == 1
    if mode in ("changed", "legacy"):
        prior = loadpacks(
            (workspace / "legacy" if mode == "legacy" else base)
            if historical
            else workspace / "prior"
        )
        for x in prior:
            if x["i"] != 0:
                continue
            assert x["signer"] != packages[0]["signer"]
            x["i"] = 2
            packages.append(x)
        assert len(packages) == 12
    template = template.replace("__PACKAGES__", json.dumps(packages))
    template = template.replace("__MODE__", mode)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            n = int(self.headers.get("Content-Length", "0"))
            if (
                self.path != path
                or not 0 < n < 16000
                or not re.fullmatch(
                    "http://127[.]0[.]0[.]1:[0-9]+", self.headers.get("Origin", "")
                )
            ):
                self.send_error(403)
                return
            raw = self.rfile.read(n)
            obj = json.loads(raw)
            if obj["phase"] != phase or re.search(
                "token|cookie|bearer", str(obj), re.I
            ):
                self.send_error(400)
                return
            with (root / "events.jsonl").open("a", encoding="utf-8") as f:
                print(json.dumps(dict(time=time.time(), **obj)), file=f)
            records.append(obj)
            self.send_response(204)
            self.end_headers()
            if obj["stage"] in ["passed", "error"]:
                done.set()

    with HTTPServer(("127.0.0.1", 0), Handler) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        for phase in phases:
            records = []
            done = threading.Event()
            path = "/probe-" + uuid.uuid4().hex
            name = "qa-" + phase + "-" + uuid.uuid4().hex + ".js"
            script = runtime / "public" / name
            script.write_text(
                template.replace("__PHASE__", phase).replace(
                    "__ENDPOINT__", str(srv.server_port) + path
                ),
                encoding="utf-8",
            )
            page.write_text(
                html.replace(
                    "</body>",
                    '<script type="module" src="' + name + '"></script></body>',
                ),
                encoding="utf-8",
            )
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = subprocess.SW_HIDE
            with (
                (root / (phase + ".out")).open("ab") as out,
                (root / (phase + ".err")).open("ab") as err,
            ):
                p = subprocess.Popen(
                    [str(exe), "--isolated-profile", str(profile)],
                    cwd=runtime,
                    stdout=out,
                    stderr=err,
                    startupinfo=si,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                try:
                    print(phase, "pid", p.pid, flush=True)
                    deadline = time.time() + 100
                    while (
                        not done.wait(0.5)
                        and time.time() < deadline
                        and p.poll() is None
                    ):
                        pass
                    time.sleep(1.1)
                    print(
                        phase,
                        len(records),
                        records[-1] if records else p.poll(),
                        flush=True,
                    )
                    assert records and records[-1]["stage"] == "passed", phase
                finally:
                    if p.poll() is None:
                        p.terminate()
                        p.wait(timeout=12)
                    page.write_bytes(original_html)
                    script.unlink()
            time.sleep(1.2)
            reg = profile / "data/plugins/registry.json"
            if reg.is_file():
                shutil.copyfile(reg, root / (phase + "-registry.json"))
        srv.shutdown()


if not historical:
    run("same", "control base upgrade restart rollback forward revoke retired".split())
    run("changed", "base switch review restart revoke retired".split())
else:
    setup, tool = map(P, sys.argv[3:5])
    if len(sys.argv) == 6:
        history.stage_legacy(P(sys.argv[5]), workspace / "legacy")
    old_runtime = history.unpack(workspace, setup, tool)
    run("old", ["issue", "reopen"], old_runtime)
    archive = workspace / "profile-old/data/plugins"
    frozen = history.inventory(archive)
    (base / "original.json").write_text(
        json.dumps(frozen, sort_keys=True), encoding="utf8"
    )
    for scenario in ("same", "changed", "legacy"):
        if scenario == "legacy" and len(sys.argv) != 6:
            continue
        steps = (
            "upgrade restart rollback forward"
            if scenario == "same"
            else "switch review restart"
        )
        run(scenario, ["migrate", "persist", *steps.split(), "revoke", "retired"])
        assert history.inventory(archive) == frozen
