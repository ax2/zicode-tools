//! Explicit offline IANA conversion and DST inspection; no ambient clock or system settings.
use chrono::{NaiveDateTime, SecondsFormat};
use chrono_tz::Tz;
use serde::Deserialize;
use serde_json::{Value, json};
use zi_time_zone_core::{
    AmbiguousChoice, LocalTimeStatus, convert_local, format_source_offset, resolve_local_status,
};
pub const PLUGIN_ID: &str = "com.zicode.devtools.timezone";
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
    local_time: String,
    source_zone: String,
    #[serde(default, deserialize_with = "optional_string")]
    target_zones: Option<String>,
    #[serde(default, deserialize_with = "optional_string")]
    ambiguity: Option<String>,
}
fn optional_string<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<String>, D::Error> {
    String::deserialize(d).map(Some)
}
fn failure(code: &str, message: &str) -> Value {
    json!({"contractVersion":"1.0.0-rc.1","ok":false,"data":null,"error":{"code":code,"message":message}})
}
fn success(value: Value) -> Value {
    json!({"contractVersion":"1.0.0-rc.1","ok":true,"data":{"text":serde_json::to_string_pretty(&value).expect("fixed JSON types")},"error":null})
}
fn parse(input: &Input) -> Result<(NaiveDateTime, Tz), String> {
    if input.local_time.len() > 64
        || input.source_zone.len() > 128
        || input.target_zones.as_ref().is_some_and(|s| s.len() > 1024)
        || input.ambiguity.as_ref().is_some_and(|s| s.len() > 64)
    {
        return Err("输入超过字节限制".into());
    }
    let local = NaiveDateTime::parse_from_str(input.local_time.trim(), "%Y-%m-%d %H:%M")
        .or_else(|_| NaiveDateTime::parse_from_str(input.local_time.trim(), "%Y-%m-%d %H:%M:%S"))
        .map_err(|_| "时间格式应为 YYYY-MM-DD HH:MM[:SS]".to_owned())?;
    let zone = input
        .source_zone
        .trim()
        .parse::<Tz>()
        .map_err(|_| "来源时区需为有效IANA名称，例如Asia/Shanghai".to_owned())?;
    Ok((local, zone))
}
fn process(request: Request) -> Result<Value, String> {
    let (local, zone) = parse(&request.input)?;
    match request.capability_id.as_str() {
        "devtools.timezone.check" => {
            if request.input.target_zones.is_some() || request.input.ambiguity.is_some() {
                return Err("检查时间不接受目的时区或重复时刻选择".into());
            }
            let candidate = |utc: chrono::DateTime<chrono::Utc>| json!({"utc":utc.to_rfc3339_opts(SecondsFormat::Secs,true),"offset":format_source_offset(zone,utc),"abbreviation":utc.with_timezone(&zone).format("%Z").to_string()});
            let result = match resolve_local_status(zone, local) {
                LocalTimeStatus::Unique(utc) => {
                    json!({"status":"unique","meaning":"该本地时间唯一","candidate":candidate(utc)})
                }
                LocalTimeStatus::Ambiguous { earlier, later } => {
                    json!({"status":"ambiguous","meaning":"该本地时间出现两次，请在转换时明确选择较早或较晚","earlier":candidate(earlier),"later":candidate(later)})
                }
                LocalTimeStatus::Nonexistent {
                    previous_valid,
                    next_valid,
                } => {
                    json!({"status":"nonexistent","meaning":"该本地时间不存在；附近时间按一分钟间隔检查，保留输入的秒","previousValid":previous_valid.map(|v|v.format("%Y-%m-%d %H:%M:%S").to_string()),"nextValid":next_valid.map(|v|v.format("%Y-%m-%d %H:%M:%S").to_string())})
                }
            };
            Ok(
                json!({"sourceZone":zone.name(),"localTime":local.format("%Y-%m-%d %H:%M:%S").to_string(),"result":result}),
            )
        }
        "devtools.timezone.convert" => {
            let targets = request
                .input
                .target_zones
                .as_deref()
                .ok_or("请填写1至8个目的时区，每行一个IANA名称")?;
            let mut zones = Vec::new();
            for name in targets.lines() {
                let name = name.trim();
                if name.is_empty() {
                    continue;
                }
                if zones.len() >= zi_time_zone_core::MAX_TARGET_ZONES {
                    return Err("目的时区最多8个".into());
                }
                let target = name
                    .parse::<Tz>()
                    .map_err(|_| "目的时区需为有效IANA名称，每行一个".to_owned())?;
                if zones.contains(&target) {
                    return Err("目的时区重复，请保留一项".into());
                }
                zones.push(target);
            }
            let choice = match request.input.ambiguity.as_deref() {
                None | Some("要求明确选择") => None,
                Some("较早时刻") => Some(AmbiguousChoice::Earlier),
                Some("较晚时刻") => Some(AmbiguousChoice::Later),
                _ => return Err("重复时刻请选择要求明确选择、较早时刻或较晚时刻".into()),
            };
            let result = convert_local(local, zone, &zones, choice)?;
            Ok(
                json!({"sourceZone":result.source_zone.name(),"sourceLocal":result.source_local,"utc":result.utc.to_rfc3339_opts(SecondsFormat::Secs,true),"sourceOffset":format_source_offset(zone,result.utc),"targets":result.rows.iter().map(|row|json!({"zone":row.zone.name(),"localTime":row.local,"offset":row.offset,"abbreviation":row.abbreviation})).collect::<Vec<_>>()}),
            )
        }
        _ => Err("能力无效".into()),
    }
}
fn handle(bytes: &[u8]) -> Value {
    if bytes.len() > REQUEST_LIMIT {
        return failure("INPUT_TOO_LARGE", "请求超过48KiB");
    }
    let Ok(request) = serde_json::from_slice::<Request>(bytes) else {
        return failure("INVALID_INPUT", "输入结构无效");
    };
    let RequiredNull = request.command_id;
    if request.plugin_id != PLUGIN_ID || request.scene_id.is_empty() || request.scene_id.len() > 128
    {
        return failure("INVALID_INPUT", "调用目标无效");
    }
    if !matches!(
        request.capability_id.as_str(),
        "devtools.timezone.check" | "devtools.timezone.convert"
    ) {
        return failure("UNSUPPORTED_OPERATION", "能力无效");
    }
    match process(request) {
        Ok(data) => success(data),
        Err(error) => failure("INVALID_INPUT", &error),
    }
}
pub fn execute_request(bytes: &[u8]) -> Vec<u8> {
    serde_json::to_vec(&handle(bytes)).expect("fixed JSON types")
}
#[cfg(test)]
mod tests {
    use super::*;
    fn invoke(cap: &str, input: Value) -> Value {
        handle(&serde_json::to_vec(&json!({"pluginId":PLUGIN_ID,"sceneId":"programming","capabilityId":cap,"commandId":null,"input":input})).unwrap())
    }
    #[test]
    fn checks_repeated_times_and_converts_both_choices() {
        let input = json!({"localTime":"2026-11-01 01:30","sourceZone":"America/New_York"});
        let result = invoke("devtools.timezone.check", input.clone());
        assert!(
            result["data"]["text"]
                .as_str()
                .unwrap()
                .contains("ambiguous")
        );
        let mut input = input;
        input["targetZones"] = json!("UTC\nAsia/Shanghai");
        assert_eq!(
            invoke("devtools.timezone.convert", input.clone())["ok"],
            false
        );
        input["ambiguity"] = json!("较晚时刻");
        assert!(
            invoke("devtools.timezone.convert", input)["data"]["text"]
                .as_str()
                .unwrap()
                .contains("2026-11-01T06:30:00Z")
        );
    }
    #[test]
    fn enforces_strict_and_bounded_inputs() {
        for input in [
            json!({"localTime":"2026-01-01 00:00","sourceZone":"UTC","targetZones":"UTC\nUTC"}),
            json!({"localTime":"2026-01-01 00:00","sourceZone":"UTC","targetZones":"UTC\n".repeat(9)}),
            json!({"localTime":"private","sourceZone":"UTC","path":"private-path"}),
        ] {
            let result = invoke("devtools.timezone.convert", input);
            assert_eq!(result["ok"], false);
            assert!(!result.to_string().contains("private"));
        }
        assert!(execute_request(&vec![b' '; REQUEST_LIMIT + 1]).len() < 1024);
        let duplicate=br#"{"pluginId":"com.zicode.devtools.timezone","sceneId":"p","capabilityId":"devtools.timezone.check","commandId":null,"input":{"localTime":"2026-01-01 00:00","sourceZone":"UTC","sourceZone":"UTC"}}"#;
        assert_eq!(handle(duplicate)["ok"], false);
    }
}
