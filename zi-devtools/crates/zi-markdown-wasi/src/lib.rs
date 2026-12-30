//! Shared native/WASI adapter for the complete bounded Markdown rendering operation.
use anyhow::{Result, ensure};
use serde::Deserialize;
use serde_json::{Value, json};
pub const PLUGIN_ID: &str = "com.zicode.devtools.markdown";
pub const CAPABILITY: &str = "devtools.markdown.render";
pub const EXECUTION_PROFILE: &str = "resource.wasi.markdown.v1";
pub const OUTPUT_PROFILE: &str = "resource.wasi.output.draft1";
pub const TOOL_VERSION: &str = "1.0.2";
#[derive(Clone, Copy, Default, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum SourceMode {
    #[default]
    File,
    Draft,
}
#[derive(Default, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Options {
    #[serde(default)]
    pub source_mode: SourceMode,
}
pub struct Response {
    pub result: Value,
    pub html: Vec<u8>,
}
pub fn process(capability: &str, options: &Options, bytes: &[u8], _mime: &str) -> Result<Response> {
    ensure!(capability == CAPABILITY, "invalid Markdown operation");
    ensure!(
        bytes.len() <= zi_markdown_core::MAX_MARKDOWN_BYTES,
        "Markdown input budget exceeded"
    );
    let text = std::str::from_utf8(bytes)?;
    let text = match options.source_mode {
        SourceMode::File => text.strip_prefix('\u{feff}').unwrap_or(text),
        SourceMode::Draft => text,
    };
    let rendered = zi_markdown_core::render(text)?;
    let result = json!({"ok":true,"inputBytes":bytes.len(),"utf8Bytes":text.len(),"htmlBytes":rendered.html.len(),
        "eventCount":rendered.event_count,"mimeType":"text/html","sourceUnchanged":true,"sourceToolVersion":TOOL_VERSION});
    Ok(Response {
        result,
        html: rendered.html.into_bytes(),
    })
}
pub fn public_failure() -> Value {
    json!({"ok":false,"error":{"code":"MARKDOWN_FAILED","message":"Markdown处理失败。请提供2MiB以内的UTF-8文本；最多20万个结构事件，HTML输出最多16MiB。"}})
}
#[cfg(test)]
mod tests;
