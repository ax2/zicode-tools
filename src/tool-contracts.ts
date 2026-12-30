import { getLocale } from "@zicode/studio-sdk/tools";
import { prepareToolInput, type PreparedToolInput, type ToolField } from "./manual-tool-fields";
import type { ManualTool, ToolDetail } from "./manual-tools";
import { parseToolJson, type ToolInputValue } from "./tool-json-input";

const message = (en: string, zh: string) => getLocale() === "zh-CN" ? zh : en;

// Source catalog versions can span several independently versioned packages.
// Never use a source ID or a display title to infer a wire contract.
export function toolContract(tool: ManualTool, detail: ToolDetail | null | undefined) {
  if (!detail || tool.runtime !== "wasi" || tool.pluginId !== detail.pluginId ||
      tool.version !== detail.version || tool.capabilityId !== detail.capability.id) return;
  const { pluginId, capabilityId, version } = tool;
  if (pluginId === "com.zicode.devtools.json-object" && version === "0.1.1") {
    if (capabilityId === "devtools.json.object.inspect") return "inspect";
    if (capabilityId === "devtools.json.object.receive") return "receiver";
  }
  if (version !== "0.2.0") return;
  if (pluginId === "com.zicode.devtools.time-zone" && capabilityId === "devtools.time-zone.convert") return "zones-array";
  if (pluginId === "com.zicode.devtools.timezone" && capabilityId === "devtools.timezone.convert") return "zones-lines";
  if (pluginId === "com.zicode.devtools.regex-replace" && capabilityId === "devtools.regex.replace.resources" &&
      detail.capability.executionProfile === "resource.wasi.regex.review.v1") return "regex-review";
}

type Contract = ReturnType<typeof toolContract>;
export function contractHint(contract: Contract) {
  if (contract === "receiver") return message("Confirm a transfer from a JSON object result to use this receiver.",
    "请从 JSON 对象结果发起接力并确认，再使用此接收器。");
  if (contract === "zones-array" || contract === "zones-lines") return message(
    "Enter 1–8 time zones as a JSON array or one per line. For a repeated local time, choose earlier or later.",
    "输入 1 至 8 个时区，可用 JSON 数组或每行一个。遇到重复时刻，请选择较早或较晚。");
  if (contract === "inspect") return message("Enter a JSON object up to 8 KiB with at most 128 root fields.", "请输入不超过 8 KiB、根字段不超过 128 个的 JSON 对象。");
  if (contract === "regex-review") return message(
    "Share the input text (up to 2 MiB) first, then the replacement template (up to 64 KiB). Limit 1,000 matches.",
    "先共享原文（最多 2 MiB），再共享替换模板（最多 64 KiB）。最多匹配 1000 条。");
}

export function objectError(value: ToolInputValue) {
  if (!value || Array.isArray(value) || typeof value !== "object") return "Enter a JSON object.";
  if (Object.keys(value).length > 128) return message("Use at most 128 root fields.", "根对象最多包含 128 个字段。");
  // Check nesting before serializing. The Worker also counts the request envelope.
  const pending = [{ value: value as ToolInputValue, level: 1 }];
  while (pending.length) {
    const item = pending.pop()!;
    if (item.value === null || typeof item.value !== "object") continue;
    if (item.level > 62) return message("The JSON object is nested too deeply for this tool.", "JSON 对象嵌套层数超过此工具的限制。");
    for (const child of Object.values(item.value)) pending.push({ value: child, level: item.level + 1 });
  }
  if (new TextEncoder().encode(JSON.stringify(value)).length > 8192) return message("The JSON object exceeds 8 KiB.", "JSON 对象超过 8 KiB。");
}

export function prepareContractInput(contract: Contract, fields: ToolField[], values: Record<string, string>): PreparedToolInput {
  if (contract === "zones-array" || contract === "zones-lines") {
    const raw = values.targetZones?.trim() ?? "";
    if (raw.length > 32768) return { field: "targetZones", error: "Text length does not match this field's limits." };
    const parsed = raw.startsWith("[") ? parseToolJson(raw, "array") : { value: raw.split(/\r\n?|\n/).map(s => s.trim()) };
    if ("error" in parsed) return { field: "targetZones", error: parsed.error };
    const zones = parsed.value;
    if (!Array.isArray(zones) || zones.length < 1 || zones.length > 8 ||
        zones.some(z => typeof z !== "string" || !z || /\s/.test(z)) || new Set(zones).size !== zones.length) {
      return { field: "targetZones", error: message("Enter 1–8 distinct time zone names.", "请输入 1 至 8 个不同的时区名称。") };
    }
    // Only normalize a copy for the exact operation. Keep the user's draft and choice intact.
    values = { ...values, targetZones: contract === "zones-array" ? JSON.stringify(zones) : zones.join("\n") };
  }
  const prepared = prepareToolInput(fields, values);
  if ("error" in prepared) return prepared;
  if (contract === "inspect") {
    const error = objectError(prepared.input.value);
    if (error) return { field: "value", error };
  }
  const pattern = prepared.input.pattern;
  if (contract === "regex-review" && typeof pattern === "string" && new TextEncoder().encode(pattern).length > 4096) {
    return { field: "pattern", error: message("Pattern exceeds 4096 UTF-8 bytes.", "正则表达式不能超过 4096 个 UTF-8 字节。") };
  }
  return prepared;
}

// The array-based package returns a successful lookup even when it did not convert a time.
export function unresolvedTime(contract: Contract, result: unknown) {
  if (contract !== "zones-array" || !result || typeof result !== "object" || !("data" in result)) return;
  const data = result.data;
  if (!data || typeof data !== "object" || !("status" in data) || !("rows" in data) ||
      !Array.isArray(data.rows) || data.rows.length !== 0) return;
  if (data.status === "ambiguous") return message("Choose earlier or later for this repeated time.", "此时刻出现两次，请明确选择较早或较晚。");
  if (data.status === "nonexistent") return message("This local time does not exist. Choose a valid time.", "此本地时刻不存在，请选择有效时间。");
}
