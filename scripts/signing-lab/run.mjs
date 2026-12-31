// Windows-only disposable integration test. No production server or user token is accepted.
import { readFileSync as read, writeFileSync as write, mkdirSync, copyFileSync, cpSync } from "node:fs";
import { join, resolve } from "node:path";
import { spawn, fork, execFileSync } from "node:child_process";
import { once } from "node:events";
import { randomBytes } from "node:crypto";
import { createServer } from "node:net";

import { setTimeout as wait } from "node:timers/promises";
import {
  inputs,
  snapshot,
  sha,
  need,
  bytes,
  json,
  checkPolicy,
  validateSignature,
} from "./snapshot.mjs";

const [out, exe, python, ...candidates] = process.argv.slice(2);
need(
  process.platform === "win32" && candidates.length === inputs.length,
  "Use replay.ps1 with four frozen input paths",
);
const tools = resolve(import.meta.dirname, "../..");
const scratch = join(out, "scratch"),
  signed = join(out, "test-only");
const cfg = json(read(join(tools, "zi-devtools/plugins/publisher-policy.json")));
checkPolicy(cfg);
const vaultSha = "ecc297511f086571e4b961fdf70f98c79b7bef7d7bd3d5ba62ca42616c3046ed";
need(sha(read(exe)) === vaultSha, "Expected official Vault 2.2.3 Windows amd64 binary");
for (const path of [out, scratch, signed]) mkdirSync(path);
const paths = [];
for (const [i, d] of candidates.entries()) {
  const [n, , , digest] = inputs[i];
  const receipt = d + "-verification.json";
  need(sha(read(receipt)) === digest, "receipt pin");
  const entry = join(tools, "zi-devtools/scripts/plugin_signing_preflight.py");
  const args = ["-E", "-s", "-B", entry, d, receipt];
  const audit = json(execFileSync(python, [...args, "--fixture-inventory"], { windowsHide: true }));
  need(
    audit.fixtureOnly &&
      audit.scopeMatched &&
      !audit.signingEnabled &&
      !audit.signatureIssued &&
      audit.pluginId === cfg.pluginIds[i],
    "scope",
  );
  let denied = false;
  try {
    execFileSync(python, args, { windowsHide: true, stdio: "pipe" });
  } catch (e) {
    // Only the pinned lab receipts above may use historical dirty builds.
    denied = audit.sourceDirty
      ? e.status === 2 && e.stderr?.toString().includes("Uncommitted candidate source")
      : e.status === 3;
  }
  need(denied, "formal gate");
  const p = join(scratch, n);
  cpSync(d, p, { recursive: true });
  copyFileSync(receipt, p + "-verification.json");
  paths.push(p);
}
const random = () => randomBytes(24).toString("hex");
const root = random(),
  client = random(),
  key = "zicode-lab-39";
const tmp = createServer();
tmp.listen(0, "127.0.0.1");
await once(tmp, "listening");
const port = tmp.address().port;
tmp.close();
await once(tmp, "close");
const minimal = {
  SystemRoot: process.env.SystemRoot,
  Path: process.env.SystemRoot + "\\System32",
  TEMP: scratch,
  TMP: scratch,
  USERPROFILE: scratch,
  HOME: scratch,
  APPDATA: scratch,
  LOCALAPPDATA: scratch,
  CHECKPOINT_DISABLE: "1",
};
const child = spawn(
  exe,
  ["server", "-dev", "-dev-no-store-token", "-dev-listen-address=127.0.0.1:" + port],
  {
    cwd: scratch,
    env: { ...minimal, VAULT_DEV_ROOT_TOKEN_ID: root },
    stdio: "ignore",
    windowsHide: true,
  },
);
let broker,
  done = false;
