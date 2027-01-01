import { emptyAccess, matchesSearchQuery, type ToolAccessStore } from "@zicode/studio-sdk/tools";
import type { ManualTool, ManualToolApi, ToolDetail, ToolOpenRequest } from "../src/manual-tools";
import type { ToolLauncherApi } from "../src/ToolLauncher";
import compare from "../tests/fixtures/devtools-compare-precise/compare-0.1.1-candidate-01/plugin.json";

export const scope = { sceneId: "programming", workspaceId: "standalone" };
const invalidInput = () => ({ result: { ok: false, error: { code: "INVALID_INPUT" } } });
const scratch = {
  id: "com.example.scratch", displayName: "临时工作区", publisher: "sandbox", version: "1.0.0",
  contributes: { capabilities: ["JSON 格式化", "UTF-8 字节数"].map((title, i) => ({
    id: i ? "demo.size" : "demo.json", title, directory: { categoryId: "data", aliases: [] },
    inputSchema: { type: "object", properties: { text: { type: "string", title: "Text", maxLength: 8192 } },
      required: ["text"], additionalProperties: false },
  })) },
};

export function createGateway(native: boolean, changed: () => void = () => {}) {
  const plugin = native ? compare : scratch;
  const revision = plugin.id + "@" + plugin.version;
  const capabilities = plugin.contributes.capabilities;
  const tools = capabilities.map((capability): ManualTool => {
    const toolId = JSON.stringify([plugin.id, capability.id]);
    return { toolId, accessId: "manual.tool:" + toolId,
      pluginId: plugin.id, applicationName: plugin.displayName, publisher: plugin.publisher, version: plugin.version,
      capabilityId: capability.id, title: capability.title, categoryId: capability.directory.categoryId,
      enabled: true, availability: "available", runtime: native ? "wasi" : "javascript" };
  });
  const state = emptyAccess();
  const checkScope = (s: typeof scope) => {
    if (s.sceneId !== scope.sceneId || s.workspaceId !== scope.workspaceId) throw Error("workspace_changed");
  };
  const store: ToolAccessStore = {
    async read(s) { checkScope(s); return structuredClone(state); },
    async mutate(s, action) {
      checkScope(s);
      if ("revision" in action && action.revision != null && action.revision !== state.revision)
        throw Error("access_changed");
      const favorites = state.favorites;
      switch (action.kind) {
        case "favoriteSet":
          if (!tools.some(tool => tool.accessId === action.id)) throw Error("catalog_changed");
          state.favorites = favorites.filter(id => id !== action.id);
          if (action.enabled) state.favorites.push(action.id);
          break;
        case "favoriteSwap": {
          const a = favorites.indexOf(action.id), b = favorites.indexOf(action.neighborId);
          if (a < 0 || b < 0 || Math.abs(a - b) !== 1) throw Error("access_changed");
          [favorites[a], favorites[b]] = [favorites[b], favorites[a]];
          break;
        }
        case "favoriteRemoveUnavailable": state.favorites = favorites.filter(id => id !== action.id); break;
        case "recentClear": state.recent = []; break;
        case "recentRecord":
        case "recentRemove":
          state.recent = state.recent.filter(row => row.id !== action.id);
          if (action.kind === "recentRecord") state.recent.unshift({ id: action.id, usedAt: Date.now() });
      }
      state.revision++;
      if (action.kind.startsWith("favorite")) changed();
      return structuredClone(state);
    },
  };
  const capabilityFor = (pluginId: string, id: string, current: string) => {
    const capability = capabilities.find(c => c.id === id);
    if (!capability || plugin.id !== pluginId || revision !== current) throw Error("catalog_changed");
    return capability;
  };
  const api: ManualToolApi = {
    async searchTools(scene, options, signal) {
      signal?.throwIfAborted();
      checkScope({ sceneId: scene, workspaceId: options.workspaceId ?? scope.workspaceId });
      if (options.revision && options.revision !== revision) throw Error("catalog_changed");
      if (options.accessRevision != null && options.accessRevision !== state.revision) throw Error("access_changed");
      const ids = options.view === "recent" ? state.recent.map(row => row.id)
        : options.view === "favorites" ? state.favorites : tools.map(tool => tool.accessId);
      const list = tools.filter((tool, i) => ids.includes(tool.accessId) &&
        (!options.pluginId || options.pluginId === tool.pluginId) &&
        (!options.categoryId || tool.categoryId === options.categoryId) &&
        (!options.availability || options.availability === "available") && options.sourceKind !== "builtIn" &&
        !options.resourceOnly && !options.directoryOnly && !options.fileName && !options.selectedFileCount &&
        matchesSearchQuery(options.query, [tool.title, tool.applicationName, tool.capabilityId, ...capabilities[i].directory.aliases])
      ).sort((a, b) => ids.indexOf(a.accessId) - ids.indexOf(b.accessId));
      return { revision, items: list.slice(options.offset, options.offset + 40), total: list.length,
        nextOffset: options.offset + 40 < list.length ? options.offset + 40 : null, accessRevision: state.revision,
        sources: [{ pluginId: plugin.id, title: plugin.displayName, enabled: true, count: tools.length, publisher: plugin.publisher }],
        categories: [{ id: "data", count: tools.length }] };
    },
    async loadTool(scene, command): Promise<ToolDetail> {
      checkScope({ ...scope, sceneId: scene });
      const capability = capabilityFor(command.pluginId, command.capabilityId, command.revision);
      return { revision, enabled: true, pluginId: plugin.id, version: plugin.version, capability,
        permissions: native ? compare.permissions.optional.map(permission => ({ ...permission, required: false, granted: false })) : [] };
    },
    async invoke(sceneId, workspaceId, pluginId, id, input, options) {
      checkScope({ sceneId, workspaceId });
      capabilityFor(pluginId, id, options.catalogRevision);
      if (!native) {
        if (typeof input.text !== "string") throw Error("Expected text");
        if (id === "demo.size") return { result: { text: String(new TextEncoder().encode(input.text).length) } };
        try { return { result: { text: JSON.stringify(JSON.parse(input.text), null, 2) } }; }
        catch (error) {
          if (error instanceof SyntaxError) return invalidInput();
          throw error;
        }
      }
      const response = await fetch("/__studio/compare", { method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ capabilityId: id, input }) });
      // A rejected input can be corrected in place. Reloading would discard this temporary workspace.
      if (response.status === 422 && (await response.json())?.error === "INVALID_INPUT") return invalidInput();
      if (!response.ok) throw Error("Compare rejected the request (" + response.status + ")");
      return response.json();
    },
  };
  function launcher(open: (request: ToolOpenRequest) => void): ToolLauncherApi {
    return {
      applications: () => [],
      async search(view, query, cursor, signal) {
        const page = await api.searchTools(scope.sceneId, { ...cursor, query, view }, signal);
        return { page, scope, generation: 1, favoriteIds: state.favorites.slice(), recentIds: state.recent.map(x => x.id) };
      },
      async open(item, result) {
        if (item.kind === "view-operation" || result.page.revision !== revision) throw Error("catalog_changed");
        open({ tool: item, revision });
      },
      async openFavorite(id) {
        const tool = tools.find(t => t.accessId === id);
        if (!tool || !state.favorites.includes(id)) return false;
        open({ tool, revision }); return true;
      },
      async openApplication() { return false; },
      async setFavorite(id, enabled) { await store.mutate(scope, { kind: "favoriteSet", id, enabled }); },
    };
  }
  return { tools, revision, api, store, launcher };
}
