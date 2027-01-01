import { cleanup, fireEvent, render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { getLocale, setLocale } from "@zicode/studio-sdk/tools";
import { applyStartupLocale, LanguageControls } from "./language";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  setLocale("zh-CN");
});

it.each([
  ["?lang=en", "zh-CN", "en"],
  ["?lang=zh-CN", "en", "zh-CN"],
  ["?locale=en", "zh-CN", "en"],
  ["?lang=en&locale=zh-CN", "zh-CN", "en"],
  ["?lang=bad&locale=en", "zh-CN", "en"],
  ["?lang=constructor", "en", "en"],
  ["", "en", "en"],
  ["?lang=unknown", undefined, "zh-CN"],
] as const)("resolves %s before shared locale %s", (search, shared, expected) => {
  setLocale("zh-CN");
  applyStartupLocale(search, shared);
  expect(getLocale()).toBe(expected);
  expect(document.documentElement.lang).toBe(expected);
});

it("switches languages without duplicating the tool center settings action", () => {
  setLocale("zh-CN");
  const onChange = vi.fn(() => view.rerender(<LanguageControls onChange={onChange} />));
  const view = render(<LanguageControls onChange={onChange} />);
  for (const [toggle, locale] of [["English", "en"], ["简体中文", "zh-CN"]]) {
    expect(view.getAllByRole("button")).toHaveLength(1);
    fireEvent.click(view.getByRole("button", { name: toggle }));
    expect(getLocale()).toBe(locale);
  }
  expect(onChange).toHaveBeenCalledTimes(2);
});
