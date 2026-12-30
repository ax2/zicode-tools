//! Exact literal patterns need no NFA/DFA construction; preserve the shared expander.
use super::{
    REPLACE_MATCH_LIMIT, ReplacePreview, append_expanded_replacement, append_replacement_part,
};
use anyhow::Result;

pub(super) fn is_literal(pattern: &str) -> bool {
    !pattern.is_empty()
        && !pattern.contains([
            '\\', '.', '*', '+', '?', '(', ')', '[', ']', '{', '}', '|', '^', '$',
        ])
}

pub(super) fn preview(
    pattern: &str,
    input: &str,
    template: &str,
) -> Option<Result<ReplacePreview>> {
    if !is_literal(pattern) {
        return None;
    }
    Some((|| {
        let mut output = String::with_capacity(input.len().min(64 * 1024));
        let mut copied = 0;
        let mut matches = 0;
        for (start, matched) in input.match_indices(pattern) {
            anyhow::ensure!(
                matches < REPLACE_MATCH_LIMIT,
                "匹配数超过 1000 条，请缩小输入范围或收紧正则表达式"
            );
            append_replacement_part(&mut output, &input[copied..start])?;
            append_expanded_replacement(template, &mut output, |reference| {
                (reference.parse::<usize>() == Ok(0)).then_some(matched)
            })?;
            copied = start + matched.len();
            matches += 1;
        }
        append_replacement_part(&mut output, &input[copied..])?;
        Ok(ReplacePreview { output, matches })
    })())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn literal_path_matches_regex_expansion_for_overlaps_unicode_and_reference_syntax() {
        for pattern in [
            "a",
            "aa",
            "中🙂",
            "# x",
            "\n",
            "-",
            "a".repeat(4096).as_str(),
        ] {
            let source = format!("{pattern}{pattern}z{pattern}");
            let regex = regex::Regex::new(pattern).unwrap();
            for template in [
                "",
                "x",
                "$0",
                "${0}",
                "$$$0",
                "$missing",
                "$1",
                "$00",
                "$0x",
                "${0}x",
                "${",
                "$!",
                "$999999999999999999999999999999",
            ] {
                let optimized = preview(pattern, &source, template).unwrap().unwrap();
                assert_eq!(optimized.output, regex.replace_all(&source, template));
                assert_eq!(optimized.matches, regex.find_iter(&source).count());
            }
        }
        assert_eq!(preview("aa", "aaaaa", "x").unwrap().unwrap().output, "xxa");
        for pattern in ["", "a+", "\\.", "(?i)a", "[ab]", "a{2}", "a|b", "^a$"] {
            assert!(preview(pattern, "aa", "b").is_none());
        }
    }
    #[test]
    fn literal_path_keeps_the_match_and_complete_output_limits() {
        assert!(preview("a", &"a".repeat(1001), "").unwrap().is_err());
        assert!(preview("a", &"a".repeat(1000), "").unwrap().is_ok());
        assert!(
            preview("a", &"a".repeat(33), &"x".repeat(65536))
                .unwrap()
                .is_err()
        );
        assert_eq!(
            preview("a", &"a".repeat(32), &"x".repeat(65536))
                .unwrap()
                .unwrap()
                .output
                .len(),
            2097152
        );
    }
}
