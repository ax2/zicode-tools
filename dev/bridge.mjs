import { limit, runCompare, verifyFixture } from "./compare.mjs";

// Only requests from this Vite instance can reach the verified compute fixture.
export function compareBridge() {
  return {
    name: "studio-tools-compare",
    configureServer(server) {
      verifyFixture();
      let busy = false;
      server.middlewares.use(async (request, response, next) => {
        if (request.url !== "/__studio/compare") return next();
        const address = server.httpServer?.address();
        const send = (status, body = {}) => {
          response.writeHead(status, { "Content-Type": "application/json", "Cache-Control": "no-store" });
          response.end(JSON.stringify(body));
        };
        if (!address || typeof address === "string" || address.address !== "127.0.0.1" ||
            request.headers.host !== "127.0.0.1:" + address.port ||
            request.headers.origin !== "http://" + request.headers.host) return send(403);
        if (request.method !== "POST" || request.headers["content-type"] !== "application/json") return send(405);
        if (busy) return send(409);
        busy = true;
        try {
          const chunks = [];
          let size = 0;
          for await (const part of request) {
            if ((size += part.length) > limit) return send(413);
            chunks.push(part);
          }
          const { capabilityId, input } = JSON.parse(Buffer.concat(chunks).toString("utf8"));
          const result = await runCompare(capabilityId, input);
          if (result.contractVersion !== "1.0.0-rc.1" || !result.ok || typeof result.data?.text !== "string")
            return send(422, { error: result.error?.code || "Invalid result" });
          send(200, { result: result.data });
        } catch { send(400); }
        finally { busy = false; }
      });
    },
  };
}
