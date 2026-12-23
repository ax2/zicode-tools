import { useEffect, useRef } from "react";
import { createResourceCallRecords, type ToolAccessScope } from "@zicode/studio-sdk/tools";
import type { ManualToolApi } from "./manual-tools";
import type { ResourceTargetProvider } from "./ResourceToolRunner";

export function ResourceCallRecords({ api, scope, getTarget }: {
  api: ManualToolApi; scope: ToolAccessScope; getTarget?: ResourceTargetProvider;
}) {
  const host = useRef<HTMLDivElement>(null);
  const sceneId = scope.sceneId, workspaceId = scope.workspaceId;
  const signature = JSON.stringify(getTarget?.());
  useEffect(() => {
    if (!host.current || !api.resourceCalls || !api.reconcileResourceCall || !getTarget) return;
    const currentTarget = () => JSON.stringify(getTarget()) === signature ? getTarget() : null;
    const panel = createResourceCallRecords({ container: host.current, gateway: api, getTarget: currentTarget, scope: { sceneId, workspaceId } });
    return () => panel.destroy();
  }, [api, sceneId, workspaceId, getTarget, signature]);
  return <div ref={host} />;
}
