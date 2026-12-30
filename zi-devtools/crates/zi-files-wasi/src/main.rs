use std::io::{Read, Write};
use zi_files_core::FileHasher;
#[cfg(target_arch = "wasm32")]
use zi_files_wasi::PLUGIN;
use zi_files_wasi::{CAPABILITY, MAX_BYTES, MAX_FILES, Options, error, report};

#[cfg(target_arch = "wasm32")]
#[link(wasm_import_module = "zicode_resource_input_draft1")]
unsafe extern "C" {
    #[link_name = "size"]
    fn resource_size(index: i32) -> i64;
    #[link_name = "read"]
    fn resource_read(index: i32, offset: i64, destination: i32, length: i32) -> i32;
}

#[cfg(target_arch = "wasm32")]
fn execute() -> Result<serde_json::Value, &'static str> {
    use serde::Deserialize;
    #[derive(Deserialize)]
    #[serde(rename_all = "camelCase", deny_unknown_fields)]
    struct Request {
        plugin_id: String,
        scene_id: String,
        capability_id: String,
        command_id: serde_json::Value,
        input: serde_json::Value,
        resource_input_profile: String,
        resource_output_profile: String,
        resources: Vec<Resource>,
    }
    #[derive(Deserialize)]
    #[serde(rename_all = "camelCase", deny_unknown_fields)]
    struct Resource {
        index: usize,
        resource_id: String,
        content_version: String,
        mime_type: String,
        byte_length: u64,
    }
    let mut request = Vec::new();
    std::io::stdin()
        .take(256 * 1024 + 1)
        .read_to_end(&mut request)
        .map_err(|_| "INVALID_REQUEST")?;
    if request.len() > 256 * 1024 {
        return Err("INVALID_REQUEST");
    }
    let request: Request = serde_json::from_slice(&request).map_err(|_| "INVALID_REQUEST")?;
    let (max_files, max_bytes) = match request.resource_input_profile.as_str() {
        "resource.wasi.input.draft2" => (MAX_FILES, MAX_BYTES as u64),
        "resource.wasi.input.stream.draft1" => (64, u64::MAX),
        _ => return Err("INVALID_REQUEST"),
    };
    if request.plugin_id != PLUGIN
        || request.scene_id.is_empty()
        || request.capability_id != CAPABILITY
        || !request.command_id.is_null()
        || request.resource_output_profile != "resource.wasi.output.draft1"
        || request.resources.is_empty()
        || request.resources.len() > max_files
    {
        return Err("INVALID_REQUEST");
    }
    let options = Options::parse(request.input)?;
    let mut total = 0u64;
    let mut results = Vec::with_capacity(request.resources.len());
    let mut buffer = [0u8; 65536];
    for (index, resource) in request.resources.iter().enumerate() {
        total = total
            .checked_add(resource.byte_length)
            .ok_or("INPUT_TOO_LARGE")?;
        if total > max_bytes
            || resource.index != index
            || resource.resource_id.is_empty()
            || resource.mime_type.is_empty()
            || resource.content_version.len() != 64
            || !resource
                .content_version
                .bytes()
                .all(|b| b.is_ascii_hexdigit())
            || unsafe { resource_size(index as i32) } != resource.byte_length as i64
        {
            return Err("INVALID_REQUEST");
        }
        let mut hash = FileHasher::default();
        let mut offset = 0;
        while offset < resource.byte_length {
            let length = (buffer.len() as u64).min(resource.byte_length - offset) as usize;
            let read = unsafe {
                resource_read(
                    index as i32,
                    offset as i64,
                    buffer.as_mut_ptr() as usize as i32,
                    length as i32,
                )
            };
            if read <= 0 || read as usize > length {
                return Err("RESOURCE_READ_FAILED");
            }
            hash.update(&buffer[..read as usize]);
            offset += read as u64;
        }
        results.push(options.result(index, offset, hash.finish()));
    }
    Ok(report(results))
}

#[cfg(not(target_arch = "wasm32"))]
fn execute() -> Result<serde_json::Value, &'static str> {
    use base64::{Engine, engine::general_purpose::STANDARD};
    use serde::Deserialize;
    #[derive(Deserialize)]
    #[serde(rename_all = "camelCase", deny_unknown_fields)]
    struct Fixture {
        capability_id: String,
        input: serde_json::Value,
        files_base64: Vec<String>,
    }
    let mut request = Vec::new();
    std::io::stdin()
        .take(2 * 1024 * 1024 + 1)
        .read_to_end(&mut request)
        .map_err(|_| "INVALID_REQUEST")?;
    if request.len() > 2 * 1024 * 1024 {
        return Err("INVALID_REQUEST");
    }
    let request: Fixture = serde_json::from_slice(&request).map_err(|_| "INVALID_REQUEST")?;
    if request.capability_id != CAPABILITY
        || request.files_base64.is_empty()
        || request.files_base64.len() > MAX_FILES
    {
        return Err("INVALID_REQUEST");
    }
    let options = Options::parse(request.input)?;
    let mut total = 0usize;
    let mut results = Vec::new();
    for (index, file) in request.files_base64.iter().enumerate() {
        let bytes = STANDARD.decode(file).map_err(|_| "INVALID_REQUEST")?;
        total = total.checked_add(bytes.len()).ok_or("INPUT_TOO_LARGE")?;
        if total > MAX_BYTES {
            return Err("INPUT_TOO_LARGE");
        }
        let mut hash = FileHasher::default();
        for chunk in bytes.chunks(65536) {
            hash.update(chunk);
        }
        results.push(options.result(index, bytes.len() as u64, hash.finish()));
    }
    Ok(report(results))
}

fn main() {
    let result = execute().unwrap_or_else(error);
    if std::io::stdout()
        .write_all(&serde_json::to_vec(&result).expect("bounded result"))
        .is_err()
    {
        std::process::exit(1);
    }
}
