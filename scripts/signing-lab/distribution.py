"""Read-only GitHub distribution inventory. A hit is a lead, not proof of signing."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from history import PERMISSIONS, SETUP, pinned, require, TOOLS  # noqa: E402

PREFIX = "com.zicode.devtools."
IDS = {PREFIX + n for n in PERMISSIONS}
LEAD = re.compile(
    r"json[-_. ]?object|time[-_. ]?zone|regex[-_. ]?replace|\.zicode-plugin|plugin[-_. ]?(?:package|candidate|signed)|com\.zicode\.devtools\.",
    re.I,
)
CONFIG = re.compile(
    r"^(\.github/workflows/release\.yml|src-tauri/tauri\.conf\.json|scripts/(?:package[-_]windows.*|build.*(?:msi|installer).*|publish-release.*|build-release.*)\.(?:ps1|mjs|js|py))$"
)
BUNDLE = re.compile(
    r"\.zicode-plugin|plugin-candidates|com\.zicode\.devtools\.(?:json-object|time-zone|timezone|regex-replace)\b",
    re.I,
)
ASSETS = {
    "v0.1.0/studio-tools.json": "fbefd369a59f9ed6d8b9e489716daf678ccef7ba3fb13e0536010f1ec0148298",
    "v0.1.1/studio-tools.json": "d9dfc590a10b215d34d1d5887e0e1f8bc6ae3040974b60b79b87453767708873",
    "zicode-studio-v0.6.5-file-tools.zip": "a06c5e9759bf028eb1b95da8a29ac5cfbeae68487b10f068c0253661e4f87163",
    "ZiCode.Studio.Desktop_0.7.2_x64-setup.exe": SETUP,
}


def output(*args):
    return subprocess.check_output(args).decode("utf-8")


def pages(name, endpoint, query):
    data = output(
        "gh",
        "api",
        "--hostname",
        "github.com",
        "--paginate",
        f"repos/ax2/{name}/{endpoint}?per_page=100",
        "--jq",
        query,
    )
    return [json.loads(s) for s in data.splitlines() if s]


def references(lines):
    # A peeled tag wins even if ls-remote order changes.
    refs = dict(line.split("\t")[::-1] for line in lines.splitlines())
    tags = {}
    for ref, oid in refs.items():
        if ref.endswith("^{}"):
            continue
        value = refs.get(ref + "^{}", oid)
        require(re.fullmatch("[a-f0-9]{40}", value), "Unexpected tag object")
        tags[ref.removeprefix("refs/tags/")] = value
    return tags


def manifest_id(data):
    try:
        obj = json.loads(data.lstrip("\ufeff"))
    except ValueError:
        return None
    return (
        obj.get("id")
        if isinstance(obj, dict) and isinstance(obj.get("id"), str)
        else None
    )


def source(repo, oid, cache):
    def git(*args):
        return output(
            "git", "--no-replace-objects", "--no-lazy-fetch", "-C", repo, *args
        )

    # Inspect by remote commit ID only. Do not checkout, update refs or execute release code.
    tree = git("ls-tree", "-r", "-z", oid)
    hits = {}
    invalid = []
    containers = []
    config = []
    for row in tree.split("\0"):
        if not row:
            continue
        meta, path = row.split("\t", 1)
        if path.lower().endswith(".zicode-plugin"):
            containers.append(path)
        manifest = path.split("/")[-1] == "plugin.json"
        if not manifest and not CONFIG.fullmatch(path):
            continue
        blob = meta.split()[-1]
        if blob not in cache:
            cache[blob] = git("cat-file", "blob", blob)
        data = cache[blob]
        if manifest:
            id_ = manifest_id(data)
            if id_ is None:
                invalid.append(path)
            if id_ in IDS:
                hits[path] = id_
        elif BUNDLE.search(data):
            config.append(path)
    return dict(
        commit=oid,
        manifests=hits,
        containers=containers,
        reviewConfig=config,
        unparsed=invalid,
    )


def audit(name, repo):
    releases = pages(
        name,
        "releases",
        ".[] | {tag:.tag_name, draft, prerelease, body, assets:[.assets[]|{name,digest,size}]}",
    )
    artifacts = pages(name, "actions/artifacts", ".artifacts[] | {id,name,expired}")
    refs = references(
        output("git", "ls-remote", "--tags", f"https://github.com/ax2/{name}.git")
    )
    require(releases, "No release metadata for " + name)
    trees = {}
    cache = {}
    rows = []
    gaps = []
    for r in releases:
        tag = r["tag"]
        text = r.pop("body", None) or ""
        r["noteLead"] = bool(LEAD.search(text))
        r["assetLeads"] = [a["name"] for a in r["assets"] if LEAD.search(a["name"])]
        oid = refs.get(tag)
        if oid is None:
            gaps.append(tag)
        else:
            if oid not in trees:
                try:
                    trees[oid] = source(repo, oid, cache)
                except (subprocess.CalledProcessError, UnicodeError):
                    trees[oid] = None
            r["source"] = trees[oid]
            if r["source"] is None:
                gaps.append(tag)
        rows.append(r)
    summary = dict(
        releases=len(rows),
        assets=sum(len(r["assets"]) for r in rows),
        artifacts=len(artifacts),
        checked=len(rows) - len(gaps),
        missing=gaps,
    )
    report = dict(
        summary=summary,
        releases=rows,
        artifacts=artifacts,
        artifactLeads=[x["name"] for x in artifacts if LEAD.search(x["name"])],
    )
    print(name, summary, flush=True)
    return report


def file_leads(names):
    return [
        x
        for x in names
        if x.lower().endswith((".zicode-plugin", "/plugin.json", ".wasm"))
        or x == "plugin.json"
    ]


def inspect_assets(folder, tool):
    for path, value in ASSETS.items():
        pinned(folder / path, value)
    report = {}
    for path in ASSETS:
        file = folder / path
        if path.endswith(".json"):
            files = json.loads(file.read_bytes())["files"]
            report[path] = dict(
                files=len(files),
                leads=file_leads(files),
                mentions=[k for k, v in files.items() if ".zicode-plugin" in str(v)],
            )
        elif path.endswith(".zip"):
            with zipfile.ZipFile(file) as z:
                ids = [
                    json.loads(z.read(n))["id"]
                    for n in z.namelist()
                    if n.endswith("/plugin.json")
                ]
                report[path] = dict(
                    ids=ids,
                    targets=sorted(IDS.intersection(ids)),
                    leads=file_leads(z.namelist()),
                )
        else:
            require(tool.name.lower() == "7z.exe", "7z.exe required")
            for name, value in TOOLS.items():
                pinned(tool.parent / name, value)
            entries = output(tool, "l", "-sccUTF-8", "-slt", file).splitlines()
            names = [
                s[7:].replace("\\", "/") for s in entries if s.startswith("Path = ")
            ][1:]
            require("zicode-studio-desktop.exe" in names, "Cannot read NSIS directory")
            report[path] = dict(entries=len(names), leads=file_leads(names))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("provider", "studio", "out"):
        parser.add_argument("--" + flag, required=True, type=Path)
    parser.add_argument(
        "--tools", type=Path, default=Path(__file__).resolve().parents[2]
    )
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--seven-zip", type=Path)
    args = parser.parse_args()
    require(not args.out.exists(), "Use a new output file")
    require(
        bool(args.assets) == bool(args.seven_zip),
        "Provide both --assets and --seven-zip",
    )
    result = {
        "scope": "Release metadata, selected source paths and visible artifact names only. No inference about private or deleted deliveries.",
        "repositories": {},
    }
    if args.assets:
        result["verifiedSamples"] = inspect_assets(
            args.assets, args.seven_zip.resolve()
        )
    repos = result["repositories"]
    for name, repo in [
        ("zi-devtools", args.provider),
        ("zicode-tools", args.tools),
        ("zicode-studio-desktop", args.studio),
    ]:
        repos[name] = audit(name, repo)
    incomplete = any(r["summary"]["missing"] for r in repos.values())
    with args.out.open("x", encoding="utf8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    if incomplete:
        sys.exit(
            "Incomplete tag coverage. See missing tags and supply full repositories."
        )


if __name__ == "__main__":
    main()
