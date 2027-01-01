import { toolDirectoryDisplay } from "@zicode/studio-sdk/tools";
import { showStudioSettings } from "../sdk/standalone-settings";
import type { mountToolCenter } from "../src";
import type { mountQuickTools } from "../src/QuickToolLinks";
import { createGateway, scope } from "./gateway";

type ToolMounts = { mountToolCenter: typeof mountToolCenter; mountQuickTools: typeof mountQuickTools };

export function mountStandalone({ mountToolCenter, mountQuickTools }: ToolMounts,
  container: HTMLElement, anchor: HTMLElement, native: boolean,
  show: (kind: "plugins" | "translation") => void) {
  const events = new AbortController();
  const { signal } = events;
  const gateway = createGateway(native, () => {
    if (!signal.aborted) window.dispatchEvent(new CustomEvent("zicode:tool-access-changed", { detail: scope }));
  });
  const props = {
    entries: [], scope, toolApi: gateway.api, accessStore: gateway.store,
    models: { openSettings: showStudioSettings },
    onManage: () => show("plugins"),
    onCommands: () => quick.open(),
    onError: (error: unknown) => console.error(error),
  };
  const center = mountToolCenter(container, props);
  const launcher = gateway.launcher(({ tool, revision }) => {
    if (!signal.aborted) center.openTool(tool, revision);
  });
  let request = 0;
  async function publish() {
    const current = ++request;
    const state = await gateway.store.read(scope).catch(() => null);
    if (signal.aborted || current !== request) return;
    const items = state?.favorites.flatMap(id => {
      const tool = gateway.tools.find(entry => entry.accessId === id);
      if (!tool) return [];
      const { title, sourceLabel, sourceId } = toolDirectoryDisplay(tool);
      return [{ id, title, sourceLabel, sourceId }];
    }).slice(0, 8) ?? [];
    window.dispatchEvent(new CustomEvent("zicode:quick-tools-changed", {
      detail: { items, error: !state, loading: false },
    }));
  }
  for (const event of ["zicode:quick-tools-request", "zicode:quick-tools-retry", "zicode:tool-access-changed"]) {
    window.addEventListener(event, publish, { signal });
  }
  window.addEventListener("zicode:open-translation", () => show("translation"), { signal });
  const quick = mountQuickTools(anchor, launcher);
  return {
    gateway,
    refresh() { center.update(props); quick.refresh(); },
    destroy() { events.abort(); quick.destroy(); center.destroy(); },
  };
}
