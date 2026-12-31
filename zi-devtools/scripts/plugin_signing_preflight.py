"""Check an unsigned candidate against the Studio publisher scope. No signing backend."""
import argparse
import json
from pathlib import Path

from provider_provenance import inspect, reject_links

POLICY = Path(__file__).resolve().parents[1] / "plugins/publisher-policy.json"


def unique_fields(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate JSON field")
        obj[key] = value
    return obj


def read_json(path):
    reject_links(path)
    return json.loads(path.read_bytes(), object_pairs_hook=unique_fields)


def review(candidate, receipt):
    policy = read_json(POLICY)
    if (policy["schemaVersion"] != 1 or policy["publisher"] != "zicode"
            or policy["algorithm"] != "Ed25519" or policy["status"] != "disabled"):
        raise ValueError("Unsupported publisher policy. Signing is disabled")
    manifest = read_json(candidate / "plugin.json")
    if manifest["publisher"] != policy["publisher"]:
        raise ValueError("Publisher mismatch")
    ids = policy["pluginIds"]
    if not isinstance(ids, list) or manifest["id"] not in ids:
        raise ValueError("Plugin ID is outside the publisher allowlist")
    catalog = read_json(candidate / "catalog.json")
    record = read_json(receipt)
    if record.get("signatureVerified") or (candidate / "package.json").exists():
        raise ValueError("Expected an unsigned candidate")
    encoding = dict(hash="SHA-256", encoding="UTF-8", content="files array in listed order",
                    objectKeyOrder=["path", "size", "sha256"], ensureAscii=False,
                    separators=[",", ":"], trailingNewline=False)
    if (not record.get("directoryIndexSha256") or record.get("directoryIndexEncoding") != encoding
            or any(list(row) != encoding["objectKeyOrder"] for row in record["files"])):
        raise ValueError("Missing or unsupported directory encoding")
    # inspect verifies the original digest in listed order, then exports a separate
    # sorted inventory. Its digest can legitimately differ from the receipt.
    proof = inspect(candidate, receipt)
    if record.get("source", {}).get("dirty") or catalog.get("source", {}).get("dirty"):
        raise ValueError("Uncommitted candidate source")
    return {
        "publisher": policy["publisher"],
        "pluginId": proof["packageId"],
        "packageVersion": proof["packageVersion"],
        "manifestSha256": proof["manifestSha256"],
        "receiptSha256": proof["receiptSha256"],
        "directoryIndexSha256": record["directoryIndexSha256"],
        "normalizedIndexSha256": proof["directoryIndexSha256"],
        "operations": proof["operations"],
        "compressionRisks": proof["compressionPreflight"]["risks"],
        "scopeMatched": True,
        "signingEnabled": False,
        "signatureIssued": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--audit-only", action="store_true",
                        help="Return success for a matching unsigned inventory only")
    args = parser.parse_args()
    try:
        report = review(args.candidate.absolute(), args.receipt.absolute())
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2))
    if not args.audit_only:
        parser.exit(3, "Formal signing is disabled pending custody and signer review.\n")


if __name__ == "__main__":
    main()
