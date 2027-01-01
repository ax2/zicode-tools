import { readFileSync } from "node:fs";
import { getLocale, setLocale, t } from "@zicode/studio-sdk/tools";
import { expect, it } from "vitest";
import { contractHint, objectError, prepareContractInput, unresolvedTime } from "../src/tool-contracts";
import type { ToolInputValue } from "../src/tool-json-input";

function messages() {
  const fields = [{ key: "pattern", label: "Pattern", required: true, kind: "string" as const }];
  const pattern = prepareContractInput("regex-review", fields, { pattern: "é".repeat(2049) });
  const zones = prepareContractInput("zones-lines", [], { targetZones: "UTC\nUTC" });
  const nested = Array.from({ length: 62 }).reduce<ToolInputValue>(value => [value], null);
  expect(contractHint("zones-lines")).toBe(contractHint("zones-array"));
  return [
    contractHint("receiver"), contractHint("inspect"), contractHint("zones-array"), contractHint("regex-review"),
    objectError(Object.fromEntries(Array.from({ length: 129 }, (_, i) => [i, i]))),
    objectError({ nested }),
    objectError({ text: "a".repeat(8192) }),
    "error" in zones ? zones.error : undefined,
    "error" in pattern ? pattern.error : undefined,
    unresolvedTime("zones-array", { data: { status: "ambiguous", rows: [] } }),
    unresolvedTime("zones-array", { data: { status: "nonexistent", rows: [] } }),
  ];
}

it("keeps contract hints and validation messages in the SDK dictionary across locale changes", () => {
  expect(readFileSync("src/tool-contracts.ts", "utf8")).not.toMatch(/\p{Script=Han}/u);
  const previous = getLocale();
  try {
    setLocale("en");
    const english = messages();
    expect(new Set(english).size).toBe(11);
    setLocale("zh-CN");
    const chinese = messages();
    english.forEach((key, i) => {
      expect(key).toMatch(/^[A-Z]/);
      expect(chinese[i]).toMatch(/\p{Script=Han}/u);
      expect(chinese[i]).toBe(t(key!));
    });
    expect(t("Download PNG")).toBe("下载 PNG 图片");
    setLocale("en");
    expect(messages()).toEqual(english);
    expect(t("Download PNG")).toBe("Download PNG");
  } finally { setLocale(previous); }
});
