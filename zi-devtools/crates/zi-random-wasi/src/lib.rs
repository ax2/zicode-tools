//! Explicit parameter mapping; u64 seed is decimal text to avoid JavaScript rounding.
use serde::Deserialize;
use serde_json::{Value, json};
pub const REQUEST_LIMIT: usize = 48 * 1024;
pub const RESULT_LIMIT: usize = 128 * 1024;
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
    #[serde(deserialize_with = "object_input")]
    input: Input,
}
fn object_input<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Input, D::Error> {
    struct ObjectInput;
    impl<'de> serde::de::Visitor<'de> for ObjectInput {
        type Value = Input;
        fn expecting(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
            f.write_str("an input object")
        }
        fn visit_map<A: serde::de::MapAccess<'de>>(self, map: A) -> Result<Input, A::Error> {
            Input::deserialize(serde::de::value::MapAccessDeserializer::new(map))
        }
    }
    d.deserialize_map(ObjectInput)
}
#[derive(Deserialize)]
#[serde(default, deny_unknown_fields)]
struct Input {
    length: usize,
    count: usize,
    alphabet: String,
    seed: String,
}
impl Default for Input {
    fn default() -> Self {
        let s = zi_random_core::Settings::default();
        Self {
            length: s.length,
            count: s.count,
            alphabet: s.alphabet,
            seed: s.seed.to_string(),
        }
    }
}
fn failure(code: &str, message: &str) -> Value {
    json!({"contractVersion":"1.0.0-rc.1","ok":false,"data":null,"error":{"code":code,"message":message}})
}
fn handle(bytes: &[u8]) -> Value {
    if bytes.len() > REQUEST_LIMIT {
        return failure("INPUT_TOO_LARGE", "请求超过48KiB");
    }
    if bytes.iter().find(|b| !b.is_ascii_whitespace()) != Some(&b'{') {
        return failure("INVALID_INPUT", "调用信封需为对象");
    }
    let Ok(r) = serde_json::from_slice::<Request>(bytes) else {
        return failure(
            "INVALID_INPUT",
            "输入结构无效，请使用整数长度/数量和十进制文本种子",
        );
    };
    let RequiredNull = r.command_id;
    if r.plugin_id != "com.zicode.devtools.random"
        || r.scene_id.is_empty()
        || r.scene_id.len() > 128
    {
        return failure("INVALID_INPUT", "调用目标无效");
    }
    let seeded = match r.capability_id.as_str() {
        "devtools.random.secure" => false,
        "devtools.random.seeded" => true,
        _ => return failure("UNSUPPORTED_OPERATION", "能力无效"),
    };
    if r.input.alphabet.len() > 32768 || r.input.seed.len() > 20 {
        return failure("INVALID_INPUT", "字符集或种子超过输入字节限制");
    }
    if r.input.seed.is_empty() || !r.input.seed.bytes().all(|b| b.is_ascii_digit()) {
        return failure(
            "INVALID_INPUT",
            "种子需为0至18446744073709551615的十进制文本",
        );
    }
    let Ok(seed) = r.input.seed.parse::<u64>() else {
        return failure(
            "INVALID_INPUT",
            "种子需为0至18446744073709551615的十进制文本",
        );
    };
    let settings = zi_random_core::Settings {
        length: r.input.length,
        count: r.input.count,
        alphabet: r.input.alphabet,
        seed,
    };
    match zi_random_core::generate(&settings, seeded) {
        Ok(text) => {
            json!({"contractVersion":"1.0.0-rc.1","ok":true,"data":{"text":text},"error":null})
        }
        Err(zi_random_core::Error::EntropyUnavailable) => {
            failure("INTERNAL_ERROR", "安全随机源不可用，未生成结果")
        }
        Err(error) => failure("INVALID_INPUT", &error.to_string()),
    }
}
pub fn execute_request(bytes: &[u8]) -> Vec<u8> {
    let value = handle(bytes);
    let bytes = serde_json::to_vec(&value).expect("fixed JSON types");
    if bytes.len() > RESULT_LIMIT {
        serde_json::to_vec(&failure("INPUT_TOO_LARGE", "结果超过声明的128KiB预算")).unwrap()
    } else {
        bytes
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn invoke(input: Value) -> Value {
        let request = json!({"pluginId":"com.zicode.devtools.random","sceneId":"programming","capabilityId":"devtools.random.seeded","commandId":null,"input":input});
        serde_json::from_slice(&execute_request(&serde_json::to_vec(&request).unwrap())).unwrap()
    }
    #[test]
    fn maximum_u64_seed_is_text_and_defaults_are_optional() {
        let result =
            invoke(json!({"seed":"18446744073709551615","length":2,"count":1,"alphabet":"ab"}));
        assert_eq!(result["ok"], true);
        assert_eq!(invoke(json!({}))["ok"], true);
    }
    #[test]
    fn strict_and_invalid_inputs() {
        for input in [
            json!({"seed":42}),
            json!({"seed":"18446744073709551616"}),
            json!({"seed":"-1"}),
            json!({"seed":null}),
            json!({"alphabet":null}),
            json!({"length":257}),
            json!({"length":0}),
            json!({"alphabet":"a"}),
            json!({"private":"not-echoed"}),
            json!([]),
            json!([24, 5, "ab", "42"]),
        ] {
            let result = invoke(input);
            assert_eq!(result["ok"], false);
            assert!(!result.to_string().contains("not-echoed"))
        }
    }
    #[test]
    fn request_is_an_object_and_duplicate_fields_are_rejected() {
        for request in [
            br#"["com.zicode.devtools.random","programming","devtools.random.seeded",null,{}]"#.as_slice(),
            br#"{"pluginId":"com.zicode.devtools.random","sceneId":"programming","capabilityId":"devtools.random.seeded","commandId":null,"input":{"seed":"1","seed":"2"}}"#,
        ] {
            let result: Value = serde_json::from_slice(&execute_request(request)).unwrap();
            assert_eq!(result["ok"], false);
            assert_eq!(result["error"]["code"], "INVALID_INPUT");
        }
    }
    #[test]
    fn largest_unicode_output_fits_negotiated_result_budget() {
        let result = invoke(
            json!({"length":256,"count":100,"alphabet":(0x1f600..0x1f700).map(|v|char::from_u32(v).unwrap()).collect::<String>(),"seed":"18446744073709551615"}),
        );
        assert_eq!(result["ok"], true);
        assert!(serde_json::to_vec(&result).unwrap().len() > 49152);
        assert!(serde_json::to_vec(&result).unwrap().len() < RESULT_LIMIT);
    }
}
