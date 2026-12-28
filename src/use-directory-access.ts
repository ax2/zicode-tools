import { useEffect, useMemo } from "react";
import { useToolAccess, type ToolAccessScope, type ToolAccessStore } from "@zicode/studio-sdk/tools";

// The launcher and directory are separate React roots. Each directory reads its
// own store on external changes. Its own mutation already returns a snapshot.
export function useDirectoryAccess(store?: ToolAccessStore, scope?: ToolAccessScope) {
  const access = useToolAccess(store, scope);
  const local = useMemo(() => ({ writing: false, store, scope }), [store, scope]);
  useEffect(() => {
    const { store, scope } = local;
    if (!store || !scope) return;
    const refresh = (event: Event) => {
      const owner = (event as CustomEvent<ToolAccessScope>).detail;
      if (owner && (owner.sceneId !== scope.sceneId || owner.workspaceId !== scope.workspaceId)) return;
      if (!local.writing) access.retry();
    };
    window.addEventListener("zicode:tool-access-changed", refresh);
    return () => window.removeEventListener("zicode:tool-access-changed", refresh);
  }, [local, access.retry]);

  const mutate: typeof access.mutate = (...args) => {
    if (local.writing) return Promise.resolve(undefined);
    local.writing = true;
    const done = () => { local.writing = false; };
    // Return the original promise so keyboard focus can move before React
    // removes a stale favorite's button from the DOM.
    const result = access.mutate(...args);
    void result.then(done, done);
    return result;
  };
  return { ...access, mutate };
}
