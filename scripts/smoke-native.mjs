import { once } from "node:events";
import { strict as assert } from "node:assert";
import { createServer } from "vite";

const server = await createServer({ mode: "native", optimizeDeps: { noDiscovery: true, include: [] }, server: { hmr: false }, logLevel: "error" });
try {
  // Vite's high-level listen(0) can fall back to 5173. Let the OS reserve
  // the socket atomically so checks can overlap other development sessions.
  server.httpServer.listen(0, "127.0.0.1");
  await once(server.httpServer, "listening");
  const address = server.httpServer.address();
  assert.equal(address.address, "127.0.0.1");
  const origin = "http://127.0.0.1:" + address.port;
  const html = await (await fetch(origin)).text();
  assert.match(html, /dev\/main.tsx/);
  assert.equal((await fetch(origin + "/dev/main.tsx")).status, 200);
  assert.equal((await fetch(origin + "/src/ToolCenterApp.tsx")).status, 200);
  const call = (body, from = origin) => fetch(origin + "/__studio/compare", {
    method: "POST", headers: { "content-type": "application/json", origin: from }, body: JSON.stringify(body),
  });
  const request = { capabilityId: "devtools.compare.json.path", input: { text: "[10,20,30]", query: "$[1]" } };
  assert.equal((await call(request, "https://example.invalid")).status, 403);
  assert.equal((await call({ ...request, capabilityId: "not-approved" })).status, 400);
  assert.equal((await call({ ...request, input: { text: "not json", query: "$" } })).status, 422);
  assert.equal((await call({ text: "x".repeat(50 * 1024) })).status, 413);
  const response = await call(request);
  assert.equal(response.status, 200);
  assert.deepEqual(JSON.parse((await response.json()).result.text), [20]);
  console.log("Loopback dev host verified on port", address.port, "with five requests to the frozen WASI package.");
} finally { await server.close(); }
