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


def review(candidate, receipt, *, fixture_inventory=False):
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
    sources = [item["source"] for item in (record, catalog) if "source" in item]
    # Most non-JSON candidates record their build state only in this indexed file.
    if any(item["path"] == "provenance.json" for item in record["files"]):
        sources.append(read_json(candidate / "provenance.json"))
    if not sources or any(not isinstance(item, dict) or type(item.get("dirty")) is not bool
                          for item in sources):
        raise ValueError("Missing or invalid candidate source state")
    dirty = any(item["dirty"] for item in sources)
    if dirty and not fixture_inventory:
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
        "sourceDirty": dirty,
        "fixtureOnly": fixture_inventory,
        "signingEnabled": False,
        "signatureIssued": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("receipt", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--audit-only", action="store_true",
                      help="Check unsigned inventory and reject any declared dirty source")
    mode.add_argument("--fixture-inventory", action="store_true",
                      help="Read historical QA inventory including its dirty flag. Never approve it")
    args = parser.parse_args()
    try:
        report = review(args.candidate.absolute(), args.receipt.absolute(),
                        fixture_inventory=args.fixture_inventory)
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2))
    if not (args.audit_only or args.fixture_inventory):
        parser.exit(3, "Formal signing is disabled pending custody and signer review.\n")


if __name__ == "__main__":
    main()
