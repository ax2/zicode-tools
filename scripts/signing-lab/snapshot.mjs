// Frozen test vectors. Never derive an allowlist from caller-supplied receipts.
import { readFileSync, readdirSync } from "node:fs";
import { createHash, createPublicKey, verify } from "node:crypto";
import { join } from "node:path";
export const sha = (data) => createHash("sha256").update(data).digest("hex");
export const json = (buffer) =>
  JSON.parse(
    Buffer.from(buffer)
      .toString("utf8")
      .replace(/^\uFEFF/, ""),
  );
export const bytes = (v) => Buffer.from(JSON.stringify(v));
export function need(value, msg) {
  if (!value) throw Error(msg);
}
export const inputs = [
  ["json-object", "0.1.1", "0.1.2", "dc0296e38e85fcfae421df2759520460b07e0cc1465bb8716a56d80605d8483b"],
  ["time-zone", "0.2.0", "0.2.1", "2e58b3cc4e39cc4f554929c59da7eceabc6d5e65e1a88052119ab5aa1f95ec8c"],
  ["timezone", "0.2.0", "0.2.1", "87cb65deea5985e2609e3ec697f70fbec7a0a06a5e97042b19bfcd8fe46e4a71"],
  [
    "regex-replace",
    "0.2.0",
    "0.2.1",
    "9ade4c1339c053bdd0beab1da1725e927931477a3a927c1c84d1925b35580e7a",
  ],
];

export function checkPolicy(policy) {
  need(
    policy.schemaVersion === 1 &&
      policy.publisher === "zicode" &&
      policy.algorithm === "Ed25519" &&
      policy.status === "disabled",
    "disabled policy required",
  );
  for (const field of [
    "publicKeyBase64",
    "fingerprintSha256",
    "signingServiceRef",
    "custodian",
    "reviewer",
  ])
    need(policy[field] === null, "test configuration only");
  need(
    bytes(policy.pluginIds).equals(bytes(inputs.map(([name]) => "com.zicode.devtools." + name))),
    "unexpected plugin scope",
  );
}
// Only the four byte-pinned receipts are accepted. Inventory paths and links are
// also checked by the repository preflight before the inputs are copied.
function collectFiles(root, prefix = "") {
  return readdirSync(root, { withFileTypes: true })
    .flatMap((entry) => {
      const file = join(root, entry.name),
        path = prefix + entry.name;
      if (entry.isDirectory()) return collectFiles(file, path + "/");
      need(entry.isFile(), "regular files required");
      return [{ path, bytes: readFileSync(file) }];
    })
    .sort((a, b) => a.path.localeCompare(b.path, "en"));
}
export function snapshot(paths, publisher, artifact, stage) {
  const idx = inputs.findIndex((x) => x[0] === artifact);
  need(idx >= 0 && [0, 1].includes(stage), "outside scope");
  const [name, from, to, receiptHash] = inputs[idx],
    dir = paths[idx];
  const data = readFileSync(dir + "-verification.json");
  need(sha(data) === receiptHash, "receipt mismatch");
  const receipt = json(data),
    entries = collectFiles(dir);
  const expected = new Map(receipt.files.map((x) => [x.path, x]));
  need(expected.size === entries.length && expected.size === receipt.files.length, "inventory length");
  for (const x of entries) {
    const f = expected.get(x.path);
    need(f && sha(x.bytes) === f.sha256 && x.bytes.length === f.size, "source digest");
  }
  const plugin = entries.find((x) => x.path === "plugin.json"),
    catalog = entries.find((x) => x.path === "catalog.json");
  const m = json(plugin.bytes),
    c = json(catalog.bytes);
  need(
    m.publisher === "zicode" && m.id === "com.zicode.devtools." + name && c.packageId === m.id,
    "publisher/ID",
  );
  need(m.version === from && c.packageVersion === from, "source version");
  // Only synthetic test copies in memory. Original receipts describe the unchanged inputs only.
  if (stage) {
    m.version = to;
    c.packageVersion = to;
    plugin.bytes = Buffer.from(JSON.stringify(m, null, 2) + "\n");
    catalog.bytes = Buffer.from(JSON.stringify(c, null, 2) + "\n");
  }
  const files = entries.map(({ path, bytes }) => ({ path, sha256: sha(bytes), size: bytes.length }));
  const payload = { schemaVersion: 1, publisher, files },
    message = bytes(payload);
  const claims = {
    scope: "isolated-test-only",
    id: m.id,
    version: m.version,
    receiptHash,
    permissionsHash: sha(bytes(m.permissions)),
    messageHash: sha(message),
    keyId: publisher.keyId,
    keyVersion: 1,
  };
  return { entries, payload, message, claims };
}
export function validateSignature(publisher, msg, sig) {
  const raw = Buffer.from(publisher.publicKey, "base64"),
    s = Buffer.from(sig, "base64");
  need(
    publisher.name === "zicode" && raw.length === 32 && sha(raw) === publisher.keyId,
    "publisher mismatch",
  );
  const key = createPublicKey({
    format: "jwk",
    key: { kty: "OKP", crv: "Ed25519", x: raw.toString("base64url") },
  });
  need(
    s.length === 64 && s.toString("base64") === sig && verify(null, msg, key, s),
    "invalid signature",
  );
}
