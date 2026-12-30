use crate::guest_io::*;
use serde::Deserialize;
use serde_json::Value;
use std::io::{Read, Write};
use zi_encoding_wasi::{Failure, PLUGIN_ID, error_value, failure, operation, process};
const REQUEST_LIMIT: usize = 256 * 1024;
const CHUNK: usize = 64 * 1024;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Envelope {
    plugin_id: String,
    scene_id: String,
    capability_id: String,
    command_id: Value,
    input: Value,
    resource_input_profile: String,
    resource_output_profile: String,
    resources: Vec<Descriptor>,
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
fn execute() -> Result<Value, Failure> {
    let mut request = Vec::new();
    std::io::stdin()
        .take((REQUEST_LIMIT + 1) as u64)
        .read_to_end(&mut request)
        .map_err(|_| failure("INVALID_REQUEST"))?;
    if request.len() > REQUEST_LIMIT {
        return Err(failure("INVALID_REQUEST"));
    }
    let envelope: Envelope =
        serde_json::from_slice(&request).map_err(|_| failure("INVALID_REQUEST"))?;
    if envelope.plugin_id != PLUGIN_ID
        || envelope.scene_id.is_empty()
        || !envelope.command_id.is_null()
        || envelope.resource_input_profile != "resource.wasi.input.draft2"
        || envelope.resource_output_profile != "resource.wasi.output.draft1"
        || envelope.resources.len() != 1
    {
        return Err(failure("INVALID_REQUEST"));
    }
    let operation = operation(&envelope.capability_id, envelope.input)?;
    let resource = &envelope.resources[0];
    if resource.index != 0
        || resource.resource_id.is_empty()
        || resource.content_version.len() != 64
        || !resource
            .content_version
            .bytes()
            .all(|b| b.is_ascii_hexdigit())
        || !matches!(
            resource.mime_type.as_str(),
            "text/plain" | "application/octet-stream" | "text/csv"
        )
    {
        return Err(failure("INVALID_REQUEST"));
    }
    operation.validate_length(resource.byte_length)?;
    if unsafe { resource_size(0) } != resource.byte_length as i64 {
        return Err(failure("RESOURCE_READ_FAILED"));
    }
    let mut bytes = vec![0u8; resource.byte_length];
    let mut offset = 0;
    while offset < bytes.len() {
        let length = CHUNK.min(bytes.len() - offset);
        let read = unsafe {
            resource_read(
                0,
                offset as i64,
                bytes[offset..].as_mut_ptr() as usize as i32,
                length as i32,
            )
        };
        if read <= 0 || read as usize > length {
            return Err(failure("RESOURCE_READ_FAILED"));
        }
        offset += read as usize;
    }
    let outcome = process(&bytes, operation)?;
    if let Some(output) = outcome.output {
        // The Host admits encoded text only for the explicit multi-target profile.
        let mime = if outcome.report["targetEncoding"] == "utf8" {
            4
        } else {
            27
        };
        let index = unsafe { output_create(mime, output.len() as i64) };
        if index != 0 {
            return Err(failure("OUTPUT_FAILED"));
        }
        for chunk in output.chunks(CHUNK) {
            if unsafe { output_write(index, chunk.as_ptr() as usize as i32, chunk.len() as i32) }
                != chunk.len() as i32
            {
                return Err(failure("OUTPUT_FAILED"));
            }
        }
        if unsafe { output_finish(index) } != 0 {
            return Err(failure("OUTPUT_FAILED"));
        }
    }
    Ok(outcome.report)
}
pub fn run() {
    let result = execute().unwrap_or_else(error_value);
    if std::io::stdout()
        .write_all(&serde_json::to_vec(&result).expect("bounded result"))
        .is_err()
    {
        std::process::exit(1);
    }
}
