import { t } from "@zicode/studio-sdk/tools";
import { prepareToolInput, type PreparedToolInput, type ToolField } from "./manual-tool-fields";
import type { ManualTool, ToolDetail } from "./manual-tools";
import { parseToolJson, type ToolInputValue } from "./tool-json-input";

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
  if (contract === "receiver") return t("Confirm a transfer from a JSON object result to use this receiver.");
  if (contract === "zones-array" || contract === "zones-lines")
    return t("Enter 1–8 time zones as a JSON array or one per line. For a repeated local time, choose earlier or later.");
  if (contract === "inspect") return t("Enter a JSON object up to 8 KiB with at most 128 root fields.");
  if (contract === "regex-review")
    return t("Share the input text (up to 2 MiB) first, then the replacement template (up to 64 KiB). Limit 1,000 matches.");
}

export function objectError(value: ToolInputValue) {
  if (!value || Array.isArray(value) || typeof value !== "object") return "Enter a JSON object.";
  if (Object.keys(value).length > 128) return t("Use at most 128 root fields.");
  // Check nesting before serializing. The Worker also counts the request envelope.
  const pending = [{ value: value as ToolInputValue, level: 1 }];
  while (pending.length) {
    const item = pending.pop()!;
    if (item.value === null || typeof item.value !== "object") continue;
    if (item.level > 62) return t("The JSON object is nested too deeply for this tool.");
    for (const child of Object.values(item.value)) pending.push({ value: child, level: item.level + 1 });
  }
  if (new TextEncoder().encode(JSON.stringify(value)).length > 8192) return t("The JSON object exceeds 8 KiB.");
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
      return { field: "targetZones", error: t("Enter 1–8 distinct time zone names.") };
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
    return { field: "pattern", error: t("Pattern exceeds 4096 UTF-8 bytes.") };
  }
  return prepared;
}

// The array-based package returns a successful lookup even when it did not convert a time.
export function unresolvedTime(contract: Contract, result: unknown) {
  if (contract !== "zones-array" || !result || typeof result !== "object" || !("data" in result)) return;
  const data = result.data;
  if (!data || typeof data !== "object" || !("status" in data) || !("rows" in data) ||
      !Array.isArray(data.rows) || data.rows.length !== 0) return;
  if (data.status === "ambiguous") return t("Choose earlier or later for this repeated time.");
  if (data.status === "nonexistent") return t("This local time does not exist. Choose a valid time.");
}
