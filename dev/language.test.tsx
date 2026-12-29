import { cleanup, fireEvent, render, within } from "@testing-library/react";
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

it("refreshes both labels and opens the SDK dialog in the active language", () => {
  setLocale("zh-CN");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false }));
  const onChange = vi.fn(() => view.rerender(<LanguageControls onChange={onChange} />));
  const view = render(<LanguageControls onChange={onChange} />);
  for (const [toggle, label, title] of [
    ["English", "Studio settings", "Studio settings"],
    ["简体中文", "Studio 设置", "Studio 共享设置"],
  ]) {
    fireEvent.click(view.getByRole("button", { name: toggle }));
    const button = view.getByRole("button", { name: label });
    const show = vi.fn();
    const original = HTMLDialogElement.prototype.showModal;
    HTMLDialogElement.prototype.showModal = show;
    try {
      fireEvent.click(button);
      const dialog = document.querySelector("dialog")!;
      expect(show).toHaveBeenCalledOnce();
      expect(dialog.getAttribute("aria-label")).toBe(title);
      expect(within(dialog).getByText(title)).toBeTruthy();
      fireEvent(dialog, new Event("close"));
    } finally {
      HTMLDialogElement.prototype.showModal = original;
    }
  }
  expect(onChange).toHaveBeenCalledTimes(2);
});
