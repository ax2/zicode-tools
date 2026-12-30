//! Independent deterministic Cron preview adapter. No clock, scheduler, file or network access.
use serde::Deserialize;
use serde_json::{Value, json};
pub const PLUGIN_ID: &str = "com.zicode.devtools.cron";
pub const CAPABILITY_ID: &str = "devtools.cron.preview";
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
#[serde(deny_unknown_fields)]
struct Input {
    expression: String,
    reference: String,
}
fn failure(code: &str, message: &str) -> Value {
    json!({"contractVersion":"1.0.0-rc.1","ok":false,"data":null,"error":{"code":code,"message":message}})
}
fn handle(bytes: &[u8]) -> Value {
    if bytes.len() > REQUEST_LIMIT {
        return failure("INPUT_TOO_LARGE", "请求超过48KiB");
    }
    let Ok(request) = serde_json::from_slice::<Request>(bytes) else {
        return failure(
            "INVALID_INPUT",
            "输入结构无效，请明确填写五字段表达式和带时区的参考时间",
        );
    };
    let RequiredNull = request.command_id;
    if request.plugin_id != PLUGIN_ID || request.scene_id.is_empty() || request.scene_id.len() > 128
    {
        return failure("INVALID_INPUT", "调用目标无效");
    }
    if request.capability_id != CAPABILITY_ID {
        return failure("UNSUPPORTED_OPERATION", "能力无效");
    }
    match zi_cron_core::preview(&request.input.expression, &request.input.reference) {
        Ok(text) => {
            json!({"contractVersion":"1.0.0-rc.1","ok":true,"data":{"text":text},"error":null})
        }
        Err(error) => failure("INVALID_INPUT", &error.to_string()),
    }
}
pub fn execute_request(bytes: &[u8]) -> Vec<u8> {
    let bytes = serde_json::to_vec(&handle(bytes)).expect("fixed JSON types");
    if bytes.len() > REQUEST_LIMIT {
        serde_json::to_vec(&failure("RESULT_TOO_LARGE", "结果超过48KiB")).unwrap()
    } else {
        bytes
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn request(input: Value) -> Value {
        json!({"pluginId":PLUGIN_ID,"sceneId":"programming","capabilityId":CAPABILITY_ID,"commandId":null,"input":input})
    }
    #[test]
    fn strict_wire_and_explicit_time() {
        for input in [
            json!({"expression":"* * * * *"}),
            json!({"expression":"* * * * *","reference":""}),
            json!({"expression":"* * * * *","reference":"2026-01-01","path":"private"}),
        ] {
            let response: Value = serde_json::from_slice(&execute_request(
                &serde_json::to_vec(&request(input)).unwrap(),
            ))
            .unwrap();
            assert_eq!(response["ok"], false);
        }
        let bytes = br#"{"pluginId":"com.zicode.devtools.cron","sceneId":"p","capabilityId":"devtools.cron.preview","commandId":null,"input":{"expression":"* * * * *","expression":"0 0 * * *","reference":"2026-01-01T00:00:00Z"}}"#;
        assert_eq!(
            serde_json::from_slice::<Value>(&execute_request(bytes)).unwrap()["ok"],
            false
        );
        let mut wrong =
            request(json!({"expression":"* * * * *","reference":"2026-01-01T00:00:00Z"}));
        wrong["pluginId"] = json!("wrong");
        assert_eq!(
            serde_json::from_slice::<Value>(&execute_request(&serde_json::to_vec(&wrong).unwrap()))
                .unwrap()["ok"],
            false
        );
    }
    #[test]
    fn response_preserves_native_report() {
        let response: Value = serde_json::from_slice(&execute_request(
            &serde_json::to_vec(&request(
                json!({"expression":"*/15 9-10 * * 1-5","reference":"2026-09-25T10:45:00+08:00"}),
            ))
            .unwrap(),
        ))
        .unwrap();
        let report: Value =
            serde_json::from_str(response["data"]["text"].as_str().unwrap()).unwrap();
        assert_eq!(report["next"][0], "2026-09-28T09:00:00+08:00");
        assert_eq!(report["next"].as_array().unwrap().len(), 10);
        assert!(execute_request(&vec![b' '; REQUEST_LIMIT + 1]).len() < 1024);
    }
}
