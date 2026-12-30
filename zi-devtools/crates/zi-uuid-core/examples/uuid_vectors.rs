//! Deterministic conformance adapter only. Never packaged as the UUID generator.
use std::io::{Read, Write};
fn main() {
    let mut input = Vec::new();
    std::io::stdin()
        .take(49153)
        .read_to_end(&mut input)
        .unwrap();
    let request: serde_json::Value = serde_json::from_slice(&input).unwrap();
    let bytes: [u8; 16] = serde_json::from_value(request["input"]["bytes"].clone()).unwrap();
    let output = serde_json::json!({"contractVersion":"1.0.0-rc.1","ok":true,"data":{"text":zi_uuid_core::from_random_bytes(bytes)},"error":null});
    std::io::stdout()
        .write_all(&serde_json::to_vec(&output).unwrap())
        .unwrap();
}
