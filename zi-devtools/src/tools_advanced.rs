//! Bounded, local-only structured data and text utilities.
use anyhow::{Result, ensure};
use chrono::Utc;

pub use zi_json_core::{json_diff, json_path};

pub use zi_data_core::quality;

pub fn cron(input: &str, reference: &str) -> Result<String> {
    ensure!(
        input.len() <= 1024 && reference.len() <= 100,
        "Cron 或参考时间过长"
    );
    let reference = if reference.trim().is_empty() {
        Utc::now().to_rfc3339()
    } else {
        reference.to_owned()
    };
    zi_cron_core::preview(input, &reference)
}

pub fn random(input: &str, seeded: bool) -> Result<String> {
    zi_random_core::from_json(input, seeded).map_err(anyhow::Error::new)
}

pub fn unicode(input: &str, action: usize) -> Result<String> {
    zi_inspect_core::unicode(input, action)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::Value;
    #[test]
    fn paths_handle_unicode_escaping_and_missing() {
        assert_eq!(
            json_path(r#"{"项":[{"a.b":1},{"a.b":2}]}"#, r#"$.项[*]["a.b"]"#).unwrap(),
            "[\n  1,\n  2\n]"
        );
        assert_eq!(json_path("{}", "$.missing[0]").unwrap(), "[]");
        for path in ["$..a", "$[-1]", "$[?(@.x)]", "$[", "$.a b"] {
            assert!(json_path("{}", path).is_err());
        }
    }
    #[test]
    fn diff_preserves_duplicates_and_escapes_pointers() {
        let report: Value =
            serde_json::from_str(&json_diff(r#"{"a/b~":1}"#, r#"{"a/b~":null}"#, false).unwrap())
                .unwrap();
        assert_eq!(report["changes"][0]["path"], "/a~1b~0");
        assert!(
            json_diff("[1,2]", "[2,1]", true)
                .unwrap()
                .contains("\"equal\": true")
        );
        assert!(
            json_diff("[1,1,2]", "[1,2,2]", true)
                .unwrap()
                .contains("\"equal\": false")
        );
        assert!(
            json_diff("[1,2]", "[2,1]", false)
                .unwrap()
                .contains("\"equal\": false")
        );
    }
    #[test]
    fn quality_counts_nulls_blanks_duplicates_and_types() {
        let report: Value =
            serde_json::from_str(&quality(r#"[{"x":1},{"x":" "},{"x":null},{"x":1}]"#, 0).unwrap())
                .unwrap();
        assert_eq!(report["duplicateRowsAfterFirst"], 1);
        assert_eq!(report["columns"][0]["missingOrNull"], 1);
        assert_eq!(report["columns"][0]["blankStrings"], 1);
        assert_eq!(report["columns"][0]["mixedNonNullTypes"], true);
        assert!(quality("x,x\n1,2", 1).is_err());
    }
    #[test]
    fn cron_respects_boundaries_offsets_and_calendar() {
        assert!(cron("* * * * *", &" ".repeat(101)).is_err());
        let report: Value =
            serde_json::from_str(&cron("*/15 9-10 * * 1-5", "2026-09-25T10:45:00+08:00").unwrap())
                .unwrap();
        assert_eq!(report["next"][0], "2026-09-28T09:00:00+08:00");
        assert!(cron("0 0 31 2 *", "2026-01-01T00:00:00Z").is_err());
        assert!(cron("*/0 * * * *", "").is_err());
        assert!(cron("0 0 * * 8", "").is_err());
        let report: Value =
            serde_json::from_str(&cron("0 0 29 2 *", "2026-01-01T00:00:00Z").unwrap()).unwrap();
        assert_eq!(report["next"][0], "2028-02-29T00:00:00+00:00");
    }
    #[test]
    fn random_is_bounded_and_seeded_mode_is_reproducible() {
        assert_eq!(random("{}", true).unwrap(), random("{}", true).unwrap());
        let report: Value = serde_json::from_str(
            &random(r#"{"length":17,"count":3,"alphabet":"abc"}"#, false).unwrap(),
        )
        .unwrap();
        for v in report["values"].as_array().unwrap() {
            let s = v.as_str().unwrap();
            assert_eq!(s.len(), 17);
            assert!(s.chars().all(|c| "abc".contains(c)));
        }
        assert!(random(r#"{"count":100000}"#, false).is_err());
        assert!(random(r#"{"alphabet":"aaaa"}"#, false).is_err());
        assert!(random(r#"{"lenght":10}"#, false).is_err());
    }
    #[test]
    fn normalization_and_invisible_characters() {
        assert_eq!(unicode("e\u{301}", 1).unwrap(), "é");
        assert_eq!(unicode("Ａ①", 2).unwrap(), "A1");
        let report: Value = serde_json::from_str(&unicode("a\u{200b}", 0).unwrap()).unwrap();
        assert_eq!(report["codePoints"][1]["attention"], true);
        assert_eq!(report["codePoints"][1]["byteOffset"], 1);
    }
}
