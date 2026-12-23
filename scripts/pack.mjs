import { install } from "./studio-sdk.mjs";
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { lstatSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";

const git = (...args) => execFileSync("git", args, { encoding: "utf8" }).trim();
const { version } = JSON.parse(readFileSync("package.json", "utf8"));
const { contract: sdk } = install(process.cwd(), "verify");
const revision = git("rev-parse", "HEAD");
if (!/^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/.test(version)) throw Error("Expected a stable X.Y.Z");
if (process.env.GITHUB_REF_TYPE === "tag" &&
    (process.env.GITHUB_REF_NAME !== "v" + version || process.env.GITHUB_SHA !== revision ||
     git("status", "--porcelain", "--untracked-files=normal")))
  throw Error("The release tag, package and clean source commit must agree");

if (!lstatSync("src").isDirectory()) throw Error("Expected the application source directory");
const paths = ["tool-center.css", "zh-CN.js", ...readdirSync("src").map(name => "src/" + name)].sort();
if (paths.length > 500 || new Set(paths.map(path => path.toLowerCase())).size !== paths.length ||
    !["src/index.ts", "src/QuickToolLinks.tsx", "src/ToolCenterApp.tsx"].every(name => paths.includes(name)))
  throw Error("Unexpected tool center layout");
const files = Object.fromEntries(paths.map(path => {
  if (path.startsWith("src/") && !/^src\/[a-zA-Z][\w-]*(?:\.test)?\.tsx?$/.test(path))
    throw Error("Unexpected source name " + path);
  if (!lstatSync(path).isFile()) throw Error("Expected a regular file " + path);
  const source = readFileSync(path, "utf8").replaceAll("\r\n", "\n");
  if (/[\r\0]/.test(source) || /\b(?:from\s*|import\s*\(\s*)["']\.\.\//.test(source))
    throw Error("Non-portable source " + path);
  return [path, source];
}));
const artifact = JSON.stringify({ format: 1, id: "com.zicode.tools", version, sdk, revision, files }) + "\n";
if (Buffer.byteLength(artifact) >= 8 * 1024 * 1024) throw Error("Source bundle exceeds desktop limits");
mkdirSync("dist", { recursive: true });
writeFileSync("dist/studio-tools.json", artifact);
console.log(version, revision, paths.length, "files", createHash("sha256").update(artifact).digest("hex"));
