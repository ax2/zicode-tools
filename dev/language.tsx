import { getLocale, setLocale } from "@zicode/studio-sdk/tools";
import { showStudioSettings, type StandaloneSettings } from "../sdk/standalone-settings";

export function applyStartupLocale(search: string, fallback: StandaloneSettings["locale"]) {
  const params = new URLSearchParams(search);
  const locale = [params.get("lang"), params.get("locale"), fallback]
    .find(value => value === "en" || value === "zh-CN");
  if (locale) setLocale(locale);
}

export function LanguageControls({ onChange }: { onChange: () => void }) {
  const chinese = getLocale() === "zh-CN";
  return <>
    <button type="button" className="ui-button" onClick={() => {
      setLocale(chinese ? "en" : "zh-CN");
      onChange();
    }}>{chinese ? "English" : "简体中文"}</button>
    <button type="button" className="ui-button" onClick={showStudioSettings}>
      {chinese ? "Studio 设置" : "Studio settings"}
    </button>
  </>;
}
