//! Full bounded match metadata; original text is referenced by exact UTF-8 ranges.
use super::{
    REPLACE_INPUT_LIMIT, REPLACE_MATCH_LIMIT, REPLACE_PATTERN_LIMIT, replacement_engine,
    replacement_literal,
};
use anyhow::{Result, ensure};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ByteRange {
    pub start: usize,
    pub end: usize,
}

#[derive(Debug, PartialEq, Eq)]
pub struct MatchDetails {
    pub matches: Vec<ByteRange>,
    pub group_names: Vec<Option<String>>,
    pub selected_groups: Option<Vec<Option<ByteRange>>>,
}

impl MatchDetails {
    pub fn selected_match(&self) -> Option<ByteRange> {
        self.selected_groups.as_ref()?.first().copied().flatten()
    }
    pub fn selected_group(&self, group: usize) -> Option<ByteRange> {
        self.selected_groups.as_ref()?.get(group).copied().flatten()
    }
    pub fn selected_group_exists(&self, group: usize) -> bool {
        self.selected_groups
            .as_ref()
            .is_some_and(|groups| group < groups.len())
    }
}

/// `selected_match` is one-based. Every match position is returned, up to the
/// same 1000-match limit as replacement; overflow rejects instead of truncating.
pub fn inspect_matches(pattern: &str, input: &str, selected_match: usize) -> Result<MatchDetails> {
    ensure!(
        pattern.len() <= REPLACE_PATTERN_LIMIT,
        "正则表达式超过4096 UTF-8字节"
    );
    ensure!(input.len() <= REPLACE_INPUT_LIMIT, "输入文本超过2MiB");
    ensure!(
        (1..=REPLACE_MATCH_LIMIT).contains(&selected_match),
        "匹配编号须为1至1000"
    );
    let mut details = MatchDetails {
        matches: Vec::new(),
        group_names: vec![None],
        selected_groups: None,
    };
    if replacement_literal::is_literal(pattern) {
        for (start, value) in input.match_indices(pattern) {
            ensure!(
                details.matches.len() < REPLACE_MATCH_LIMIT,
                "匹配数超过1000条"
            );
            let span = ByteRange {
                start,
                end: start + value.len(),
            };
            details.matches.push(span);
            if details.matches.len() == selected_match {
                details.selected_groups = Some(vec![Some(span)]);
            }
        }
    } else {
        let compiled = replacement_engine::compile(pattern)?;
        details.group_names = compiled.group_names();
        for captures in compiled.captures_iter(input) {
            ensure!(
                details.matches.len() < REPLACE_MATCH_LIMIT,
                "匹配数超过1000条"
            );
            let span = captures.get_group(0).expect("capture0 always exists");
            details.matches.push(ByteRange {
                start: span.start,
                end: span.end,
            });
            if details.matches.len() == selected_match {
                details.selected_groups = Some(
                    (0..captures.group_len())
                        .map(|index| {
                            captures.get_group(index).map(|span| ByteRange {
                                start: span.start,
                                end: span.end,
                            })
                        })
                        .collect(),
                );
            }
        }
    }
    Ok(details)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn records_all_positions_and_complete_named_optional_capture_ranges() {
        let text = "甲-7🙂乙-42";
        let details = inspect_matches(r"(?P<name>\p{L}+)-(\d+)", text, 2).unwrap();
        assert_eq!(
            details.matches,
            vec![
                ByteRange { start: 0, end: 5 },
                ByteRange { start: 9, end: 15 }
            ]
        );
        assert_eq!(details.group_names, vec![None, Some("name".into()), None]);
        assert_eq!(
            &text[details.selected_group(1).unwrap().start..details.selected_group(1).unwrap().end],
            "乙"
        );
        let optional = inspect_matches("(a)?b", "b", 1).unwrap();
        assert!(optional.selected_group_exists(1));
        assert_eq!(optional.selected_group(1), None);
        assert!(!optional.selected_group_exists(2));
    }
    #[test]
    fn retains_every_match_and_refuses_overflow_instead_of_returning_a_partial_list() {
        assert_eq!(
            inspect_matches("a", &"a".repeat(1000), 1000)
                .unwrap()
                .matches
                .len(),
            1000
        );
        assert!(inspect_matches("a", &"a".repeat(1001), 1).is_err());
        assert_eq!(
            inspect_matches("", "中🙂", 3).unwrap().matches,
            vec![
                ByteRange { start: 0, end: 0 },
                ByteRange { start: 3, end: 3 },
                ByteRange { start: 7, end: 7 }
            ]
        );
        assert!(inspect_matches("x", "", 0).is_err());
        assert!(inspect_matches("x", "", 1001).is_err());
        assert!(inspect_matches(&"a".repeat(4097), "", 1).is_err());
        assert!(inspect_matches("x", &"x".repeat(REPLACE_INPUT_LIMIT + 1), 1).is_err());
    }
    #[test]
    fn full_source_ranges_need_no_clipped_duplicate_of_a_large_value() {
        let text = "x".repeat(REPLACE_INPUT_LIMIT);
        let details = inspect_matches("(?s)(.*)", &text, 1).unwrap();
        assert_eq!(
            details.selected_match(),
            Some(ByteRange {
                start: 0,
                end: REPLACE_INPUT_LIMIT
            })
        );
        assert_eq!(details.selected_group(1), details.selected_match());
        assert_eq!(
            inspect_matches("a", "aaa", 4).unwrap().selected_groups,
            None
        );
        assert!(inspect_matches("never", "", 1).unwrap().matches.is_empty());
    }
}
