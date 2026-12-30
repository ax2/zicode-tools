use super::*;

#[test]
fn known_structure_keeps_unicode_tables_tasks_and_footnotes() {
    let source = "# 标题🙂\n\n**粗体** *斜体* ~~删除~~\n\n- [x] 完成\n- [ ] 待办\n\n| A | B |\n|---|---|\n| 甲 | 2 |\n\n引用[^a]\n\n[^a]: 脚注\n";
    let result = render(source).unwrap();
    for expected in [
        "<h1>标题🙂</h1>",
        "<strong>粗体</strong>",
        "<em>斜体</em>",
        "<del>删除</del>",
        "<table>",
        "<td>甲</td>",
        "checked=\"\"",
        "footnote-reference",
        "脚注",
    ] {
        assert!(result.html.contains(expected), "{expected}");
    }
    assert!(result.event_count > 20);
}

#[test]
fn raw_markup_and_images_are_text_and_unsafe_links_never_become_navigation() {
    let result = render("<script>alert(1)</script>\n\n<img src=x onerror=alert(1)>\n\n![image](https://example.invalid/x.png) [bad](javascript:alert(1)) [local](file:///c:/secret) [good](https://example.invalid/a?q=1&x=2)").unwrap();
    assert!(!result.html.contains("<script"));
    assert!(!result.html.contains("<img"));
    assert!(result.html.contains("&lt;script&gt;"));
    assert!(result.html.contains("&lt;img"));
    assert!(!result.html.contains("href=\"javascript:"));
    assert!(!result.html.contains("href=\"file:"));
    assert!(
        result
            .html
            .contains("href=\"https://example.invalid/a?q=1&amp;x=2\"")
    );
    assert!(result.html.contains("default-src 'none'"));
    assert!(result.html.contains("img-src 'none'"));
}

#[test]
fn empty_and_exact_two_mib_inputs_keep_the_original_limits() {
    assert_eq!(render("").unwrap().event_count, 0);
    let source = "a".repeat(MAX_MARKDOWN_BYTES);
    let result = render(&source).unwrap();
    assert_eq!(result.event_count, 3);
    assert!(result.html.contains(&source));
    assert!(render(&(source + "a")).is_err());
    let expanded =
        render(&("```\n".to_owned() + &"&".repeat(MAX_MARKDOWN_BYTES - 8) + "\n```")).unwrap();
    assert!(expanded.html.len() > 10 * 1024 * 1024);
    assert!(expanded.html.len() <= MAX_HTML_BYTES);
}

#[test]
fn exact_event_ceiling_is_accepted_and_next_event_is_rejected() {
    let source = "a\n\n".repeat(66666) + "---\n\n---\n";
    assert_eq!(render(&source).unwrap().event_count, MAX_EVENTS);
    assert!(render(&(source + "\n---\n")).is_err());
}

#[test]
fn native_preview_uses_the_same_sanitized_event_stream_once() {
    let (rendered, (count, text, active_html)) =
        prepare("# Heading\n\n<script>x</script>", |events| {
            let text = events
                .iter()
                .filter_map(|event| {
                    if let Event::Text(text) = event {
                        Some(text.as_ref())
                    } else {
                        None
                    }
                })
                .collect::<String>();
            (
                events.len(),
                text,
                events
                    .iter()
                    .any(|event| matches!(event, Event::Html(_) | Event::InlineHtml(_))),
            )
        })
        .unwrap();
    assert_eq!(count, rendered.event_count);
    assert!(text.contains("<script>x</script>"));
    assert!(!active_html);
}

#[test]
fn links_follow_the_original_native_allowlist() {
    for link in ["https://example.invalid", "http://127.0.0.1", "#section"] {
        assert!(safe_link(link));
    }
    for link in [
        "javascript:alert(1)",
        "data:text/html,hi",
        "//example.invalid",
        "file:///c:/x",
        "https://ok.invalid\\@evil",
        "https://ok.invalid\n",
        " https://ok.invalid",
    ] {
        assert!(!safe_link(link));
    }
}
