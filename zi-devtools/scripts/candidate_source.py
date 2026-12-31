"""Record repository state for new unsigned packages, including inherited runtime inputs."""
import json
import subprocess


def source_state(root, base=None):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root).strip()

    revision = git("rev-parse", "--verify", "HEAD").decode("ascii")
    dirty = bool(git("status", "--porcelain", "--untracked-files=normal"))
    if base is not None:
        inherited = json.loads((base / "provenance.json").read_bytes())
        dirty = dirty or inherited.get("dirty") is not False or inherited.get("sourceRevision") != revision
    return {"sourceRevision": revision, "dirty": dirty}
