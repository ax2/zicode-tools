//! Explicit frozen compute.v1 adapter over the existing shared comparison core.
//! Proposal normalization is internal to this package, never Host negotiation.
use serde::{Deserialize, Serialize};
use serde_json::{Value, value::RawValue};

pub const REQUEST_LIMIT: usize = 48 * 1024;
pub const PLUGIN_ID: &str = "com.zicode.devtools.compare";
pub const OPERATIONS: [&str; 5] = [
    "devtools.compare.json.path",
    "devtools.compare.json.diff.ordered",
    "devtools.compare.json.diff.unordered",
    "devtools.compare.regex.matches",
    "devtools.compare.text.diff",
];

struct RequiredNull;
impl<'de> Deserialize<'de> for RequiredNull {
    fn deserialize<D: serde::Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        if Value::deserialize(deserializer)?.is_null() {
            Ok(Self)
        } else {
            Err(serde::de::Error::custom("explicit null required"))
        }
    }
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Request<'a> {
    plugin_id: String,
    scene_id: String,
    capability_id: String,
    command_id: RequiredNull,
    #[serde(borrow)]
    input: &'a RawValue,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct InternalRequest<'a> {
    contract_version: &'static str,
    plugin_id: &'a str,
    scene_id: &'a str,
    capability_id: &'a str,
    command_id: (),
    input: &'a RawValue,
}

fn failure(code: &str) -> Value {
    serde_json::json!({"contractVersion":"1.0.0-rc.1","ok":false,"data":null,
        "error":{"code":code,"message":"无法按所选操作处理当前输入"}})
}

fn handle(bytes: &[u8]) -> Value {
    if bytes.len() > REQUEST_LIMIT {
        return failure("INPUT_TOO_LARGE");
    }
    let Ok(request) = serde_json::from_slice::<Request<'_>>(bytes) else {
        return failure("INVALID_INPUT");
    };
    let RequiredNull = request.command_id;
    if request.plugin_id != PLUGIN_ID || request.scene_id.is_empty() || request.scene_id.len() > 128
    {
        return failure("INVALID_INPUT");
    }
    if !OPERATIONS.contains(&request.capability_id.as_str()) {
        return failure("UNSUPPORTED_OPERATION");
    }
    let internal = InternalRequest {
        contract_version: zi_compare_wasi::CONTRACT_VERSION,
        plugin_id: &request.plugin_id,
        scene_id: &request.scene_id,
        capability_id: &request.capability_id,
        command_id: (),
        input: request.input,
    };
    let normalized = serde_json::to_vec(&internal).expect("bounded raw JSON serializes");
    let mut result: Value = serde_json::from_slice(&zi_compare_wasi::execute_request(&normalized))
        .expect("shared Rust adapter produces valid JSON");
    result["contractVersion"] = Value::String("1.0.0-rc.1".into());
    result
}

pub fn execute_request(bytes: &[u8]) -> Vec<u8> {
    let bytes = serde_json::to_vec(&handle(bytes)).expect("result JSON serializes");
    if bytes.len() > REQUEST_LIMIT {
        serde_json::to_vec(&failure("INPUT_TOO_LARGE")).expect("fixed error serializes")
    } else {
        bytes
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn request(capability: &str, input: Value) -> Value {
        serde_json::json!({"pluginId":PLUGIN_ID,"sceneId":"programming",
            "capabilityId":capability,"commandId":null,"input":input})
    }
    fn invoke(value: &Value) -> Value {
        serde_json::from_slice(&execute_request(&serde_json::to_vec(value).unwrap())).unwrap()
    }
    #[test]
    fn frozen_request_runs_all_five_shared_algorithms() {
        for (capability, input) in [
            (
                OPERATIONS[0],
                serde_json::json!({"text":"{\"items\":[1,2]}","query":"$.items[*]"}),
            ),
            (
                OPERATIONS[1],
                serde_json::json!({"left":"[1,2]","right":"[2,1]"}),
            ),
            (
                OPERATIONS[2],
                serde_json::json!({"left":"[1,2]","right":"[2,1]"}),
            ),
            (
                OPERATIONS[3],
                serde_json::json!({"text":"a1 中2","pattern":"\\d+"}),
            ),
            (
                OPERATIONS[4],
                serde_json::json!({"left":"a\nb\n","right":"a\nc\n"}),
            ),
        ] {
            let result = invoke(&request(capability, input));
            assert_eq!(result["ok"], true, "{capability}: {result}");
            assert_eq!(result["contractVersion"], "1.0.0-rc.1");
            assert!(result["data"]["text"].is_string());
        }
    }
    #[test]
    fn rejects_missing_null_duplicate_keys_wrong_identity_and_proposal_wire() {
        let original = request(OPERATIONS[0], serde_json::json!({"text":"{}","query":"$"}));
        let mut missing = original.clone();
        missing.as_object_mut().unwrap().remove("commandId");
        assert_eq!(invoke(&missing)["ok"], false);
        let mut wrong = original.clone();
        wrong["pluginId"] = Value::String("other".into());
        assert_eq!(invoke(&wrong)["ok"], false);
        let mut proposal = original.clone();
        proposal["contractVersion"] = Value::String("1.1.0-proposal.3".into());
        assert_eq!(invoke(&proposal)["ok"], false);
        let duplicate = b"{\"pluginId\":\"com.zicode.devtools.compare\",\"pluginId\":\"other\",\"sceneId\":\"p\",\"capabilityId\":\"devtools.compare.json.path\",\"commandId\":null,\"input\":{}}";
        let result: Value = serde_json::from_slice(&execute_request(duplicate)).unwrap();
        assert_eq!(result["ok"], false);
    }
}
