import { loadStudioSettings, addStudioSettingsButton } from "../sdk/standalone-settings";
import { useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import { getLocale, setLocale } from "@zicode/studio-sdk/tools";
import { mountToolCenter } from "../src/ToolCenterApp";
import { mountQuickTools } from "../src/ToolLauncher";
import { mountStandalone } from "./standalone";
import "./style.css";
import "../tool-center.css";

const studio = await loadStudioSettings();
if (studio.locale) setLocale(studio.locale);
const native = import.meta.env.MODE === "native";
const themes = ["night", "midnight", "dawn", "clean", "terracotta", "sage"];
const html = document.documentElement;
html.dataset.theme = studio.theme ?? (matchMedia("(prefers-color-scheme: dark)").matches ? "night" : "clean");

type Notice = "translation" | "plugins";
function Controls({ notice }: { notice?: Notice }) {
  const chinese = getLocale() === "zh-CN";
  const label = (zh: string, en: string) => chinese ? zh : en;
  const modal = useRef<HTMLDialogElement>(null);
  useEffect(() => { if (notice) modal.current?.showModal(); }, [notice]);
  return <>
    <span className="dev-sample">{native ? label("Compare 0.1.1 样例 · WASI", "Compare 0.1.1 sample · WASI") : label("内存样例", "Memory samples")}</span>
    <span>{label("临时工作区", "Temporary workspace")}</span>
    <select className="ui-select" aria-label={label("主题", "Theme")} defaultValue={html.dataset.theme}
      onChange={event => { html.dataset.theme = event.target.value; }}>
      {themes.map((theme, i) => <option key={theme} value={theme}>{chinese
        ? ["深色", "午夜", "黎明", "浅色", "陶土", "鼠尾草"][i] : theme}</option>)}
    </select>
    <button className="ui-button" onClick={() => {
      setLocale(chinese ? "en" : "zh-CN");
      renderControls();
      app.refresh();
    }}>{chinese ? "English" : "简体中文"}</button>
    <dialog ref={modal} onClose={() => renderControls()} className="dev-dialog" aria-labelledby="dev-dialog-title">
      <h2 id="dev-dialog-title">{notice === "translation" ? label("翻译", "Translate") : label("当前调试插件", "Active test plugin")}</h2>
      {notice === "translation"
        ? <p>{label("独立样例未连接翻译服务，请在 Studio 中使用翻译。", "Translation is available in Studio. This sample has no translation service.")}</p>
        : <>
          <p>{app.gateway.revision}</p>
          <p>{label("仅供独立调试。刷新会清空本次收藏、最近使用和输入。安装、授权、原生文件操作和托盘请在 Studio 中使用。", "Samples only. Reloading clears favorites, recent tools and inputs. Install and authorize plugins, use native files and access the tray in Studio.")}</p>
          <ul>{app.gateway.tools.map(tool => <li key={tool.toolId}>{tool.title}</li>)}</ul>
        </>}
      <button className="ui-button" onClick={() => modal.current?.close()}>{label("关闭", "Close")}</button>
    </dialog>
  </>;
}

const controls = createRoot(document.getElementById("dev-controls")!);
function renderControls(notice?: Notice) {
  html.lang = getLocale();
  controls.render(<Controls notice={notice} />);
}
const app = mountStandalone({ mountToolCenter, mountQuickTools },
  document.getElementById("root")!, document.getElementById("quick-tools-anchor")!,
  native, renderControls);
renderControls();
const removeSettings = addStudioSettingsButton(document.querySelector(".dev-bar")!);
import.meta.hot?.dispose(() => { removeSettings(); app.destroy(); controls.unmount(); });
