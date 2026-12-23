import { strict as assert } from "node:assert";
import { test } from "node:test";
import { runCompare, requestFor, verifyFixture, manifest } from "./compare.mjs";

test("match the external receipt before using the frozen Compare package", () => {
  assert.equal(verifyFixture(), "dd1397be4c0c43b17bf051fa169a946ae0aa9b192a2c7ddefdfedab7135871ce");
  assert.equal(manifest.contributes.capabilities.length, 5);
});

const run = async (suffix, input) => {
  const result = await runCompare("devtools.compare." + suffix, input);
  assert.equal(result.contractVersion, "1.0.0-rc.1");
  assert.equal(result.ok, true);
  return result.data.text;
};

test("JSON path and comparison preserve ordering rules and exact integers", async () => {
  assert.deepEqual(JSON.parse(await run("json.path", { text: '{"项":[1,2]}', query: "$.项[*]" })), [1, 2]);
  const pair = { left: "[1,2]", right: "[2,1]" };
  assert.equal(JSON.parse(await run("json.diff.ordered", pair)).equal, false);
  assert.equal(JSON.parse(await run("json.diff.unordered", pair)).equal, true);
  assert.match(await run("json.diff.ordered", { left: "18446744073709551615", right: "18446744073709551614" }), /18446744073709551615/);
});

test("regular expressions and text differences return the provider output", async () => {
  assert.match(await run("regex.matches", { text: "a12b", pattern: "[0-9]+" }), /1\.\.3: 12/);
  assert.match(await run("text.diff", { left: "old", right: "new" }), /\+new/);
});

test("reject malformed input, unknown actions, extra fields and oversized UTF-8", async () => {
  const id = "devtools.compare.json.path";
  for (const bad of [null, [], { query: "$" }, { query: "$", text: "{}", path: "/test" },
    { query: "$", text: "字".repeat(3000) }]) assert.throws(() => requestFor(id, bad));
  assert.throws(() => requestFor("invalid", {}));
  const failure = await runCompare(id, { query: "$", text: "{" });
  assert.equal(failure.ok, false);
});
