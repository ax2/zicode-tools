//! The native conformance CLI and WASI adapter share the same review/output plan.
use super::{Failure, preview, validate_inputs};
use serde::Deserialize;
use serde_json::{Value, json};

#[derive(Clone, Copy, Debug, Default, Deserialize)]
pub enum Operation {
    #[serde(rename = "Match details")]
    MatchDetails,
    #[default]
    #[serde(rename = "Replacement preview")]
    ReplacementPreview,
}

pub struct Execution {
    pub result: Value,
    pub outputs: Vec<Vec<u8>>,
}

pub fn execute(
    mode: Operation,
    pattern: &str,
    text: &[u8],
    template: &[u8],
    match_index: usize,
    group_index: usize,
) -> Result<Execution, Failure> {
    if !(1..=1000).contains(&match_index) || group_index > 2048 {
        return Err(Failure {
            code: "INVALID_INPUT",
            message: "匹配编号须为1至1000，捕获组编号须为0至2048",
        });
    }
    match mode {
        Operation::ReplacementPreview => {
            let value = preview(pattern, text, template)?;
            let length = value.output.len();
            Ok(Execution {
                result: json!({"ok":true,"mode":"Replacement preview","matches":value.matches,
                "inputByteLength":text.len(),"outputByteLength":length,"inputUnchanged":true,"mimeType":"text/plain",
                "resourceLabels":["Replacement result"],"data":{"text":format!("替换结果预览：{}条匹配，完整结果{}字节。\n原文和替换模板未修改；输出文件中可预览并全选完整结果。",value.matches,length)}}),
                outputs: vec![value.output.into_bytes()],
            })
        }
        Operation::MatchDetails => {
            let (source, _) = validate_inputs(pattern, text, template)?;
            let failed = || Failure {
                code: "INVALID_INPUT",
                message: "无法预览匹配明细；请检查正则语法及1000条匹配上限",
            };
            let details = zi_regex_core::inspect_matches(pattern, source, match_index)
                .map_err(|_| failed())?;
            let summary = zi_regex_core::describe_match_details(&details, match_index, group_index)
                .map_err(|_| failed())?;
            let matched = details.selected_match();
            let captured = details.selected_group(group_index);
            let mut outputs = Vec::new();
            let mut labels = Vec::new();
            if let Some(span) = matched {
                outputs.push(
                    source
                        .get(span.start..span.end)
                        .ok_or_else(failed)?
                        .as_bytes()
                        .to_vec(),
                );
                labels.push("Matched text");
                if details.selected_group_exists(group_index) {
                    let value = if let Some(span) = captured {
                        source.get(span.start..span.end).ok_or_else(failed)?
                    } else {
                        ""
                    };
                    outputs.push(value.as_bytes().to_vec());
                    labels.push("Captured text");
                }
            }
            Ok(Execution {
                result: json!({"ok":true,"mode":"Match details","matches":details.matches.len(),
                "groupCount":details.group_names.len(),"inputByteLength":text.len(),"inputUnchanged":true,
                "selectedMatchIndex":match_index,"selectedGroupIndex":group_index,
                "selectedMatchAvailable":matched.is_some(),"selectedGroupExists":details.selected_group_exists(group_index),
                "selectedGroupParticipated":captured.is_some(),
                "matchedByteStart":matched.map_or(0,|span|span.start),"matchedByteEnd":matched.map_or(0,|span|span.end),
                "capturedByteStart":captured.map_or(0,|span|span.start),"capturedByteEnd":captured.map_or(0,|span|span.end),
                "resourceLabels":labels,"data":{"text":summary}}),
                outputs,
            })
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn selected_values_are_full_utf8_and_absent_capture_differs_from_missing_group() {
        let source = "甲-7🙂乙-42".as_bytes();
        let value = execute(
            Operation::MatchDetails,
            r"(?P<name>\p{L}+)-(\d+)",
            source,
            b"$1",
            2,
            1,
        )
        .unwrap();
        assert_eq!(value.outputs, vec!["乙-42".as_bytes(), "乙".as_bytes()]);
        assert_eq!(value.result["matches"], 2);
        assert_eq!(value.result["capturedByteStart"], 9);
        assert_eq!(value.result["capturedByteEnd"], 12);
        let absent = execute(Operation::MatchDetails, "(a)?b", b"b", b"", 1, 1).unwrap();
        assert_eq!(absent.outputs, vec![b"b".to_vec(), vec![]]);
        assert_eq!(absent.result["selectedGroupParticipated"], false);
        let missing = execute(Operation::MatchDetails, "(a)?b", b"b", b"", 1, 2).unwrap();
        assert_eq!(missing.outputs, vec![b"b".to_vec()]);
        assert_eq!(missing.result["selectedGroupExists"], false);
    }
    #[test]
    fn full_two_mib_values_and_complete_thousand_match_metadata_are_not_clipped() {
        let source = vec![b'x'; super::super::TEXT_LIMIT];
        let value = execute(Operation::MatchDetails, "(?s)(.*)", &source, b"", 1, 1).unwrap();
        assert_eq!(value.outputs, vec![source.clone(), source]);
        let all = execute(Operation::MatchDetails, "()", &[b'x'; 999], b"", 1000, 1).unwrap();
        assert_eq!(all.result["matches"], 1000);
        assert!(
            all.result["data"]["text"]
                .as_str()
                .unwrap()
                .contains("#1000：999..999")
        );
        assert!(serde_json::to_vec(&all.result).unwrap().len() < 262144);
    }
    #[test]
    fn failure_publishes_no_plan_and_out_of_range_selection_is_never_clamped() {
        assert!(execute(Operation::MatchDetails, "a", &[b'a'; 1001], b"", 1, 0).is_err());
        assert!(execute(Operation::MatchDetails, "[", b"a", b"", 1, 0).is_err());
        assert!(execute(Operation::MatchDetails, "a", b"a", b"", 0, 0).is_err());
        let value = execute(Operation::MatchDetails, "a", b"a", b"", 2, 0).unwrap();
        assert!(value.outputs.is_empty());
        assert_eq!(value.result["selectedMatchAvailable"], false);
        assert_eq!(value.result["selectedMatchIndex"], 2);
    }
}
