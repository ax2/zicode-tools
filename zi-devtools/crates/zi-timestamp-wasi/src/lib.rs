//! Shared timestamp conversion with an explicit offline IANA zone, never ambient host settings.
use serde::Deserialize;
use serde_json::{Value, json};
pub const PLUGIN_ID: &str = "com.zicode.devtools.timestamp";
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
    input: Input,
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Input {
    value: String,
    time_zone: String,
}
fn failure(code: &str, message: &str) -> Value {
    json!({"contractVersion":"1.0.0-rc.1","ok":false,"data":null,"error":{"code":code,"message":message}})
}
fn handle(bytes: &[u8]) -> Value {
    if bytes.len() > REQUEST_LIMIT {
        return failure("INPUT_TOO_LARGE", "请求超过48KiB");
    }
    let Ok(request) = serde_json::from_slice::<Request>(bytes) else {
        return failure("INVALID_INPUT", "输入结构无效，请明确填写值和IANA时区");
    };
    let RequiredNull = request.command_id;
    if request.plugin_id != PLUGIN_ID || request.scene_id.is_empty() || request.scene_id.len() > 128
    {
        return failure("INVALID_INPUT", "调用目标无效");
    }
    if request.input.value.len() > 128 || request.input.time_zone.len() > 128 {
        return failure("INVALID_INPUT", "值和时区分别最多128 UTF-8字节");
    }
    let Ok(zone) = request.input.time_zone.trim().parse::<chrono_tz::Tz>() else {
        return failure(
            "INVALID_INPUT",
            "时区需为有效IANA名称，例如Asia/Shanghai、UTC或America/New_York",
        );
    };
    let result = match request.capability_id.as_str() {
        "devtools.timestamp.to_local" => zi_timestamp_core::to_local(&request.input.value, &zone),
        "devtools.timestamp.to_unix" => zi_timestamp_core::to_unix(&request.input.value, &zone),
        _ => return failure("UNSUPPORTED_OPERATION", "能力无效"),
    };
    match result {
        Ok(text) => {
            json!({"contractVersion":"1.0.0-rc.1","ok":true,"data":{"text":text},"error":null})
        }
        Err(error) => failure("INVALID_INPUT", &error.to_string()),
    }
}
pub fn execute_request(bytes: &[u8]) -> Vec<u8> {
    serde_json::to_vec(&handle(bytes)).expect("fixed JSON types")
}
#[cfg(test)]
mod tests {
    use super::*;
    fn request(cap: &str, input: Value) -> Value {
        json!({"pluginId":PLUGIN_ID,"sceneId":"programming","capabilityId":cap,"commandId":null,"input":input})
    }
    fn invoke(cap: &str, input: Value) -> Value {
        serde_json::from_slice(&execute_request(
            &serde_json::to_vec(&request(cap, input)).unwrap(),
        ))
        .unwrap()
    }
    #[test]
    fn explicit_zone_preserves_native_text_contract() {
        assert_eq!(
            invoke(
                "devtools.timestamp.to_local",
                json!({"value":"0","timeZone":"Asia/Shanghai"})
            )["data"]["text"],
            "1970-01-01 08:00:00 +08:00"
        );
        assert_eq!(
            invoke(
                "devtools.timestamp.to_unix",
                json!({"value":"1970-01-01 08:00:00","timeZone":"Asia/Shanghai"})
            )["data"]["text"],
            "0"
        );
        assert_eq!(
            invoke(
                "devtools.timestamp.to_unix",
                json!({"value":"2026-11-01 01:30:00","timeZone":"America/New_York"})
            )["ok"],
            false
        );
    }
    #[test]
    fn strict_envelope_and_timezone_errors_never_echo_inputs() {
        for input in [
            json!({"value":"0"}),
            json!({"value":"0","timeZone":"private-path"}),
            json!({"value":"0","timeZone":"UTC","path":"private"}),
        ] {
            let result = invoke("devtools.timestamp.to_local", input);
            assert_eq!(result["ok"], false);
            assert!(!result.to_string().contains("private"));
        }
        let duplicate=br#"{"pluginId":"com.zicode.devtools.timestamp","sceneId":"p","capabilityId":"devtools.timestamp.to_local","commandId":null,"input":{"value":"0","value":"1","timeZone":"UTC"}}"#;
        assert_eq!(
            serde_json::from_slice::<Value>(&execute_request(duplicate)).unwrap()["ok"],
            false
        );
        let mut value = request(
            "devtools.timestamp.to_local",
            json!({"value":"0","timeZone":"UTC"}),
        );
        value["pluginId"] = json!("wrong");
        assert_eq!(
            serde_json::from_slice::<Value>(&execute_request(&serde_json::to_vec(&value).unwrap()))
                .unwrap()["ok"],
            false
        );
        assert!(execute_request(&vec![b' '; REQUEST_LIMIT + 1]).len() < 1024);
    }
}
