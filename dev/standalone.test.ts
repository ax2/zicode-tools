import { act, fireEvent, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { setLocale } from "@zicode/studio-sdk/tools";
import { mountToolCenter } from "../src";
import { mountQuickTools } from "../src/QuickToolLinks";
import { mountStandalone } from "./standalone";
import { scope } from "./gateway";

let app: ReturnType<typeof mountStandalone> | undefined;
afterEach(() => {
  act(() => app?.destroy());
  app = undefined;
  vi.unstubAllGlobals();
  document.body.replaceChildren();
  setLocale("en");
});

function mount(native = false) {
  setLocale("en");
  const main = document.createElement("main");
  const anchor = document.createElement("div");
  document.body.append(anchor, main);
  const show = vi.fn();
  act(() => { app = mountStandalone({ mountToolCenter, mountQuickTools }, main, anchor, native, show); });
  return { main, anchor, show, tools: within(main), quick: within(anchor), gateway: app!.gateway };
}

it.each([false, true])("opens the SDK dialog in the active language without running a tool (native=%s)", async native => {
  const fetch = vi.fn().mockResolvedValue({ ok: false });
  vi.stubGlobal("fetch", fetch);
  const { tools, gateway, show } = mount(native);
  const invoke = vi.spyOn(gateway.api, "invoke");
  const original = HTMLDialogElement.prototype.showModal;
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  try {
    expect(fetch).not.toHaveBeenCalled();
    for (const [locale, label, title, unavailable] of [
      ["en", "Model settings", "Studio settings", "No editable local model service."],
      ["zh-CN", "模型设置", "Studio 共享设置", "未连接可编辑的本地模型服务。"],
    ] as const) {
      act(() => { setLocale(locale); app!.refresh(); });
      fireEvent.click(tools.getByRole("button", { name: label }));
      const dialog = within(document.body).getByRole("dialog", { name: title });
      expect(within(dialog).getByText(title)).toBeTruthy();
      await within(dialog).findByText(unavailable);
      fireEvent(dialog, new Event("close"));
      expect(document.querySelector("dialog")).toBeNull();
    }
    expect(fetch.mock.calls.map(([path]) => path)).toEqual(["/__studio/settings", "/__studio/settings"]);
    expect(show).not.toHaveBeenCalled();
    expect(invoke).not.toHaveBeenCalled();
  } finally { HTMLDialogElement.prototype.showModal = original; }
});

it.each([false, true])("updates launcher and directory favorites together (native=%s)", async native => {
  const { tools, quick, gateway, anchor } = mount(native);
  const { title, accessId } = gateway.tools[0];
  const name = "Favorite: " + title;
  const star = await tools.findByRole("button", { name });
  fireEvent.click(tools.getByRole("button", { name: "Commands" }));
  fireEvent.click(await quick.findByRole("button", { name: "All tools" }));
  fireEvent.click(await quick.findByRole("button", { name }));
  const remove = await quick.findByRole("button", { name: "Remove favorite: " + title });
  await waitFor(() => expect(star.getAttribute("aria-pressed")).toBe("true"));
  expect((await gateway.store.read(scope)).favorites).toEqual([accessId]);
  fireEvent.click(remove);
  await waitFor(() => expect(star.getAttribute("aria-pressed")).toBe("false"));
  expect((await gateway.store.read(scope)).favorites).toEqual([]);
  fireEvent.keyDown(anchor.querySelector("input")!, { key: "Escape" });
  expect(anchor.querySelector("details")!.open).toBe(false);
  expect(document.activeElement).toBe(anchor.querySelector("summary"));
});

it("returns to the directory and reopens the same draft and result without running again", async () => {
  const { tools, quick, gateway, main, show } = mount();
  const invoke = vi.spyOn(gateway.api, "invoke");
  const title = gateway.tools[1].title;
  fireEvent.click(await tools.findByRole("button", { name: "Favorite: " + title }));
  fireEvent.click(tools.getByRole("button", { name: "Open tool: " + title }));
  const input = () => main.querySelector<HTMLTextAreaElement>("form textarea")!;
  const result = () => main.querySelector<HTMLTextAreaElement>("[data-tool-result]")!;
  await waitFor(() => expect(input()).toBeTruthy());
  fireEvent.change(input(), { target: { value: "书A" } });
  fireEvent.click(tools.getByRole("button", { name: "Execute tool" }));
  await waitFor(() => expect(result()?.value).toContain('"4"'));
  const commands = () => fireEvent.click(tools.getByRole("button", { name: "Commands" }));
  commands();
  fireEvent.click(await quick.findByRole("button", { name: "Choose quick tools" }));
  await tools.findByRole("button", { name: "All tools" });
  commands();
  fireEvent.click(await quick.findByText(title));
  await waitFor(() => expect(main.querySelector(".manual-tool-directory-list")?.hasAttribute("hidden")).toBe(true));
  act(() => { setLocale("zh-CN"); app!.refresh(); });
  expect(input().value).toBe("书A");
  expect(result().value).toContain('"4"');
  expect(invoke).toHaveBeenCalledTimes(1);
  expect(show).not.toHaveBeenCalled();
});

it("drops host subscriptions and session data on destroy", async () => {
  const { tools, quick, show } = mount();
  fireEvent.click(await tools.findByRole("button", { name: "Favorite: JSON 格式化" }));
  fireEvent.click(tools.getByRole("button", { name: "Commands" }));
  fireEvent.click(await quick.findByRole("button", { name: "Translate" }));
  expect(show).toHaveBeenCalledWith("translation");
  act(() => app!.destroy());
  const next = mount();
  window.dispatchEvent(new Event("zicode:open-translation"));
  expect(show).toHaveBeenCalledTimes(1);
  expect(next.show).toHaveBeenCalledTimes(1);
  expect((await next.gateway.store.read(scope)).favorites).toEqual([]);
});
