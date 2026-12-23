import { strict as assert } from "node:assert";
import { execFileSync } from "node:child_process";
import { readFileSync, readdirSync } from "node:fs";
import { test } from "bun:test";

test("the release is the portable application, including its tests", () => {
  const read = path => readFileSync(path, "utf8").replaceAll("\r\n", "\n");
  const pkg = JSON.parse(read("package.json"));
  const app = JSON.parse(read("dist/studio-tools.json"));
  assert.deepEqual(Object.keys(app), ["format", "id", "version", "sdk", "revision", "files"]);
  assert.equal(app.id, "com.zicode.tools");
  assert.equal(app.version, pkg.version);
  assert.equal(app.format, 1);
  assert.equal(app.sdk, "1.0.0");
  assert.equal(app.revision, execFileSync("git", ["rev-parse", "HEAD"], { encoding: "utf8" }).trim());
  const expected = ["tool-center.css", "zh-CN.js", ...readdirSync("src").map(f => "src/" + f)].sort();
  assert.deepEqual(Object.keys(app.files), expected);
  assert.ok(app.files["src/index.ts"] && app.files["src/QuickToolLinks.tsx"] && app.files["src/ToolCenterApp.tsx"]);
  assert.ok(expected.some(path => path.endsWith(".test.tsx")));
  const parser = new Bun.Transpiler({ loader: "tsx" });
  for (const [name, content] of Object.entries(app.files)) {
    assert.equal(content, read(name), name);
    if (!name.startsWith("src/")) continue;
    const isTest = /\.test\.tsx?$/.test(name);
    for (const { path: id } of parser.scanImports(content)) {
      if (/^\.\/[\w-]+$/.test(id)) continue;
      if (/^(react(?:\/jsx-(?:dev-)?runtime)?|react-dom(?:\/client)?|@zicode\/studio-sdk\/tools(?:\/(?:images|runner|download))?)$/.test(id)) continue;
      if (isTest && /^(vitest|@testing-library\/(dom|react)|node:[\w_]+)$/.test(id)) continue;
      assert.fail(name + " imports " + id + " outside the Studio tools interface");
    }
  }
});
