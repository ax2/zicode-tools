//! Shared validation for the native conformance CLI and resource-only WASI adapter.
mod review;
pub use review::{Execution, Operation, execute};
pub const TEXT_LIMIT: usize = 2 * 1024 * 1024;
pub const TEMPLATE_LIMIT: usize = 64 * 1024;
pub const PATTERN_LIMIT: usize = 4096;
#[derive(Debug, PartialEq, Eq)]
pub struct Failure {
    pub code: &'static str,
    pub message: &'static str,
}
pub fn preview(
    pattern: &str,
    text: &[u8],
    template: &[u8],
) -> Result<zi_regex_core::ReplacePreview, Failure> {
    let (text, template) = validate_inputs(pattern, text, template)?;
    zi_regex_core::preview_replacements(pattern, text, template).map_err(|_| Failure {
        code: "INVALID_INPUT",
        message: "无法生成替换预览；请检查正则语法、1000条匹配上限及2MiB结果上限",
    })
}
pub(crate) fn validate_inputs<'a>(
    pattern: &str,
    text: &'a [u8],
    template: &'a [u8],
) -> Result<(&'a str, &'a str), Failure> {
    if pattern.len() > PATTERN_LIMIT || text.len() > TEXT_LIMIT || template.len() > TEMPLATE_LIMIT {
        return Err(Failure {
            code: "INPUT_TOO_LARGE",
            message: "模式最多4096字节、输入最多2MiB、替换模板最多64KiB",
        });
    }
    let text = std::str::from_utf8(text).map_err(|_| invalid_utf8())?;
    let template = std::str::from_utf8(template).map_err(|_| invalid_utf8())?;
    Ok((text, template))
}
fn invalid_utf8() -> Failure {
    Failure {
        code: "INVALID_INPUT",
        message: "输入文本和替换模板必须是有效UTF-8",
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn captures_empty_template_and_unicode_keep_source_unchanged() {
        let source = "甲-7🙂乙-42";
        let output = preview(r"(?P<name>\p{L}+)-(\d+)", source.as_bytes(), b"${name}:$2").unwrap();
        assert_eq!(output.output, "甲:7🙂乙:42");
        assert_eq!(output.matches, 2);
        assert_eq!(source, "甲-7🙂乙-42");
        assert_eq!(preview("a", b"aa", b"").unwrap().output, "");
    }
    #[test]
    fn full_native_text_and_template_ranges_are_not_shortened() {
        let source = vec![b'x'; TEXT_LIMIT];
        assert_eq!(
            preview("never", &source, b"a").unwrap().output.as_bytes(),
            source
        );
        let template = vec![b'x'; TEMPLATE_LIMIT];
        let output = preview("a", &[b'a'; 32], &template).unwrap();
        assert_eq!(output.output.len(), TEXT_LIMIT);
        assert_eq!(output.matches, 32);
        assert!(preview("a", &[b'a'; 33], &template).is_err());
    }
    #[test]
    fn invalid_utf8_match_overflow_and_oversize_fail_without_partial_output() {
        assert_eq!(preview("a", &[255], b"x").unwrap_err(), invalid_utf8());
        assert_eq!(preview("a", b"x", &[255]).unwrap_err(), invalid_utf8());
        assert!(preview("a", &[b'a'; 1001], b"x").is_err());
        assert_eq!(
            preview("a", &vec![b'a'; TEXT_LIMIT + 1], b"x")
                .unwrap_err()
                .code,
            "INPUT_TOO_LARGE"
        );
        assert_eq!(
            preview("a", b"x", &vec![b'x'; TEMPLATE_LIMIT + 1])
                .unwrap_err()
                .code,
            "INPUT_TOO_LARGE"
        );
        assert_eq!(
            preview(&"a".repeat(PATTERN_LIMIT + 1), b"a", b"x")
                .unwrap_err()
                .code,
            "INPUT_TOO_LARGE"
        );
        let failed = preview("[private-pattern", b"a", b"x").unwrap_err();
        assert!(!failed.message.contains("private-pattern"));
    }
}
