import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createHash } from "node:crypto";
import { WASI } from "node:wasi";
import { fixture, wasmHash } from "./compare.mjs";

const bytes = readFileSync(join(fixture, "runtime/tools.wasm"));
if (createHash("sha256").update(bytes).digest("hex") !== wasmHash) throw Error("Unknown WASM");
const wasi = new WASI({ version: "preview1", args: [], env: {}, preopens: {} });
const { instance } = await WebAssembly.instantiate(bytes, wasi.getImportObject());
process.exitCode = wasi.start(instance);
