use super::replacement_engine;

#[test]
fn bounded_onepass_capture_keeps_large_unicode_values_and_optional_groups_exact() {
    let text = "🙂".repeat(524288);
    for pattern in ["(?s)(.*)", "(?s)(?P<all>.*)", "(?s)(a)?(.*)"] {
        let expected = regex::Regex::new(pattern).unwrap();
        let actual = replacement_engine::compile(pattern).unwrap();
        let wanted = expected
            .captures_iter(&text)
            .map(|c| {
                c.iter()
                    .map(|m| m.map(|v| (v.start(), v.end())))
                    .collect::<Vec<_>>()
            })
            .collect::<Vec<_>>();
        let got = actual
            .captures_iter(&text)
            .map(|c| {
                (0..c.group_len())
                    .map(|i| c.get_group(i).map(|v| (v.start, v.end)))
                    .collect::<Vec<_>>()
            })
            .collect::<Vec<_>>();
        assert_eq!(got, wanted);
    }
}

#[test]
fn near_minimum_search_preserves_leftmost_priority_context_and_unicode_boundaries() {
    for pattern in [
        ".".repeat(128),
        "(?m)^".to_owned() + &".".repeat(128),
        "(?P<all>".to_owned() + &"a?".repeat(20) + &".".repeat(128) + ")",
        "(?:中|a)".repeat(128),
    ] {
        let original = regex::Regex::new(&pattern).unwrap();
        let configured = replacement_engine::compile(&pattern).unwrap();
        for text in [
            "x".repeat(127),
            "x".repeat(128),
            "\n".to_owned() + &"x".repeat(128),
            "a".repeat(148),
            "🙂".to_owned() + &"a".repeat(128),
            "中".repeat(42) + &"a".repeat(2),
            "x".repeat(192),
            "x".repeat(193),
        ] {
            let expected = original
                .captures_iter(&text)
                .map(|caps| {
                    caps.iter()
                        .map(|value| value.map(|m| (m.start(), m.end())))
                        .collect::<Vec<_>>()
                })
                .collect::<Vec<_>>();
            let actual = configured
                .captures_iter(&text)
                .map(|caps| {
                    (0..caps.group_len())
                        .map(|index| caps.get_group(index).map(|m| (m.start, m.end)))
                        .collect::<Vec<_>>()
                })
                .collect::<Vec<_>>();
            assert_eq!(actual, expected, "pattern={pattern:?}, input={text:?}");
        }
    }
}

#[test]
fn optional_engine_configuration_preserves_original_capture_order_and_utf8_spans() {
    let patterns = [
        r"(?P<word>\p{L}+)-(\d+)",
        "(a|aa)+",
        "(a+?)(a*)",
        "(?m)^.*$",
        "(?s).+",
        r"\b\w*\b",
        r"(?-u:[\x00-\x7F]+)",
        r"(?P<名字>\p{Han}+)",
        "()",
        "$",
        "a*",
        "a|$",
        "(?:)",
        "(a)?(b)?",
        "(?i:ä|a)",
        "(?mR)^.*$",
    ];
    for pattern in patterns {
        let original = regex::Regex::new(pattern).unwrap();
        let configured = replacement_engine::compile(pattern).unwrap();
        for text in [
            "",
            "a aa aaa",
            "甲-7🙂乙-42",
            "e\u{301}\r\nx",
            "\0\ta\n",
            "中文 小",
        ] {
            let expected = original
                .captures_iter(text)
                .map(|caps| {
                    caps.iter()
                        .map(|value| value.map(|m| (m.start(), m.end())))
                        .collect::<Vec<_>>()
                })
                .collect::<Vec<_>>();
            let actual = configured
                .captures_iter(text)
                .map(|caps| {
                    (0..caps.group_len())
                        .map(|index| caps.get_group(index).map(|m| (m.start, m.end)))
                        .collect::<Vec<_>>()
                })
                .collect::<Vec<_>>();
            assert_eq!(actual, expected, "pattern={pattern:?}, input={text:?}");
        }
    }
}

#[test]
fn optional_engine_configuration_keeps_original_syntax_and_compiler_rejections() {
    for pattern in [
        "[",
        "(?=a)",
        r"(a)\1",
        "(?P<a>x)(?P<a>y)",
        r"(?-u:\xFF)",
        "x{400000}",
    ] {
        assert!(
            regex::Regex::new(pattern).is_err(),
            "reference unexpectedly accepted {pattern:?}"
        );
        assert!(
            replacement_engine::compile(pattern).is_err(),
            "configured engine accepted {pattern:?}"
        );
    }
}
