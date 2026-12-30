use serde::Deserialize;
use std::io::Read;
#[cfg(not(target_arch = "wasm32"))]
use zi_regex_replace_wasi::preview;
use zi_regex_replace_wasi::{Failure, Operation, execute as execute_plan};
#[cfg(target_arch = "wasm32")]
use zi_regex_replace_wasi::{TEMPLATE_LIMIT, TEXT_LIMIT};

fn failure(error: Failure) -> serde_json::Value {
    serde_json::json!({"ok":false,"error":{"code":error.code,"message":error.message}})
}
fn first_match() -> usize {
    1
}
fn main() {
    let mut request = Vec::new();
    let limit = if cfg!(target_arch = "wasm32") {
        256 * 1024
    } else {
        13 * 1024 * 1024
    };
    let result = if std::io::stdin()
        .take(limit + 1)
        .read_to_end(&mut request)
        .is_err()
        || request.len() as u64 > limit
    {
        failure(Failure {
            code: "INVALID_INPUT",
            message: "调用结构无效或超出大小限制",
        })
    } else if request.iter().find(|b| !b.is_ascii_whitespace()) != Some(&b'{') {
        failure(invalid())
    } else {
        execute(&request).unwrap_or_else(failure)
    };
    if serde_json::to_writer(std::io::stdout(), &result).is_err() {
        std::process::exit(1)
    }
}

#[cfg(not(target_arch = "wasm32"))]
fn execute(bytes: &[u8]) -> Result<serde_json::Value, Failure> {
    #[derive(Deserialize)]
    #[serde(rename_all = "camelCase", deny_unknown_fields)]
    struct NativeInput {
        pattern: String,
        text: String,
        replacement: String,
        #[serde(default, deserialize_with = "explicit_operation")]
        mode: Option<Operation>,
        #[serde(default = "first_match")]
        match_index: usize,
        #[serde(default)]
        group_index: usize,
    }
    fn explicit_operation<'de, D: serde::Deserializer<'de>>(
        d: D,
    ) -> Result<Option<Operation>, D::Error> {
        Operation::deserialize(d).map(Some)
    }
    let input: NativeInput = serde_json::from_slice(bytes).map_err(|_| invalid())?;
    if let Some(mode) = input.mode {
        let plan = execute_plan(
            mode,
            &input.pattern,
            input.text.as_bytes(),
            input.replacement.as_bytes(),
            input.match_index,
            input.group_index,
        )?;
        let outputs = plan
            .outputs
            .into_iter()
            .map(String::from_utf8)
            .collect::<Result<Vec<_>, _>>()
            .map_err(|_| invalid())?;
        return Ok(serde_json::json!({"ok":true,"result":plan.result,"outputs":outputs}));
    }
    let value = preview(
        &input.pattern,
        input.text.as_bytes(),
        input.replacement.as_bytes(),
    )?;
    Ok(serde_json::json!({"ok":true,"matches":value.matches,"output":value.output}))
}
fn invalid() -> Failure {
    Failure {
        code: "INVALID_INPUT",
        message: "调用结构或资源描述无效",
    }
}

