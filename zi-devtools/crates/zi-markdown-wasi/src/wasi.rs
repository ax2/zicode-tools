use anyhow::{Context, Result, ensure};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::io::{Read, Write};
use zi_markdown_wasi::{
    CAPABILITY, OUTPUT_PROFILE, Options, PLUGIN_ID, Response, process, public_failure,
};
#[link(wasm_import_module = "zicode_resource_input_draft1")]
unsafe extern "C" {
    #[link_name = "size"]
    fn resource_size(index: i32) -> i64;
    #[link_name = "read"]
    fn resource_read(index: i32, offset: i64, destination: i32, length: i32) -> i32;
}
#[link(wasm_import_module = "zicode_resource_output_draft1")]
unsafe extern "C" {
    #[link_name = "create"]
    fn output_create(mime: i32, length: i64) -> i32;
    #[link_name = "write"]
    fn output_write(index: i32, source: i32, length: i32) -> i32;
    #[link_name = "finish"]
    fn output_finish(index: i32) -> i32;
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Descriptor {
    index: usize,
    resource_id: String,
    content_version: String,
    mime_type: String,
    byte_length: usize,
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Envelope {
    plugin_id: String,
    scene_id: String,
    capability_id: Option<String>,
    command_id: Option<String>,
    input: Options,
    resource_input_profile: String,
    resource_output_profile: String,
    resources: Vec<Descriptor>,
}
fn request() -> Result<Response> {
    let mut bytes = Vec::new();
    std::io::stdin()
        .take(256 * 1024 + 1)
        .read_to_end(&mut bytes)?;
    ensure!(
        bytes.len() <= 256 * 1024,
        "Markdown request budget exceeded"
    );
    let envelope: Envelope = serde_json::from_slice(&bytes)?;
    ensure!(
        envelope.plugin_id == PLUGIN_ID
            && !envelope.scene_id.is_empty()
            && envelope.command_id.is_none()
            && envelope.capability_id.as_deref() == Some(CAPABILITY),
        "invalid Markdown target"
    );
    ensure!(
        envelope.resource_input_profile == "resource.wasi.input.draft2"
            && envelope.resource_output_profile == OUTPUT_PROFILE,
        "invalid Markdown profile"
    );
    ensure!(envelope.resources.len() == 1, "Markdown needs one input");
    let resource = &envelope.resources[0];
    ensure!(
        resource.index == 0
            && !resource.resource_id.is_empty()
            && resource.content_version.len() == 64
            && resource.byte_length <= zi_markdown_core::MAX_MARKDOWN_BYTES,
        "invalid Markdown descriptor"
    );
    ensure!(
        unsafe { resource_size(0) } == resource.byte_length as i64,
        "Markdown size mismatch"
    );
    let mut input = Vec::new();
    input.try_reserve_exact(resource.byte_length)?;
    let mut buffer = [0u8; 65536];
    while input.len() < resource.byte_length {
        let wanted = (resource.byte_length - input.len()).min(buffer.len());
        let read = unsafe {
            resource_read(
                0,
                input.len() as i64,
                buffer.as_mut_ptr() as usize as i32,
                wanted as i32,
            )
        };
        ensure!(
            read > 0 && read as usize <= wanted,
            "Markdown resource read failed"
        );
        input.extend_from_slice(&buffer[..read as usize]);
    }
    ensure!(
        format!("{:x}", Sha256::digest(&input)) == resource.content_version,
        "Markdown digest mismatch"
    );
    let result = process(
        envelope
            .capability_id
            .as_deref()
            .context("missing Markdown capability")?,
        &envelope.input,
        &input,
        &resource.mime_type,
    )?;
    ensure!(
        unsafe { output_create(25, result.html.len() as i64) } == 0,
        "Markdown output create failed"
    );
    for chunk in result.html.chunks(65536) {
        ensure!(
            unsafe { output_write(0, chunk.as_ptr() as usize as i32, chunk.len() as i32) }
                == chunk.len() as i32,
            "Markdown output write failed"
        );
    }
    ensure!(
        unsafe { output_finish(0) } == 0,
        "Markdown output finish failed"
    );
    Ok(result)
}
pub(super) fn main() {
    let result = match request() {
        Ok(value) => value.result,
        Err(_) => public_failure(),
    };
    if serde_json::to_vec(&result)
        .ok()
        .is_none_or(|bytes| std::io::stdout().write_all(&bytes).is_err())
    {
        std::process::exit(2);
    }
}
