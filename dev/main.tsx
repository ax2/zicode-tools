import { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { emptyAccess, getLocale, setLocale } from "@zicode/studio-sdk/tools";
import { ToolCenterApp } from "../src/ToolCenterApp";
import { ToolLauncher } from "../src/ToolLauncher";
import type { ToolOpenRequest } from "../src/manual-tools";
import { createGateway, scope } from "./gateway";
import "../tool-center.css";
import "./style.css";

const native = import.meta.env.MODE === "native";
const gateway = createGateway(native, () => window.dispatchEvent(new Event("tools:access")));
const chinese = getLocale() === "zh-CN";
const label = (zh: string, en: string) => chinese ? zh : en;

function App() {
  const [requested, request] = useState<ToolOpenRequest>();
  const [panel, show] = useState<"search" | "info" | null>(null);
  const [state, update] = useState(emptyAccess);
  const modal = useRef<HTMLDialogElement>(null);
  const launcher = useMemo(() => gateway.launcher(next => { request(next); show(null); }), []);
  useEffect(() => {
    const refresh = () => { void gateway.store.read(scope).then(update); };
    refresh();
    window.addEventListener("tools:access", refresh);
    return () => window.removeEventListener("tools:access", refresh);
  }, []);
  useEffect(() => {
    if (panel) modal.current?.showModal();
    else if (modal.current?.open) modal.current.close();
  }, [panel]);
  const favorites = state.favorites.flatMap(id => {
    const tool = gateway.tools.find(entry => entry.accessId === id);
    return tool ? [{ id, title: tool.title, sourceLabel: tool.applicationName }] : [];
  });

  return <>
    <div className="dev-bar">
      <strong>ZiCode Studio</strong>
      <span>{native ? "ZiDevTools Compare 0.1.1 · WASI" : label("内存样例", "Memory samples")}</span>
      <span>{label("仅本次调试会话", "Temporary workspace")}</span>
      <button className="ui-button" onClick={() => {
        if (confirm(label("切换语言会清空本次调试内容，继续吗？", "Reload and clear this session to change language?"))) {
          setLocale(chinese ? "en" : "zh-CN");
          location.reload();
        }
      }}>{chinese ? "English" : "简体中文"}</button>
    </div>
    <main>
      <ToolCenterApp entries={[]} scope={scope} toolApi={gateway.api} accessStore={gateway.store}
        requestedTool={requested} onOpen={entry => { void entry.action?.(); }}
        onManage={() => show("info")} onCommands={() => show("search")} />
    </main>
    <dialog ref={modal} className="dev-dialog" aria-labelledby="dev-dialog-title" onClose={() => show(null)}>
      <div className="dev-heading"><h2 id="dev-dialog-title">{panel === "search"
        ? label("快捷工具", "Quick tools") : label("当前调试插件", "Active test plugin")}</h2>
        <button className="ui-button" onClick={() => show(null)}>{label("关闭", "Close")}</button></div>
      {panel === "search" ? <ToolLauncher api={launcher} favorites={favorites} loadingFavorites={false}
        errorFavorites={false} dismiss={() => show(null)} /> : <>
        <p>{gateway.revision}</p>
        <p>{label("这里只显示独立调试样例。刷新页面会清空收藏、输入和最近使用记录。插件安装和权限管理请使用 Studio。", "Samples only. Reloading clears favorites, inputs and recent tools. Install and authorize plugins in Studio.")}</p>
        <ul>{gateway.tools.map(tool => <li key={tool.toolId}>{tool.title}</li>)}</ul>
      </>}
    </dialog>
  </>;
}
createRoot(document.getElementById("root")!).render(<App />);
