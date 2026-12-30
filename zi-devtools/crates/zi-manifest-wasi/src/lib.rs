//! Path-free SHA256SUMS adapter. The trusted host supplies explicitly obtained
//! file names and hashes; this module does not open files or assert absence.
use serde::Deserialize;
use serde_json::{Value, json};
use std::collections::HashMap;
use zi_files_core::manifest;

pub const REQUEST_LIMIT: usize = 48 * 1024;
pub const PLUGIN_ID: &str = "com.zicode.devtools.checksum-manifest";
pub const CAPABILITY_ID: &str = "devtools.checksum-manifest.review";
pub const GENERATE_ID: &str = "devtools.checksum-manifest.generate";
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
#[serde(untagged)]
enum Input {
    Review(ReviewInput),
    Generate(GenerateInput),
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ReviewInput {
    manifest: String,
    files: Vec<FileDigest>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct GenerateInput {
    files: Vec<FileDigest>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct FileDigest {
    name: String,
    sha256: String,
}
fn failure(code: &str, message: &str) -> Value {
    json!({"contractVersion":"1.0.0-rc.1","ok":false,"data":null,"error":{"code":code,"message":message}})
}
fn handle(bytes: &[u8]) -> Value {
    if bytes.len() > REQUEST_LIMIT {
        return failure("INPUT_TOO_LARGE", "请求超过48KiB");
    }
    let Ok(request) = serde_json::from_slice::<Request>(bytes) else {
        return failure("INVALID_INPUT", "输入结构无效");
    };
    let RequiredNull = request.command_id;
    if request.plugin_id != PLUGIN_ID
        || request.scene_id.is_empty()
        || request.scene_id.len() > 128
        || ![CAPABILITY_ID, GENERATE_ID].contains(&request.capability_id.as_str())
    {
        return failure("INVALID_INPUT", "调用目标无效");
    }
    let input = match (request.capability_id.as_str(), request.input) {
        (GENERATE_ID, Input::Generate(input)) => {
            let values = input
                .files
                .into_iter()
                .map(|file| (file.sha256, file.name))
                .collect::<Vec<_>>();
            return match manifest::format(&values) {
                Ok(text) => {
                    json!({"contractVersion":"1.0.0-rc.1","ok":true,"data":{"text":text},"error":null})
                }
                Err(_) => failure("INVALID_INPUT", "文件名或摘要无效、重复或超过清单限制"),
            };
        }
        (CAPABILITY_ID, Input::Review(input)) => input,
        _ => return failure("INVALID_INPUT", "输入结构与能力不一致"),
    };
    let Ok(entries) = manifest::parse(&input.manifest) else {
        return failure("INVALID_MANIFEST", "清单格式或文件名无效");
    };
    if input.files.len() > manifest::MAX_FILES {
        return failure("INVALID_INPUT", "提供的摘要超过64项");
    }
    let mut provided = HashMap::new();
    for file in &input.files {
        if manifest::safe_name(&file.name).is_err()
            || file.sha256.len() != 64
            || !file.sha256.bytes().all(|b| b.is_ascii_hexdigit())
            || provided
                .insert(file.name.to_lowercase(), file.sha256.to_ascii_lowercase())
                .is_some()
        {
            return failure("INVALID_INPUT", "提供的文件名或摘要无效或重复");
        }
    }
    let rows: Vec<_> = entries
        .into_iter()
        .map(|(expected, name)| {
            let status = match provided.get(&name.to_lowercase()) {
                None => "not_provided",
                Some(actual) if *actual == expected => "match",
                Some(_) => "mismatch",
            };
            json!({"name": name, "expected": expected, "status": status})
        })
        .collect();
    json!({"contractVersion":"1.0.0-rc.1","ok":true,"data":{"text":serde_json::to_string(&json!({"schemaVersion":1,"entries":rows})).unwrap()},"error":null})
}
pub fn execute_request(bytes: &[u8]) -> Vec<u8> {
    let response = serde_json::to_vec(&handle(bytes)).expect("fixed JSON values");
    if response.len() > REQUEST_LIMIT {
        serde_json::to_vec(&failure("RESULT_TOO_LARGE", "结果超过48KiB")).unwrap()
    } else {
        response
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn invoke(input: Value) -> Value {
        let request = json!({"pluginId":PLUGIN_ID,"sceneId":"programming","capabilityId":CAPABILITY_ID,"commandId":null,"input":input});
        serde_json::from_slice(&execute_request(&serde_json::to_vec(&request).unwrap())).unwrap()
    }
    #[test]
    fn generation_uses_native_format_and_rejects_wrong_or_duplicate_wire_fields() {
        let request = json!({"pluginId":PLUGIN_ID,"sceneId":"programming","capabilityId":GENERATE_ID,"commandId":null,"input":{"files":[{"name":"z.txt","sha256":"B".repeat(64)},{"name":"a.txt","sha256":"a".repeat(64)}]}});
        let output: Value =
            serde_json::from_slice(&execute_request(&serde_json::to_vec(&request).unwrap()))
                .unwrap();
        assert_eq!(output["ok"], true);
        assert_eq!(
            output["data"]["text"],
            format!("{}  a.txt\n{}  z.txt\n", "a".repeat(64), "b".repeat(64))
        );
        let mut invalid = request.clone();
        invalid["input"]["manifest"] = json!("unwanted");
        assert_eq!(
            serde_json::from_slice::<Value>(&execute_request(
                &serde_json::to_vec(&invalid).unwrap()
            ))
            .unwrap()["ok"],
            false
        );
        let duplicate = format!(
            r#"{{"pluginId":"{PLUGIN_ID}","sceneId":"p","capabilityId":"{GENERATE_ID}","commandId":null,"input":{{"files":[],"files":[]}}}}"#
        );
        assert_eq!(
            serde_json::from_slice::<Value>(&execute_request(duplicate.as_bytes())).unwrap()["ok"],
            false
        );
    }
    #[test]
    fn compares_only_supplied_digests_without_claiming_missing_files() {
        let manifest = format!(
            "{}  A.txt\n{}  b.txt\n{}  c.txt\n",
            "A".repeat(64),
            "b".repeat(64),
            "c".repeat(64)
        );
        let result = invoke(
            json!({"manifest":manifest,"files":[{"name":"a.TXT","sha256":"a".repeat(64)},{"name":"b.txt","sha256":"d".repeat(64)}]}),
        );
        assert_eq!(result["ok"], true);
        let report: Value = serde_json::from_str(result["data"]["text"].as_str().unwrap()).unwrap();
        assert_eq!(report["entries"][0]["status"], "match");
        assert_eq!(report["entries"][1]["status"], "mismatch");
        assert_eq!(report["entries"][2]["status"], "not_provided");
    }
    #[test]
    fn rejects_paths_duplicates_bad_hashes_and_oversized_requests() {
        let valid = format!("{}  a.txt\n", "a".repeat(64));
        for files in [
            json!([{"name":"../a","sha256":"a".repeat(64)}]),
            json!([{"name":"a","sha256":"bad"}]),
            json!([{"name":"A","sha256":"a".repeat(64)},{"name":"a","sha256":"a".repeat(64)}]),
        ] {
            assert_eq!(invoke(json!({"manifest":valid,"files":files}))["ok"], false);
        }
        assert_eq!(
            invoke(json!({"manifest":format!("{}  ../private", "a".repeat(64)),"files":[]}))["ok"],
            false
        );
        assert_eq!(
            serde_json::from_slice::<Value>(&execute_request(&vec![b' '; REQUEST_LIMIT + 1]))
                .unwrap()["ok"],
            false
        );
    }
}
