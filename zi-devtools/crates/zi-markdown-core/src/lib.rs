//! UI-free Markdown sanitation and inert HTML export shared by native and WASI.
use anyhow::{Result, ensure};
use pulldown_cmark::{Event, Options, Parser, Tag, TagEnd, html};
pub const MAX_MARKDOWN_BYTES: usize = 2 * 1024 * 1024;
pub const MAX_HTML_BYTES: usize = 16 * 1024 * 1024;
pub const MAX_EVENTS: usize = 200_000;
#[derive(Debug)]
pub struct Rendered {
    pub html: String,
    pub event_count: usize,
}
fn options() -> Options {
    Options::ENABLE_TABLES
        | Options::ENABLE_STRIKETHROUGH
        | Options::ENABLE_TASKLISTS
        | Options::ENABLE_FOOTNOTES
}

pub fn safe_link(url: &str) -> bool {
    let trimmed = url.trim();
    if trimmed != url || trimmed.is_empty() || url.chars().any(|c| c.is_control() || c == '\\') {
        return false;
    }
    let lower = url.to_ascii_lowercase();
    (lower.starts_with("https://") && url.len() > 8)
        || (lower.starts_with("http://") && url.len() > 7)
        || (url.starts_with('#') && url.len() > 1)
}

fn safe_events(source: &str) -> Result<Vec<Event<'static>>> {
    ensure!(source.len() <= MAX_MARKDOWN_BYTES, "Markdown 不超过 2 MiB");
    let mut result = Vec::new();
    let mut link_allowed = Vec::new();
    for event in Parser::new_ext(source, options()) {
        ensure!(result.len() < MAX_EVENTS, "Markdown 结构过于复杂");
        let safe = match event {
            Event::Html(raw) | Event::InlineHtml(raw) => Event::Text(raw.into_static()),
            Event::Start(Tag::Heading { level, .. }) => Event::Start(Tag::Heading {
                level,
                id: None,
                classes: Vec::new(),
                attrs: Vec::new(),
            }),
            Event::Start(Tag::Image { .. }) => Event::Start(Tag::Emphasis),
            Event::End(TagEnd::Image) => Event::End(TagEnd::Emphasis),
            Event::Start(tag @ Tag::Link { .. }) => {
                let allowed = matches!(&tag, Tag::Link { dest_url, .. } if safe_link(dest_url));
                link_allowed.push(allowed);
                if allowed {
                    Event::Start(tag.into_static())
                } else {
                    Event::Start(Tag::Emphasis)
                }
            }
            Event::End(TagEnd::Link) => {
                if link_allowed.pop().unwrap_or(false) {
                    Event::End(TagEnd::Link)
                } else {
                    Event::End(TagEnd::Emphasis)
                }
            }
            other => other.into_static(),
        };
        result.push(safe);
    }
    Ok(result)
}

/// The native UI derives its blocks from the same sanitized events without parsing twice.
pub fn prepare<T>(source: &str, preview: impl FnOnce(&[Event<'_>]) -> T) -> Result<(Rendered, T)> {
    let events = safe_events(source)?;
    let event_count = events.len();
    let preview = preview(&events);
    let mut body = String::new();
    html::push_html(&mut body, events.into_iter());
    let page = format!(
        "<!doctype html>\n<html lang=\"zh-CN\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"><meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; base-uri 'none'; form-action 'none'; object-src 'none'; img-src 'none'; style-src 'unsafe-inline'\"><title>Markdown 预览</title><style>body{{max-width:860px;margin:40px auto;padding:0 24px;font:16px/1.75 system-ui,sans-serif;color:#202b3b;background:#fff}}pre,code{{font-family:ui-monospace,Consolas,monospace}}pre{{overflow:auto;padding:16px;background:#f3f6fa;border-radius:8px}}code{{overflow-wrap:anywhere}}blockquote{{border-left:4px solid #78a7df;margin:24px 0;padding:2px 16px;color:#4d5b6d}}table{{border-collapse:collapse;display:block;overflow:auto}}th,td{{border:1px solid #cbd5e1;padding:8px 12px}}a{{color:#246db3}}hr{{border:0;border-top:1px solid #cbd5e1}}</style></head><body>\n{body}\n</body></html>"
    );
    ensure!(page.len() <= MAX_HTML_BYTES, "HTML 输出超过 16 MiB");
    Ok((
        Rendered {
            html: page,
            event_count,
        },
        preview,
    ))
}
pub fn render(source: &str) -> Result<Rendered> {
    prepare(source, |_| ()).map(|(rendered, ())| rendered)
}
#[cfg(test)]
mod tests;