#[cfg(target_arch = "wasm32")]
mod resource {
    use super::*;
    #[link(wasm_import_module = "zicode_resource_input_draft1")]
    unsafe extern "C" {
        #[link_name = "size"]
        fn size(index: i32) -> i64;
        #[link_name = "read"]
        fn read(index: i32, offset: i64, destination: i32, length: i32) -> i32;
    }
    #[link(wasm_import_module = "zicode_resource_output_draft1")]
    unsafe extern "C" {
        #[link_name = "create"]
        fn create(mime: i32, length: i64) -> i32;
        #[link_name = "write"]
        fn write(index: i32, source: i32, length: i32) -> i32;
        #[link_name = "finish"]
        fn finish(index: i32) -> i32;
    }
    #[derive(Deserialize)]
    #[serde(rename_all = "camelCase", deny_unknown_fields)]
    struct Envelope {
        plugin_id: String,
        scene_id: String,
        capability_id: Option<String>,
        command_id: Option<String>,
        #[serde(deserialize_with = "object_parameters")]
        input: Parameters,
        resource_input_profile: String,
        resource_output_profile: String,
        resources: Vec<Descriptor>,
    }
    #[derive(Deserialize)]
    #[serde(rename_all = "camelCase", deny_unknown_fields)]
    struct Parameters {
        pattern: String,
        #[serde(default)]
        mode: Operation,
        #[serde(default = "first_match")]
        match_index: usize,
        #[serde(default)]
        group_index: usize,
    }
    fn object_parameters<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Parameters, D::Error> {
        struct ObjectParameters;
        impl<'de> serde::de::Visitor<'de> for ObjectParameters {
            type Value = Parameters;
            fn expecting(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
                f.write_str("an input object")
            }
            fn visit_map<A: serde::de::MapAccess<'de>>(
                self,
                map: A,
            ) -> Result<Parameters, A::Error> {
                Parameters::deserialize(serde::de::value::MapAccessDeserializer::new(map))
            }
        }
        d.deserialize_map(ObjectParameters)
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
    fn material(index: usize, descriptor: &Descriptor, maximum: usize) -> Result<Vec<u8>, Failure> {
        if descriptor.index != index
            || descriptor.resource_id.is_empty()
            || descriptor.content_version.len() != 64
            || descriptor.mime_type != "text/plain"
            || unsafe { size(index as i32) } != descriptor.byte_length as i64
        {
            return Err(invalid());
        }
        if descriptor.byte_length > maximum {
            return Err(Failure {
                code: "INPUT_TOO_LARGE",
                message: "输入资源超过该角色的大小限制",
            });
        }
        let mut bytes = vec![0u8; descriptor.byte_length];
        let mut at = 0;
        while at < bytes.len() {
            let n = (bytes.len() - at).min(65536);
            let read = unsafe {
                read(
                    index as i32,
                    at as i64,
                    bytes[at..].as_mut_ptr() as usize as i32,
                    n as i32,
                )
            };
            if read <= 0 || read as usize > n {
                return Err(invalid());
            }
            at += read as usize;
        }
        Ok(bytes)
    }
    pub(super) fn execute(bytes: &[u8]) -> Result<serde_json::Value, Failure> {
        let e: Envelope = serde_json::from_slice(bytes).map_err(|_| invalid())?;
        if e.plugin_id != "com.zicode.devtools.regex-replace"
            || e.scene_id.is_empty()
            || e.scene_id.len() > 128
            || e.capability_id.as_deref() != Some("devtools.regex.replace.resources")
            || e.command_id.is_some()
            || e.resource_input_profile != "resource.wasi.input.draft2"
            || e.resource_output_profile != "resource.wasi.output.draft1"
            || e.resources.len() != 2
        {
            return Err(invalid());
        }
        let source = material(0, &e.resources[0], TEXT_LIMIT)?;
        let replacement = material(1, &e.resources[1], TEMPLATE_LIMIT)?;
        let plan = execute_plan(
            e.input.mode,
            &e.input.pattern,
            &source,
            &replacement,
            e.input.match_index,
            e.input.group_index,
        )?;
        for (index, bytes) in plan.outputs.iter().enumerate() {
            let output = unsafe { create(4, bytes.len() as i64) };
            if output != index as i32 {
                return Err(invalid());
            }
            for chunk in bytes.chunks(65536) {
                if unsafe { write(output, chunk.as_ptr() as usize as i32, chunk.len() as i32) }
                    != chunk.len() as i32
                {
                    return Err(invalid());
                }
            }
            if unsafe { finish(output) } != 0 {
                return Err(invalid());
            }
        }
        Ok(plan.result)
    }
}
#[cfg(target_arch = "wasm32")]
fn execute(bytes: &[u8]) -> Result<serde_json::Value, Failure> {
    resource::execute(bytes)
}