const stop = async () => {
  if (child.exitCode === null && child.signalCode === null && child.pid) {
    const exit = once(child, "exit");
    child.kill();
    await exit;
  }
};
const interrupt = () => {
  if (broker?.connected) broker.disconnect();
  if (child.pid && !child.killed) child.kill();
};
process.once("SIGINT", interrupt);
process.once("SIGTERM", interrupt);
const record = {
  testOnly: true,
  backend: "Vault Transit",
  production: false,
  checks: [],
  denied: [],
  signatures: [],
};
function passed(s) {
  record.checks.push(s);
  console.log(s);
}
async function vault(url, data, token = root, expected = 200) {
  const r = await fetch("http://127.0.0.1:" + port + "/v1/" + url, {
    method: data ? "POST" : "GET",
    redirect: "error",
    signal: AbortSignal.timeout(7000),
    headers: { "Content-Type": "application/json", "X-Vault-Token": token },
    body: data ? JSON.stringify(data) : undefined,
  });
  need(
    r.status === expected ||
      (url.startsWith("transit/keys/") && token === root && data && r.status === 204),
    "Vault " + url + " HTTP " + r.status,
  );
  return r.status === 200 ? await r.json() : null;
}
try {
  await once(child, "spawn");
  for (let i = 0; i < 100; i++) {
    try {
      const status = await vault("sys/health");
      record.version = status.version;
      break;
    } catch {
      if (child.exitCode !== null) throw Error("Vault exit " + child.exitCode);
      await wait(150);
    }
  }
  need(record.version === "2.2.3", "health");
  await vault("sys/mounts/transit", { type: "transit" }, root, 204);
  await vault(
    "transit/keys/" + key,
    {
      type: "ed25519",
      derived: false,
      exportable: false,
      allow_plaintext_backup: false,
      auto_rotate_period: 0,
    },
    root,
    200,
  );
  const data = (await vault("transit/keys/" + key)).data;
  need(
    data.type === "ed25519" &&
      !data.derived &&
      !data.exportable &&
      !data.allow_plaintext_backup &&
      !data.deletion_allowed &&
      data.latest_version === 1,
    "test key policy",
  );
  const pk = Buffer.from(data.keys["1"].public_key, "base64");
  need(pk.length === 32, "public key format");
  const publisher = { name: "zicode", keyId: sha(pk), publicKey: pk.toString("base64") };
  record.testFingerprint = publisher.keyId;
  passed("Ephemeral local Ed25519 key v1, disabled export and plaintext backup");
  const policy = 'path "transit/sign/' + key + '" { capabilities = ["update"] }';
  await vault("sys/policies/acl/lab39", { policy }, root, 204);
  const creds = (
    await vault("auth/token/create", {
      policies: ["lab39"],
      no_default_policy: true,
      ttl: "10m",
      renewable: false,
    })
  ).auth;
  const token = creds.client_token,
    accessor = creds.accessor;
  await vault("transit/keys/" + key, null, token, 403);
  await vault("transit/sign/unrelated", { input: "dGVzdA==" }, token, 403);
  await vault("transit/keys/" + key + "/rotate", {}, token, 403);
  await vault("transit/sign/" + key, { input: "dGVzdA==" }, "", 403);
  passed("Vault service identity denied key management, other keys and anonymous use");
  const tasks = [];
  for (const [name] of inputs)
    for (const stage of [0, 1]) {
      const snap = snapshot(paths, publisher, name, stage);
      const grant = {
        name,
        stage,
        scope: "isolated-test-only",
        role: "qa-review",
        ticket: random(),
        until: Date.now() + 300000,
        claims: snap.claims,
      };
      tasks.push({
        snap,
        grant,
        request: { requestId: random().slice(0, 32), ticket: grant.ticket, claims: grant.claims },
      });
    }
  const expired = { ...tasks[0].grant, ticket: random(), until: 0 },
    extra = { ...tasks[0].grant, ticket: random() };
  const outage = { ...tasks[1].grant, ticket: random() };
  const log = join(out, "audit.jsonl");
  broker = fork(new URL("./broker.mjs", import.meta.url), [], {
    cwd: scratch,
    env: minimal,
    stdio: ["ignore", "ignore", "inherit", "ipc"],
    windowsHide: true,
  });
  const ready = once(broker, "message", { signal: AbortSignal.timeout(12000) });
  broker.send({
    port,
    token,
    client,
    paths,
    publisher,
    grants: [...tasks.map((t) => t.grant), expired, extra, outage],
    log,
  });
  const [bound] = await ready;
  const send = async (request, auth = client) => {
    const res = await fetch("http://127.0.0.1:" + bound.port + "/v1/plugin-signing/requests", {
      method: "POST",
      redirect: "error",
      signal: AbortSignal.timeout(10000),
      headers: { "Content-Type": "application/json", authorization: "Bearer " + auth },
      body: typeof request === "string" ? request : JSON.stringify(request),
    });
    return { status: res.status, ...(await res.json()) };
  };
  const first = tasks[0].request;
  async function deny(label, req, reason, auth) {
    const r = await send(req, auth);
    need(
      r.status >= 400 && r.error === reason,
      "negative test " + label + " returned " + r.status + " " + r.error,
    );
    record.denied.push(label);
  }
  await deny("no client identity", first, "access denied", "wrong");
  await deny("no approval", { ...first, ticket: random() }, "approval required");
  await deny("expired approval", { ...first, ticket: expired.ticket }, "approval expired");
  await deny("raw message", { ...first, input: "unapproved" }, "unexpected fields");
  await deny(
    "duplicate field",
    JSON.stringify(first).replace("{", '{"ticket":"duplicate",'),
    "invalid encoding",
  );
  for (const [key, value] of Object.entries({
    scope: "production",
    id: "com.zicode.devtools.*",
    version: "99.0.1",
    keyVersion: 2,
    keyId: "untrusted",
    permissionsHash: "mismatch",
    messageHash: "mismatch",
    receiptHash: "mismatch",
  })) {
    await deny(
      "modified " + key,
      { ...first, claims: { ...first.claims, [key]: value } },
      "approval mismatch",
    );
  }
  const file = join(paths[0], "plugin.json"),
    orig = read(file);
  try {
    write(file, Buffer.concat([orig, Buffer.from("\n")]));
    await deny("mutated snapshot", first, "source digest");
  } finally {
    write(file, orig);
  }
  passed("Invalid approvals, scope, key, payload, permissions and source changes blocked");
  const packages = [];
  for (const { snap, grant, request } of tasks) {
    const result = await send(request);
    need(result.status === 200, "broker response " + result.status + " " + result.error);
    need(
      result.requestId === request.requestId &&
        result.keyId === publisher.keyId &&
        result.version === 1 &&
        result.sha256 === sha(snap.message),
      "reply binding",
    );
    validateSignature(publisher, snap.message, result.signature);
    const packageManifest = { ...snap.payload, signature: result.signature };
    need(Buffer.byteLength(JSON.stringify(packageManifest, null, 2)) < 512 * 1024, "manifest size");

    const filename = "lab-" + grant.name + "-" + grant.stage + ".zicode-plugin";
    const manifest = Buffer.from(JSON.stringify(packageManifest, null, 2));
    const target = join(signed, filename);
    const stored = json(
      execFileSync(python, ["-I", "-B", join(import.meta.dirname, "archive.py"), target], {
        windowsHide: true,
        input: bytes({
          manifest: manifest.toString("base64"),
          entries: snap.entries.map((e) => ({ path: e.path, content: e.bytes.toString("base64") })),
        }),
      }),
    );
    const signature = result.signature;
    packages.push({
      n: grant.name,
      i: grant.stage,
      file: filename,
      version: snap.claims.version,
      files: snap.entries.length,
      signer: publisher.keyId,
      hash: sha(read(target)),
      manifestSha256: sha(manifest),
      testOnly: true,
      syntheticVersion: !!grant.stage,
    });
    record.signatures.push({
      ...snap.claims,
      bytes: snap.message.length,
      files: snap.entries.length,
      stored,
    });
    if (request === first) {
      need(JSON.stringify(await send(first)) === JSON.stringify(result), "reply not idempotent");
      await deny(
        "new request reusing approval",
        { ...first, requestId: random().slice(0, 32) },
        "already used",
      );
      await deny(
        "changed replay",
        { ...first, claims: { ...first.claims, version: "0.1.9" } },
        "request conflict",
      );
      let caught = false;
      try {
        validateSignature(publisher, Buffer.concat([snap.message, Buffer.from("\n")]), signature);
      } catch {
        caught = true;
      }
      need(caught, "unverified message");
    }
  }
  passed("8 signatures independently verified, archives match payloads, replay returned first receipt");
  await vault("auth/token/revoke-accessor", { accessor }, root, 204);
  await deny(
    "revoked service identity",
    { ...first, ticket: extra.ticket, requestId: random().slice(0, 32) },
    "transit denied",
  );
  passed("Revoked service capability denied, no alternate key");
  await stop();
  await deny(
    "service offline",
    { ...tasks[1].request, ticket: outage.ticket, requestId: random().slice(0, 32) },
    "unavailable",
  );
  passed("No signatures during Vault outage");
  const events = read(log, "utf8").trim().split("\n").map(JSON.parse);
  need(
    events.filter((e) => e.event === "verified").length === 8 &&
      events.filter((e) => e.event === "replay").length === 1,
    "audit",
  );
  write(join(out, "packages.json"), JSON.stringify(packages, null, 2));
  done = true;
} finally {
  if (broker?.connected) broker.disconnect();
  await stop();
  record.vaultStopped = true;
  if (done) write(join(out, "service.json"), JSON.stringify(record, null, 2));
}
