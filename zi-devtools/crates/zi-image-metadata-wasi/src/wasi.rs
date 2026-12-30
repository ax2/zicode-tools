use anyhow::{Context, Result, ensure};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::io::{Read, Write};
use zi_image_metadata_wasi::{
    INPUT_MAX, OUTPUT_PROFILE, Options, PLUGIN_ID, Response, process, public_failure,
};

#[link(wasm_import_module = "zicode_resource_input_draft1")]
unsafe extern "C" {
    #[link_name = "size"]
    fn resource_size(index: i32) -> i64;
    #[link_name = "read"]
    fn resource_read(index: i32, offset: i64, destination: i32, length: i32) -> i32;
}
#[link(wasm_import_module = "zicode_resource_output_draft2")]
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
    let mut request = Vec::new();
    std::io::stdin()
        .take(256 * 1024 + 1)
        .read_to_end(&mut request)?;
    ensure!(
        request.len() <= 256 * 1024,
        "metadata request budget exceeded"
    );
    let envelope: Envelope = serde_json::from_slice(&request)?;
    ensure!(
        envelope.plugin_id == PLUGIN_ID
            && !envelope.scene_id.is_empty()
            && envelope.command_id.is_none(),
        "invalid metadata target"
    );
    ensure!(
        matches!(
            envelope.resource_input_profile.as_str(),
            "resource.wasi.input.draft1" | "resource.wasi.input.draft2"
        ) && envelope.resource_output_profile == OUTPUT_PROFILE,
        "invalid metadata resource profile"
    );
    ensure!(envelope.resources.len() == 1, "metadata needs one input");
    let descriptor = &envelope.resources[0];
    ensure!(
        descriptor.index == 0
            && !descriptor.resource_id.is_empty()
            && descriptor.content_version.len() == 64,
        "invalid metadata descriptor"
    );
    ensure!(
        descriptor.byte_length > 0 && descriptor.byte_length <= INPUT_MAX,
        "metadata input budget exceeded"
    );
    ensure!(
        unsafe { resource_size(0) } == descriptor.byte_length as i64,
        "metadata input size mismatch"
    );
    let mut bytes = Vec::new();
    bytes.try_reserve_exact(descriptor.byte_length)?;
    let mut chunk = [0u8; 65536];
    while bytes.len() < descriptor.byte_length {
        let count = (descriptor.byte_length - bytes.len()).min(chunk.len());
        let read = unsafe {
            resource_read(
                0,
                bytes.len() as i64,
                chunk.as_mut_ptr() as usize as i32,
                count as i32,
            )
        };
        ensure!(
            read > 0 && (read as usize) <= count,
            "metadata input read failed"
        );
        bytes.extend_from_slice(&chunk[..read as usize]);
    }
    ensure!(
        format!("{:x}", Sha256::digest(&bytes)) == descriptor.content_version,
        "metadata input digest mismatch"
    );
    let response = process(
        envelope
            .capability_id
            .as_deref()
            .context("metadata capability absent")?,
        &envelope.input,
        &bytes,
        &descriptor.mime_type,
    )?;
    // No output buffers are created until decoding/cleaning/rechecking/report construction all succeed.
    for (index, blob) in response.resources.iter().enumerate() {
        let mime = match blob.mime {
            "image/png" => 1,
            "image/jpeg" => 2,
            "image/webp" => 3,
            _ => anyhow::bail!("invalid metadata output mime"),
        };
        let target = unsafe { output_create(mime, blob.bytes.len() as i64) };
        ensure!(target == index as i32, "metadata output create failed");
        for chunk in blob.bytes.chunks(65536) {
            ensure!(
                unsafe { output_write(target, chunk.as_ptr() as usize as i32, chunk.len() as i32) }
                    == chunk.len() as i32,
                "metadata output write failed"
            )
        }
        ensure!(
            unsafe { output_finish(target) } == 0,
            "metadata output seal failed"
        );
    }
    Ok(response)
}
pub(super) fn main() {
    let result = match request() {
        Ok(response) => response.result,
        Err(error) => public_failure(&error),
    };
    if serde_json::to_vec(&result)
        .ok()
        .is_none_or(|bytes| std::io::stdout().write_all(&bytes).is_err())
    {
        std::process::exit(2);
    }
}
