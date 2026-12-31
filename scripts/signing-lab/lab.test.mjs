import assert from "node:assert/strict";
import { fork } from "node:child_process";
import { generateKeyPairSync, randomBytes, sign } from "node:crypto";
import { once } from "node:events";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { bytes, checkPolicy, inputs, json, sha, snapshot, validateSignature } from "./snapshot.mjs";

const policy = json(
  readFileSync(new URL("../../zi-devtools/plugins/publisher-policy.json", import.meta.url)),
);
function scratch(t) {
  const dir = mkdtempSync(join(tmpdir(), "zicode-qa-test-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}
test("lab cannot enable signing or accept a configured production identity", () => {
  checkPolicy(policy);
  for (const changes of [
    { status: "enabled" },
    { publisher: "other" },
    { algorithm: "unknown" },
    { signingServiceRef: "service" },
    { publicKeyBase64: "key" },
    { pluginIds: ["*"] },
  ]) {
    assert.throws(() => checkPolicy({ ...policy, ...changes }));
  }
  assert.equal(new Set(inputs.map((x) => x[3])).size, 4);
});
test("only frozen receipt hashes, IDs and two fixture stages are allowed", (t) => {
  const dir = scratch(t),
    path = join(dir, "candidate");
  writeFileSync(path + "-verification.json", "{}");
  assert.throws(() => snapshot([path], {}, "json-object", 0), /receipt mismatch/);
  for (const [id, stage] of [
    ["json-object", 2],
    ["json-object.other", 0],
    ["*", 1],
  ])
    assert.throws(() => snapshot([], {}, id, stage), /outside scope/);
});
test("checks raw Ed25519 messages, exact signatures, and the public fingerprint", () => {
  const { publicKey, privateKey } = generateKeyPairSync("ed25519");
  const raw = Buffer.from(publicKey.export({ format: "jwk" }).x, "base64url");
  const publisher = { name: "zicode", keyId: sha(raw), publicKey: raw.toString("base64") };
  const message = bytes({ schemaVersion: 1, publisher, files: [{ path: "a".repeat(6170) }] });
  const sig = sign(null, message, privateKey).toString("base64");
  validateSignature(publisher, message, sig);
  assert.throws(() => validateSignature({ ...publisher, keyId: "wrong" }, message, sig), /publisher/);
  assert.throws(() => validateSignature(publisher, message.subarray(1), sig), /signature/);
  assert.throws(() => validateSignature(publisher, message, sig.slice(4)), /signature/);
});
test("broker rejects invalid requests before reaching a signer and redacts credentials", async (t) => {
  const log = join(scratch(t), "audit.jsonl");
  const broker = fork(new URL("./broker.mjs", import.meta.url), [], {
    env: { SystemRoot: process.env.SystemRoot },
    windowsHide: true,
  });
  t.after(async () => {
    if (broker.connected) {
      const done = once(broker, "exit");
      broker.disconnect();
      await done;
    }
  });
  const random = () => randomBytes(24).toString("hex");
  const client = random(),
    token = random(),
    ticket = random(),
    expired = random();
  const grant = {
    role: "qa-review",
    scope: "isolated-test-only",
    ticket,
    until: Date.now() + 60000,
    claims: { scope: "isolated-test-only" },
  };
  const ready = once(broker, "message", { signal: AbortSignal.timeout(10000) });
  broker.send({
    port: 1,
    token,
    client,
    paths: [],
    publisher: {},
    grants: [grant, { ...grant, ticket: expired, until: 0 }],
    log,
  });
  const [{ port }] = await ready;
  const request = { requestId: random().slice(0, 32), ticket, claims: { scope: "production" } };
  const send = async (body, headers = {}) => {
    const r = await fetch("http://127.0.0.1:" + port + "/v1/plugin-signing/requests", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: "Bearer " + client, ...headers },
      body: typeof body === "string" ? body : JSON.stringify(body),
    });
    assert.equal(r.status, 403);
    return (await r.json()).error;
  };
  assert.equal(await send(request, { Authorization: "" }), "access denied");
  assert.equal(await send(request, { Origin: "http://localhost" }), "access denied");
  assert.equal(await send({ ...request, ticket: random() }), "approval required");
  assert.equal(await send({ ...request, ticket: expired }), "approval expired");
  assert.equal(await send({ ...request, input: "message" }), "unexpected fields");
  assert.equal(await send('{"ticket":0,"ticket":1}'), "invalid encoding");
  assert.equal(await send(request), "approval mismatch");
  const audit = readFileSync(log, "utf8");
  assert.equal(audit.trim().split("\n").length, 7);
  for (const secret of [token, client, ticket, expired]) assert(!audit.includes(secret));
});
