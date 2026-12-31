// Loopback test broker. The controller supplies an immutable test plan once over IPC.
import http from "node:http";
import { appendFileSync } from "node:fs";
import { bytes, sha, need, snapshot, validateSignature } from "./snapshot.mjs";
const api = "/v1/plugin-signing/requests";
const path = "/v1/transit/sign/zicode-lab-39";
function audit(file, row) {
  appendFileSync(file, JSON.stringify({ at: new Date().toISOString(), ...row }) + "\n");
}
process.once("message", async ({ port, token, client, paths, publisher, grants, log }) => {
  need(
    Number.isInteger(port) && port > 0 && port < 65536 && client && token,
    "missing test credentials",
  );
  const approvals = new Map(grants.map((g) => [g.ticket, g]));
  const receipts = new Map(),
    used = new Set(),
    reserved = new Set();
  const server = http.createServer(async (req, res) => {
    const reply = (status, value) => {
      res.writeHead(status, { "Content-Type": "application/json", "Cache-Control": "no-store" });
      res.end(JSON.stringify(value));
    };
    let requestId;
    try {
      need(
        req.method === "POST" &&
          req.url === api &&
          req.headers.authorization === "Bearer " + client &&
          !req.headers.origin,
        "access denied",
      );
      need(
        req.headers["content-type"] === "application/json" &&
          Number(req.headers["content-length"]) > 0 &&
          Number(req.headers["content-length"]) <= 3072,
        "bad input",
      );
      const data = [];
      for await (const chunk of req) data.push(chunk);
      const body = Buffer.concat(data),
        request = JSON.parse(body);
      need(bytes(request).equals(body), "invalid encoding");
      need(
        Object.keys(request).join(",") === "requestId,ticket,claims" &&
          /^[0-9a-f]{32}$/.test(request.requestId),
        "unexpected fields",
      );
      requestId = request.requestId;
      const grant = approvals.get(request.ticket);
      need(
        grant && grant.role === "qa-review" && grant.scope === "isolated-test-only",
        "approval required",
      );
      need(Date.now() < grant.until, "approval expired");
      const k = receipts.get(requestId);
      if (k) {
        need(k.hash === sha(body), "request conflict");
        audit(log, { requestId, event: "replay" });
        return reply(200, k.result);
      }
      need(!used.has(request.ticket), "already used");
      need(bytes(request.claims).equals(bytes(grant.claims)), "approval mismatch");
      const { message, claims } = snapshot(paths, publisher, grant.name, grant.stage);
      need(bytes(claims).equals(bytes(request.claims)), "source mismatch");
      need(!reserved.has(requestId) && Date.now() < grant.until, "approval spent");
      reserved.add(requestId);
      used.add(request.ticket);
      audit(log, { requestId, event: "approved", claims });
      const r = await fetch("http://127.0.0.1:" + port + path, {
        method: "POST",
        redirect: "error",
        signal: AbortSignal.timeout(4500),
        headers: { "Content-Type": "application/json", "X-Vault-Token": token },
        body: JSON.stringify({ input: message.toString("base64"), key_version: 1, prehashed: false }),
      });
      need(r.ok, "transit denied");
      const output = (await r.json()).data;
      need(
        output.key_version === 1 && output.signature.startsWith("vault:v1:"),
        "unexpected key version",
      );
      const signature = output.signature.slice("vault:v1:".length);
      validateSignature(publisher, message, signature);
      const result = {
        requestId,
        keyId: publisher.keyId,
        version: 1,
        sha256: claims.messageHash,
        signature,
      };
      audit(log, { requestId, event: "verified", messageBytes: message.length });
      receipts.set(requestId, { hash: sha(body), result });
      reply(200, result);
    } catch (err) {
      const safe = [
        "access denied",
        "bad input",
        "invalid encoding",
        "unexpected fields",
        "approval required",
        "approval expired",
        "request conflict",
        "already used",
        "approval mismatch",
        "source mismatch",
        "approval spent",
        "source digest",
        "transit denied",
        "unexpected key version",
        "invalid signature",
      ];
      const why = safe.includes(err.message) ? err.message : "unavailable";
      try {
        audit(log, { requestId, event: "rejected", why });
      } catch {}
      reply(why === "unavailable" ? 503 : 403, { error: why });
    }
  });
  server.listen(0, "127.0.0.1", () => process.send({ port: server.address().port }));
  process.on("disconnect", () => {
    server.closeAllConnections();
    server.close();
  });
});
