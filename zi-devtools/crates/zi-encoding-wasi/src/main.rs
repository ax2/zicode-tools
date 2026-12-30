#[cfg(target_arch = "wasm32")]
mod guest;
#[cfg(target_arch = "wasm32")]
mod guest_io {
    #[link(wasm_import_module = "zicode_resource_input_draft1")]
    unsafe extern "C" {
        #[link_name = "size"]
        pub fn resource_size(index: i32) -> i64;
        #[link_name = "read"]
        pub fn resource_read(index: i32, offset: i64, destination: i32, length: i32) -> i32;
    }
    #[link(wasm_import_module = "zicode_resource_output_draft1")]
    unsafe extern "C" {
        #[link_name = "create"]
        pub fn output_create(mime_index: i32, length: i64) -> i32;
        #[link_name = "write"]
        pub fn output_write(index: i32, source: i32, length: i32) -> i32;
        #[link_name = "finish"]
        pub fn output_finish(index: i32) -> i32;
    }
}
#[cfg(target_arch = "wasm32")]
fn main() {
    guest::run();
}

// Native fixture adapter only; this binary is never included in the Studio package.
#[cfg(not(target_arch = "wasm32"))]
fn main() {
    use base64::{Engine, engine::general_purpose::STANDARD};
    use serde::Deserialize;
    use std::io::{Read, Write};
    use zi_encoding_wasi::{MAX_INSPECT_BYTES, error_value, failure, operation, process};
    const REQUEST_LIMIT: usize = (MAX_INSPECT_BYTES + 1).div_ceil(3) * 4 + 4096;
    #[derive(Deserialize)]
    #[serde(rename_all = "camelCase", deny_unknown_fields)]
    struct Fixture {
        capability_id: String,
        input: serde_json::Value,
        bytes_base64: String,
    }
    let run = || {
        let mut bytes = Vec::new();
        std::io::stdin()
            .take((REQUEST_LIMIT + 1) as u64)
            .read_to_end(&mut bytes)
            .map_err(|_| failure("INVALID_REQUEST"))?;
        if bytes.len() > REQUEST_LIMIT {
            return Err(failure("INVALID_REQUEST"));
        }
        let request: Fixture =
            serde_json::from_slice(&bytes).map_err(|_| failure("INVALID_REQUEST"))?;
        let bytes = STANDARD
            .decode(request.bytes_base64)
            .map_err(|_| failure("INVALID_REQUEST"))?;
        let outcome = process(&bytes, operation(&request.capability_id, request.input)?)?;
        Ok(
            serde_json::json!({"report":outcome.report,"outputBase64":outcome.output.map(|output|STANDARD.encode(output))}),
        )
    };
    let result = run().unwrap_or_else(error_value);
    std::io::stdout()
        .write_all(&serde_json::to_vec(&result).unwrap())
        .unwrap();
}
