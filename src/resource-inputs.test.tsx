import { afterEach, expect, it } from "vitest";
import { fireEvent } from "@testing-library/react";
import { mountResourceInputs } from "./resource-inputs";
import { getLocale, setLocale, t } from "@zicode/studio-sdk/tools";

let mounted: ReturnType<typeof mountResourceInputs> | undefined;
afterEach(() => { mounted?.destroy(); mounted = undefined; document.body.replaceChildren(); });
it("reuses typed fields, preserves false/zero, omits untouched optional fields and disables inputs", () => {
  const container = document.createElement("div"); document.body.append(container);
  mounted = mountResourceInputs(container, { type: "object", properties: {
    count: { type: "integer", minimum: 0 }, flag: { type: "boolean" }, optional: { type: "string" },
  }, required: ["count", "flag"] });
  expect(mounted.prepare()).toHaveProperty("error");
  const input = container.querySelector("input"), select = container.querySelector("select");
  if (!input || !select) throw new Error("Expected typed fields");
  fireEvent.change(input, { target: { value: "0" } });
  fireEvent.change(select, { target: { value: "1" } });
  expect(mounted.prepare()).toEqual({ input: { count: 0, flag: false } });
  mounted.setValues({ count: 8, unrelated: 9 });
  expect(mounted.prepare()).toEqual({ input: { count: 8, flag: false } });
  mounted.setDisabled(true);
  expect([...container.querySelectorAll("input,select,textarea")].every(element => (element as HTMLInputElement).disabled)).toBe(true);
});
it("rejects unsupported schemas without silently dropping constraints", () => {
  const container = document.createElement("div");
  expect(() => mountResourceInputs(container, { type: "object", properties: { nested: { type: "object", properties: { value: { type: "string", pattern: "^x" } } } } })).toThrow("resource_inputs_unsupported");
});
it("uses compact multiline controls for bounded resource-tool strings", () => {
  const container = document.createElement("div"); document.body.append(container);
  mounted = mountResourceInputs(container, { type: "object", required: ["maxWidth", "quality"], properties: {
    maxWidth: { type: "string", maxLength: 4 }, quality: { type: "string", maxLength: 2 }, report: { type: "string" },
  } });
  const fields = [...container.querySelectorAll("textarea")];
  expect(fields.map(field => field.rows)).toEqual([1, 1, 6]);
  fireEvent.change(fields[0], { target: { value: "2" } });
  fireEvent.change(fields[1], { target: { value: "85" } });
  expect(mounted.prepare()).toEqual({ input: { maxWidth: "2", quality: "85" } });
});

it("keeps literal string enum labels and request values while translating built-in choices", () => {
  const locale = getLocale();
  const container = document.createElement("div");
  document.body.append(container);
  try {
    setLocale("zh-CN");
    mounted = mountResourceInputs(container, { type: "object", properties: {
      level: { type: "string", enum: ["unknown", "error", ""] },
      flag: { type: "boolean" },
    } });
    setLocale("zh-CN"); // Exercise the shell DOM translation pass after the form mounts.
    const [levels, flags] = [...container.querySelectorAll("select")];
    expect([...levels.options].map(option => option.textContent))
      .toEqual([t("Not provided"), "unknown", "error", t("Empty text")]);
    expect([...flags.options].map(option => option.textContent))
      .toEqual([t("Not provided"), t("True"), t("False")]);

    fireEvent.change(levels, { target: { value: "0" } });
    fireEvent.change(flags, { target: { value: "1" } });
    expect(mounted.prepare()).toEqual({ input: { level: "unknown", flag: false } });
    fireEvent.change(levels, { target: { value: "2" } });
    expect(mounted.prepare()).toEqual({ input: { level: "", flag: false } });

    setLocale("en");
    expect(levels.options[1].textContent).toBe("unknown");
    expect(levels.options[2].textContent).toBe("error");
  } finally {
    setLocale(locale);
  }
});

it("checks regex review patterns by UTF-8 bytes without changing generic string limits", () => {
  const container = document.createElement("div"); document.body.append(container);
  const schema = { type: "object", required: ["pattern"], properties: { pattern: { type: "string", maxLength: 4096 } } };
  const good = "中".repeat(1365) + "x";
  mounted = mountResourceInputs(container, schema, "regex-review");
  const field = container.querySelector("textarea")!;
  fireEvent.change(field, { target: { value: good } });
  expect(mounted.prepare()).toEqual({ input: { pattern: good } });
  fireEvent.change(field, { target: { value: good + "a" } });
  expect(mounted.prepare()).toHaveProperty("field", "pattern");
  expect(field.getAttribute("aria-invalid")).toBe("true");
  expect(field.value).toBe(good + "a");
  mounted.destroy();
  mounted = mountResourceInputs(container, schema);
  fireEvent.change(container.querySelector("textarea")!, { target: { value: good + "a" } });
  expect(mounted.prepare()).toEqual({ input: { pattern: good + "a" } });
});
