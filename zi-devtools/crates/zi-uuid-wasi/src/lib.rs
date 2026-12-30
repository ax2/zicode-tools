//! Empty-input UUID generation. No caller-provided seed or entropy is accepted.
use serde::Deserialize;
use serde_json::{Map, Value, json};
pub const REQUEST_LIMIT: usize = 48 * 1024;
struct RequiredNull;
impl<'de> Deserialize<'de> for RequiredNull {
    fn deserialize<D: serde::Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        if Value::deserialize(d)?.is_null() {
            Ok(Self)
        } else {
            Err(serde::de::Error::custom("null required"))
        }
    }
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Request {
    plugin_id: String,
    scene_id: String,
    capability_id: String,
    command_id: RequiredNull,
    input: Map<String, Value>,
}
fn failure(code: &str, message: &str) -> Value {
    json!({"contractVersion":"1.0.0-rc.1","ok":false,"data":null,"error":{"code":code,"message":message}})
}
fn handle(bytes: &[u8], generate: impl FnOnce() -> Result<String, ()>) -> Value {
    if bytes.len() > REQUEST_LIMIT {
        return failure("INPUT_TOO_LARGE", "请求超过48KiB");
    }
    let Ok(request) = serde_json::from_slice::<Request>(bytes) else {
        return failure("INVALID_INPUT", "输入结构无效");
    };
    let RequiredNull = request.command_id;
    if request.plugin_id != "com.zicode.devtools.uuid"
        || request.scene_id.is_empty()
        || request.scene_id.len() > 128
    {
        return failure("INVALID_INPUT", "调用目标无效");
    }
    if request.capability_id != "devtools.uuid.generate" {
        return failure("UNSUPPORTED_OPERATION", "能力无效");
    }
    if !request.input.is_empty() {
        return failure("INVALID_INPUT", "UUID生成无需输入，不接受种子或其他参数");
    }
    match generate() {
        Ok(text) => {
            json!({"contractVersion":"1.0.0-rc.1","ok":true,"data":{"text":text},"error":null})
        }
        Err(()) => failure("INTERNAL_ERROR", "安全随机源不可用，未生成UUID"),
    }
}
pub fn execute_request(bytes: &[u8]) -> Vec<u8> {
    serde_json::to_vec(&handle(bytes, || zi_uuid_core::generate().map_err(|_| ())))
        .expect("fixed JSON types")
}
#[cfg(test)]
mod tests {
    use super::*;
    fn request(input: Value) -> Value {
        json!({"pluginId":"com.zicode.devtools.uuid","sceneId":"programming","capabilityId":"devtools.uuid.generate","commandId":null,"input":input})
    }
    #[test]
    fn empty_input_generates_and_failure_is_explicit() {
        let bytes = serde_json::to_vec(&request(json!({}))).unwrap();
        let value = handle(&bytes, || Ok(zi_uuid_core::from_random_bytes([0; 16])));
        assert_eq!(
            value["data"]["text"],
            "00000000-0000-4000-8000-000000000000"
        );
        let failed = handle(&bytes, || Err(()));
        assert_eq!(failed["ok"], false);
        assert_eq!(failed["data"], Value::Null);
        assert_eq!(failed["error"]["code"], "INTERNAL_ERROR");
    }
    #[test]
    fn strict_input_is_rejected_before_entropy() {
        for input in [
            json!({"seed":42}),
            json!({"count":1}),
            json!([]),
            Value::Null,
            json!("private"),
        ] {
            let bytes = serde_json::to_vec(&request(input)).unwrap();
            let result = handle(&bytes, || panic!("invalid input must not request entropy"));
            assert_eq!(result["ok"], false);
            assert!(!result.to_string().contains("private"));
        }
    }
    #[test]
    fn strict_envelope_and_request_limit() {
        let mut value = request(json!({}));
        value["commandId"] = json!("private");
        assert_eq!(
            handle(&serde_json::to_vec(&value).unwrap(), || panic!())["ok"],
            false
        );
        let duplicate=br#"{"pluginId":"com.zicode.devtools.uuid","sceneId":"p","sceneId":"q","capabilityId":"devtools.uuid.generate","commandId":null,"input":{}}"#;
        assert_eq!(handle(duplicate, || panic!())["ok"], false);
        assert_eq!(
            handle(&vec![b' '; REQUEST_LIMIT + 1], || panic!())["error"]["code"],
            "INPUT_TOO_LARGE"
        );
    }
}
