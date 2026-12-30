use super::*;
#[test]
fn draft_mode_keeps_bom_text_and_matches_a_native_file_loaded_once_then_edited() {
    let draft = Options {
        source_mode: SourceMode::Draft,
    };
    let original = "\u{feff}\u{feff}# title";
    let loaded = original.strip_prefix('\u{feff}').unwrap();
    let before = process(
        CAPABILITY,
        &Options::default(),
        original.as_bytes(),
        "application/octet-stream",
    )
    .unwrap();
    let copied = process(CAPABILITY, &draft, loaded.as_bytes(), "text/plain").unwrap();
    assert_eq!(before.html, copied.html);
    assert_eq!(
        copied.html,
        zi_markdown_core::render(loaded).unwrap().html.as_bytes()
    );
    assert_eq!(copied.result["inputBytes"], copied.result["utf8Bytes"]);
    let edited = format!("new {loaded}");
    let result = process(CAPABILITY, &draft, edited.as_bytes(), "text/plain").unwrap();
    assert_eq!(
        result.html,
        zi_markdown_core::render(&edited).unwrap().html.as_bytes()
    );
    let bom_draft = "\u{feff}# pasted";
    assert_eq!(
        process(CAPABILITY, &draft, bom_draft.as_bytes(), "text/plain")
            .unwrap()
            .html,
        zi_markdown_core::render(bom_draft).unwrap().html.as_bytes()
    );
    assert!(serde_json::from_str::<Options>(r#"{"sourceMode":"unknown"}"#).is_err());
    assert!(serde_json::from_str::<Options>(r#"{"sourceMode":null}"#).is_err());
}
#[test]
fn bom_empty_and_full_input_are_native_compatible() {
    for bytes in [
        b"".as_slice(),
        b"# Hello".as_slice(),
        b"\xef\xbb\xbf# Hello".as_slice(),
    ] {
        let response = process(CAPABILITY, &Options::default(), bytes, "text/markdown").unwrap();
        let text = std::str::from_utf8(bytes).unwrap();
        let text = text.strip_prefix('\u{feff}').unwrap_or(text);
        assert_eq!(
            response.html,
            zi_markdown_core::render(text).unwrap().html.as_bytes()
        );
        assert_eq!(response.result["inputBytes"], bytes.len());
        assert_eq!(response.result["utf8Bytes"], text.len());
    }
}
#[test]
fn content_encoding_options_and_operation_match_the_native_reader() {
    assert!(process(CAPABILITY, &Options::default(), &[255], "text/plain").is_err());
    for mime in ["text/html", "application/octet-stream", "image/png"] {
        let response = process(CAPABILITY, &Options::default(), b"# a", mime).unwrap();
        assert_eq!(
            response.html,
            zi_markdown_core::render("# a").unwrap().html.as_bytes()
        );
        assert!(process(CAPABILITY, &Options::default(), &[255], mime).is_err());
    }
    assert!(process("unknown", &Options::default(), b"a", "text/plain").is_err());
    assert!(
        process(
            CAPABILITY,
            &Options::default(),
            &vec![b'a'; zi_markdown_core::MAX_MARKDOWN_BYTES + 1],
            "text/plain"
        )
        .is_err()
    );
    assert!(serde_json::from_str::<Options>("{\"path\":\"private\"}").is_err());
}
