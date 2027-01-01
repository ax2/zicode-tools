import { cleanup, fireEvent, render, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { setLocale } from "@zicode/studio-sdk/tools";
import { ToolCenterApp } from "../src/ToolCenterApp";
import { createGateway, scope } from "./gateway";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it.each([false, true])("keeps invalid JSON editable and only records a successful retry (native=%s)", async native => {
  setLocale("en");
  const fetch = vi.fn()
    .mockResolvedValueOnce({ status: 422, ok: false, json: async () => ({ error: "INVALID_INPUT" }) })
    .mockResolvedValueOnce({ status: 200, ok: true, json: async () => ({ result: { text: "[5]" } }) });
  vi.stubGlobal("fetch", fetch);
  const { store, api, tools } = createGateway(native);
  const view = render(<ToolCenterApp entries={[]} toolApi={api} accessStore={store}
    scope={scope} onManage={vi.fn()} onCommands={vi.fn()} onOpen={vi.fn()} />);
  fireEvent.click(await view.findByRole("button", { name: "Open tool: " + tools[0].title }));
  const form = await view.findByRole("form");
  const input = form.querySelector("textarea")!;
  fireEvent.change(input, { target: { value: "{" } });
  if (native) fireEvent.change(view.getByRole("textbox", { name: /query/ }), { target: { value: "$" } });
  fireEvent.submit(form);
  await view.findByText("Tool could not complete. Check its inputs and try again.");
  expect(input.value).toBe("{");
  expect((await store.read(scope)).recent).toEqual([]);
  fireEvent.change(input, { target: { value: "[5]" } });
  fireEvent.submit(form);
  await waitFor(() => expect(view.container.querySelector("[data-tool-result]")).toBeTruthy());
  expect((await store.read(scope)).recent.map(item => item.id)).toEqual([tools[0].accessId]);
  expect(fetch).toHaveBeenCalledTimes(native ? 2 : 0);
});

it("runs an explicit memory tool in the same React directory used by Studio", async () => {
  setLocale("en");
  const { store, api } = createGateway(false);
  const invoke = vi.spyOn(api, "invoke");
  const view = render(<ToolCenterApp entries={[]} toolApi={api} accessStore={store}
    scope={scope} onManage={vi.fn()} onCommands={vi.fn()} onOpen={vi.fn()} />);
  fireEvent.click(await view.findByRole("button", { name: "Open tool: UTF-8 字节数" }));
  await waitFor(() => expect(view.container.querySelector("form textarea")).toBeTruthy());
  fireEvent.change(view.container.querySelector("form textarea")!, { target: { value: "书A" } });
  expect(invoke).not.toHaveBeenCalled();
  fireEvent.submit(view.container.querySelector("form")!);
  await waitFor(() => expect(invoke).toHaveBeenCalledTimes(1));
  await waitFor(() => expect(view.container.querySelector<HTMLTextAreaElement>("[data-tool-result]")?.value).toBe(JSON.stringify({ text: "4" }, null, 2)));
});

it("isolates favorites and recent entries and rejects stale calls", async () => {
  const { store, api, tools, launcher, revision } = createGateway(true);
  const id = tools[0].accessId;
  const open = vi.fn();
  await store.mutate(scope, { kind: "favoriteSet", id, enabled: true });
  expect(await launcher(open).openFavorite(id)).toBe(true);
  expect(open).toHaveBeenCalledWith({ tool: tools[0], revision });
  const filters = { offset: 0, query: "", revision };
  expect((await api.searchTools(scope.sceneId, { ...filters, view: "favorites" })).items).toEqual([tools[0]]);
  expect((await api.searchTools(scope.sceneId, { ...filters, resourceOnly: true })).total).toBe(0);
  expect((await api.searchTools(scope.sceneId, { ...filters, query: "JSONPath" })).items).toContainEqual(tools[0]);
  await expect(store.read({ ...scope, workspaceId: "other" })).rejects.toThrow("workspace_changed");
  await expect(api.searchTools(scope.sceneId, { ...filters, accessRevision: 0 })).rejects.toThrow("access_changed");
  expect((await createGateway(true).store.read(scope)).favorites).toEqual([]);
  const fetcher = vi.fn();
  vi.stubGlobal("fetch", fetcher);
  await expect(api.invoke(scope.sceneId, scope.workspaceId, tools[0].pluginId, tools[0].capabilityId,
    { text: "[]", query: "$" }, { catalogRevision: "stale" })).rejects.toThrow("catalog_changed");
  expect(fetcher).not.toHaveBeenCalled();
  const detail = await api.loadTool(scope.sceneId, { ...tools[0], revision });
  expect(detail.permissions).toEqual([expect.objectContaining({ name: "pi.tools.register", granted: false })]);
});
