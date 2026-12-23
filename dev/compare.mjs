import { createHash } from "node:crypto";
import { readFileSync, readdirSync, lstatSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";
import { spawn } from "node:child_process";

// Reviewed, public, unsigned test fixture. Never accept a module or file path over HTTP.
export const fixture = fileURLToPath(new URL("../tests/fixtures/devtools-compare-precise/compare-0.1.1-candidate-01", import.meta.url));
const sha = data => createHash("sha256").update(data).digest("hex");
const receiptHash = "712b7e088fa54f2dda1cd43e2b4763d79bbb9a70e89960a104843b76bd6d99f3";
export const wasmHash = "9a9580787e6bb37fec29ba889622d08e41bc032be8b599d43f11e24174ffe886";
export const manifest = JSON.parse(readFileSync(join(fixture, "plugin.json"), "utf8"));
export function verifyFixture() {
  const raw = readFileSync(fixture + "-verification.json");
  if (sha(raw) !== receiptHash) throw Error("Unexpected Compare receipt");
  const receipt = JSON.parse(raw);
  if (manifest.id !== receipt.pluginId || manifest.version !== receipt.packageVersion ||
      receipt.directoryIndexSha256 !== sha(JSON.stringify(receipt.files))) throw Error("Check Compare package identity");
  const files = readdirSync(fixture, { recursive: true, withFileTypes: true }).filter(item => !item.isDirectory());
  if (files.length !== receipt.files.length || files.some(item => !item.isFile())) throw Error("Unexpected fixture files");
  for (const { path, size, sha256 } of receipt.files) {
    const file = join(fixture, path);
    const stat = lstatSync(file);
    if (!stat.isFile() || stat.size !== size || sha(readFileSync(file)) !== sha256) throw Error("Changed Compare sample " + path);
  }
  return receipt.directoryIndexSha256;
}
export const limit = 48 * 1024;
export function requestFor(capabilityId, input) {
  const action = manifest.contributes.capabilities.find(item => item.id === capabilityId);
  if (!action || !input || typeof input !== "object" || Array.isArray(input)) throw Error("Unknown comparison");
  const schema = action.inputSchema;
  if (Object.keys(input).length !== schema.required.length || schema.required.some(key =>
    typeof input[key] !== "string" || Buffer.byteLength(input[key]) > schema.properties[key].maxLength))
    throw Error("Invalid comparison fields");
  const body = JSON.stringify({ pluginId: manifest.id, sceneId: "programming", capabilityId, commandId: null, input });
  if (Buffer.byteLength(body) > limit) throw Error("Input too large");
  return body;
}
export async function runCompare(capabilityId, input) {
  const body = requestFor(capabilityId, input);
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [fileURLToPath(new URL("./compare-worker.mjs", import.meta.url))], {
      stdio: ["pipe", "pipe", "ignore"], windowsHide: true, timeout: 5000, env: {},
    });
    const chunks = [];
    let size = 0;
    child.on("error", reject);
    child.stdin.on("error", reject);
    child.stdout.on("data", data => {
      size += data.byteLength;
      if (size > limit) child.kill();
      else chunks.push(data);
    });
    child.on("close", code => {
      try {
        if (code !== 0 || size > limit) throw Error("Compare could not complete");
        resolve(JSON.parse(Buffer.concat(chunks).toString("utf8")));
      } catch (error) { reject(error); }
    });
    child.stdin.end(body);
  });
}
