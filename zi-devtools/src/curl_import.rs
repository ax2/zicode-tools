//! A deliberately bounded POSIX cURL subset. Never invokes a shell or reads files.
use crate::dev_tools::{HTTP_METHODS, HttpRequestSpec};
use anyhow::{Result, anyhow, bail, ensure};
use reqwest::{
    Url,
    header::{HeaderName, HeaderValue},
};

const MAX_COMMAND: usize = 128 * 1024;

pub struct Preview {
    pub request: HttpRequestSpec,
    pub removed_headers: usize,
}

// Quotes and backslash-newline are lexical only; expansions are never evaluated.
fn words(input: &str) -> Result<Vec<String>> {
    ensure!(input.len() <= MAX_COMMAND, "命令最多 128 KiB");
    ensure!(!input.contains('\0'), "命令不能包含 NUL 字符");
    let mut words = Vec::new();
    let mut word = String::new();
    let mut quote = None;
    let mut started = false;
    let mut chars = input.chars().peekable();
    while let Some(c) = chars.next() {
        match (quote, c) {
            (Some('\''), '\'') | (Some('"'), '"') => quote = None,
            (Some('\''), _) => word.push(c),
            (_, '\\') => {
                let next = chars
                    .next()
                    .ok_or_else(|| anyhow!("命令末尾的反斜杠缺少后续字符"))?;
                if next == '\n' {
                    continue;
                }
                if next == '\r' && chars.peek() == Some(&'\n') {
                    chars.next();
                    continue;
                }
                if quote == Some('"') && !matches!(next, '$' | '`' | '"' | '\\') {
                    word.push('\\');
                }
                word.push(next);
                started = true;
            }
            (_, '$' | '`') => bail!("不支持变量、命令替换或 ANSI-C 引号；请粘贴展开后的字面值"),
            (None, '\'' | '"') => {
                quote = Some(c);
                started = true;
            }
            (None, ';' | '|' | '&' | '<' | '>' | '(' | ')' | '^') => bail!(
                "仅支持单条 POSIX cURL 命令；特殊字符请放入引号，Windows CMD/PowerShell 语法需先转换"
            ),
            (None, c) if c.is_whitespace() => {
                if started {
                    words.push(std::mem::take(&mut word));
                    ensure!(words.len() <= 256, "命令最多 256 个参数");
                    started = false;
                }
            }
            _ => {
                word.push(c);
                started = true;
            }
        }
    }
    ensure!(quote.is_none(), "引号未闭合");
    if started {
        words.push(word);
    }
    ensure!(words.len() <= 256, "命令最多 256 个参数");
    Ok(words)
}

fn sensitive_header(name: &str) -> bool {
    let name = name.to_ascii_lowercase();
    matches!(
        name.as_str(),
        "authorization" | "proxy-authorization" | "cookie" | "cookie2"
    ) || name.contains("token")
        || name.contains("api-key")
        || name.contains("apikey")
        || name.contains("secret")
}

pub fn parse(input: &str) -> Result<Preview> {
    let words = words(input)?;
    ensure!(
        words
            .first()
            .is_some_and(|w| matches!(w.as_str(), "curl" | "curl.exe")),
        "命令必须以 curl 或 curl.exe 开头"
    );
    let mut method: Option<String> = None;
    let mut url = None;
    let mut headers = Vec::new();
    let mut data = Vec::new();
    let mut removed_headers = 0;
    let mut head = false;
    let mut i = 1;
    while i < words.len() {
        let token = &words[i];
        let (option, inline) = if token.starts_with("--") {
            token
                .split_once('=')
                .map_or((token.as_str(), None), |(a, b)| (a, Some(b)))
        } else if token.len() > 2 && ["-X", "-H", "-d"].iter().any(|p| token.starts_with(p)) {
            (&token[..2], Some(&token[2..]))
        } else {
            (token.as_str(), None)
        };
        match option {
            "-X" | "--request" | "-H" | "--header" | "-d" | "--data" | "--data-raw"
            | "--data-binary" | "--url" => {
                let value = match inline {
                    Some(value) => value,
                    None => {
                        i += 1;
                        words
                            .get(i)
                            .ok_or_else(|| anyhow!("选项缺少参数值"))?
                            .as_str()
                    }
                };
                match option {
                    "-X" | "--request" => {
                        ensure!(method.is_none(), "请只指定一次请求方法");
                        ensure!(
                            HTTP_METHODS.contains(&value),
                            "支持 GET、POST、PUT、PATCH、DELETE、HEAD、OPTIONS（大写）"
                        );
                        method = Some(value.into());
                    }
                    "-H" | "--header" => {
                        ensure!(!value.contains(['\r', '\n']), "单个请求头不能包含换行");
                        let (name, value) = value
                            .split_once(':')
                            .ok_or_else(|| anyhow!("请求头必须是 Header: value，不能从文件读取"))?;
                        let name = name.trim();
                        HeaderName::from_bytes(name.as_bytes())
                            .map_err(|_| anyhow!("请求头名称无效"))?;
                        HeaderValue::from_str(value.trim()).map_err(|_| anyhow!("请求头值无效"))?;
                        ensure!(
                            !value.trim().is_empty(),
                            "暂不支持 cURL 删除/清空请求头语法"
                        );
                        ensure!(
                            !matches!(
                                name.to_ascii_lowercase().as_str(),
                                "host" | "content-length" | "transfer-encoding" | "accept-encoding"
                            ),
                            "Host、长度、传输编码或压缩头需由客户端生成，请从命令中移除"
                        );
                        if sensitive_header(name) {
                            removed_headers += 1;
                        } else {
                            headers.push(format!("{name}: {}", value.trim()));
                        }
                    }
                    "--url" => {
                        ensure!(url.is_none(), "每次只导入一个 URL");
                        url = Some(value.to_owned());
                    }
                    _ => {
                        ensure!(
                            option == "--data-raw" || !value.starts_with('@'),
                            "不读取 @文件或标准输入；请改用 --data-raw 字面正文"
                        );
                        data.push(value.to_owned());
                    }
                }
            }
            "-I" | "--head" if inline.is_none() => head = true,
            "-s" | "--silent" | "-S" | "--show-error" | "-sS" if inline.is_none() => {}
            value if !value.starts_with('-') => {
                ensure!(url.is_none(), "每次只导入一个 URL，暂不支持额外位置参数");
                url = Some(token.clone());
            }
            _ => bail!(
                "存在尚不支持的选项；支持 -X、-H、-d、--data-raw、--data-binary、--url、-I 和静默输出选项。不会忽略未知选项"
            ),
        }
        i += 1;
    }
    let url = url.ok_or_else(|| anyhow!("缺少 HTTP(S) URL"))?;
    ensure!(url.len() <= 2048, "URL 最多 2048 字节");
    let parsed = Url::parse(&url).map_err(|_| anyhow!("URL 无效"))?;
    ensure!(
        matches!(parsed.scheme(), "http" | "https") && parsed.host_str().is_some(),
        "仅支持 HTTP(S) URL"
    );
    ensure!(
        parsed.username().is_empty() && parsed.password().is_none(),
        "请移除 URL 中的用户名和密码，在请求草稿中自行填写认证头"
    );
    let after_scheme = url.split_once("://").map_or("", |(_, rest)| rest);
    let suffix = after_scheme
        .find(['/', '?', '#'])
        .map_or("", |index| &after_scheme[index..]);
    ensure!(
        !url.contains(['{', '}']) && !suffix.contains(['[', ']']),
        "暂不支持 cURL URL glob 展开，请使用百分号编码"
    );
    ensure!(
        !head || method.is_none() && data.is_empty(),
        "-I 不能与 -X 或请求体一起导入；请明确使用 HEAD 方法"
    );
    if !data.is_empty()
        && !headers
            .iter()
            .any(|h| h.to_ascii_lowercase().starts_with("content-type:"))
    {
        headers.push("Content-Type: application/x-www-form-urlencoded".into());
    }
    let headers = headers.join("\n");
    ensure!(headers.len() <= 8192, "请求头最多 8 KiB");
    Ok(Preview {
        request: HttpRequestSpec {
            method: method.unwrap_or_else(|| {
                if head {
                    "HEAD"
                } else if data.is_empty() {
                    "GET"
                } else {
                    "POST"
                }
                .into()
            }),
            url,
            headers,
            body: data.join("&"),
        },
        removed_headers,
    })
}

#[derive(Default)]
pub struct ImportState {
    pub input: String,
    preview: Option<Preview>,
    error: String,
}

impl ImportState {
    pub fn ui(&mut self, ui: &mut eframe::egui::Ui) -> Option<HttpRequestSpec> {
        use eframe::egui;
        ui.label("粘贴单条 cURL（bash/POSIX）命令，解析后检查，再创建新请求标签。");
        ui.label("只解析文本，不运行命令、不读取文件、不发送请求。常见认证请求头会移除；URL 查询与正文可能仍含敏感信息。草稿仅在内存中保留。");
        if ui.add_sized([ui.available_width(), 130.0], egui::TextEdit::multiline(&mut self.input).font(egui::TextStyle::Monospace).hint_text("curl 'https://example.com/api' -H 'Content-Type: application/json' --data-raw '{\"name\":\"demo\"}'")).changed() {
            self.preview = None;
            self.error.clear();
        }
        ui.horizontal(|ui| {
            if ui.button("解析并预览").clicked() {
                self.prepare();
            }
            if ui.button("清空").clicked() {
                *self = Self::default();
            }
        });
        if !self.error.is_empty() {
            ui.colored_label(egui::Color32::from_rgb(220, 90, 70), &self.error);
        }
        let preview = self.preview.as_ref()?;
        ui.separator();
        ui.label(format!(
            "方法：{} · 请求头 {} 行 · 正文 {} 字节",
            preview.request.method,
            preview.request.headers.lines().count(),
            preview.request.body.len()
        ));
        // Query values and body are intentionally absent from this safe summary.
        ui.label(format!(
            "地址（查询值隐藏）：{}",
            crate::dev_tools::sanitized_history_url(&preview.request.url).unwrap_or_default()
        ));
        ui.label(format!("已移除 {} 个认证/Cookie/密钥请求头。导入后可在新标签内检查完整 URL 与正文，按需重新填写认证。", preview.removed_headers));
        if ui.button("创建新请求草稿").clicked() {
            return self.take_request();
        }
        None
    }

    fn prepare(&mut self) {
        self.preview = None;
        self.error.clear();
        match parse(&self.input) {
            Ok(preview) => self.preview = Some(preview),
            Err(error) => self.error = error.to_string(),
        }
    }

    fn take_request(&mut self) -> Option<HttpRequestSpec> {
        let request = self.preview.take()?.request;
        self.input.clear();
        Some(request)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_browser_json_and_redacts_credentials() {
        let p = parse("curl 'https://example.com/a?q=1&b=2' \\\n -H 'Authorization: Bearer synthetic' -H 'Cookie: synthetic=1' -H 'X-Api-Key: synthetic' -H 'Content-Type: application/json' --data-raw '{\"名字\":\"测试\"}'").unwrap();
        assert_eq!(p.request.method, "POST");
        assert_eq!(p.request.body, "{\"名字\":\"测试\"}");
        assert_eq!(p.request.url, "https://example.com/a?q=1&b=2");
        assert_eq!(p.request.headers, "Content-Type: application/json");
        assert_eq!(p.removed_headers, 3);
    }

    #[test]
    fn quotes_continuations_and_inline_arguments_preserve_literal_content() {
        let p = parse("curl.exe --url=https://example.com -XPATCH -H'X-Test: a:b' --data-raw=\"a\\\"b\\\\c\\q\"").unwrap();
        assert_eq!(p.request.body, "a\"b\\c\\q");
        assert_eq!(p.request.method, "PATCH");
        assert!(p.request.headers.contains("X-Test: a:b"));
        let p = parse("curl \\\r\n 'http://[::1]:8080/' -d a=1 -d b=2").unwrap();
        assert_eq!(p.request.body, "a=1&b=2");
        assert_eq!(
            parse("curl https://example.com --data-raw '@literal'")
                .unwrap()
                .request
                .body,
            "@literal"
        );
        assert_eq!(
            parse("curl https://example.com -d ''")
                .unwrap()
                .request
                .method,
            "POST"
        );
    }

    #[test]
    fn rejects_execution_files_unsupported_options_and_ambiguous_requests() {
        for input in [
            "curl https://example.com; whoami",
            "curl https://example.com | cat",
            "curl $URL",
            "curl \"https://example.com/$(whoami)\"",
            "curl `whoami`",
            "curl https://example.com -d @secret",
            "curl https://example.com --data-binary @-",
            "curl https://example.com -K config",
            "curl https://example.com -k",
            "curl https://example.com --location",
            "curl https://example.com --compressed",
            "curl https://example.com --user synthetic:synthetic",
            "curl https://example.com -X",
            "curl 'https://example.com",
            "curl https://example.com https://other.example.com",
            "curl https://example.com -I -d x",
            "curl https://example.com -XGET -XPOST",
            "curl https://example.com -H 'X-Test: a\nb'",
            "curl 'https://synthetic:synthetic@example.com'",
            "curl 'file:///a'",
            "curl 'https://example.com/{a,b}'",
            "curl 'https://example.com/[1-5]'",
            "curl https://example.com -H 'Content-Length: 9'",
            "curl https://example.com -H 'X-Test:'",
        ] {
            assert!(parse(input).is_err(), "accepted {input}");
        }
    }

    #[test]
    fn supports_head_options_and_post_data_semantics() {
        assert_eq!(
            parse("curl -I https://example.com").unwrap().request.method,
            "HEAD"
        );
        assert_eq!(
            parse("curl -X OPTIONS https://example.com")
                .unwrap()
                .request
                .method,
            "OPTIONS"
        );
        assert_eq!(
            parse("curl https://example.com -d 'a\r\nb'")
                .unwrap()
                .request
                .body,
            "a\r\nb"
        );
        assert_eq!(
            parse("curl https://example.com --data-binary 'a\nb'")
                .unwrap()
                .request
                .body,
            "a\nb"
        );
    }

    #[test]
    fn rejects_limits_without_echoing_private_values() {
        assert!(parse(&"x".repeat(MAX_COMMAND + 1)).is_err());
        assert!(parse(&format!("curl https://example.com {}", "-s ".repeat(260))).is_err());
        let error = parse("curl https://example.com --synthetic-secret")
            .err()
            .unwrap()
            .to_string();
        assert!(!error.contains("synthetic-secret"));
    }

    #[test]
    fn failed_parse_clears_preview_and_successful_import_clears_command() {
        let mut state = ImportState {
            input: "curl https://example.com".into(),
            ..Default::default()
        };
        state.prepare();
        assert!(state.preview.is_some());
        state.input = "curl".into();
        state.prepare();
        assert!(state.take_request().is_none());
        state.input = "curl https://example.com".into();
        state.prepare();
        assert!(state.take_request().is_some());
        assert!(state.input.is_empty());
        assert!(state.take_request().is_none());
    }
    #[test]
    fn native_ui_clicks_parse_and_create_at_wide_and_narrow_widths() {
        use eframe::egui;
        for width in [420.0, 1000.0] {
            let ctx = egui::Context::default();
            let mut state = ImportState {
                input: "curl https://example.invalid -XOPTIONS".into(),
                ..Default::default()
            };
            let mut created = None;
            let mut render = |events| {
                ctx.run(
                    egui::RawInput {
                        screen_rect: Some(egui::Rect::from_min_size(
                            egui::Pos2::ZERO,
                            egui::vec2(width, 900.0),
                        )),
                        events,
                        ..Default::default()
                    },
                    |ctx| {
                        egui::CentralPanel::default().show(ctx, |ui| {
                            if let Some(request) = state.ui(ui) {
                                created = Some(request);
                            }
                        });
                    },
                )
            };
            let mut output = render(vec![]);
            for caption in ["解析并预览", "创建新请求草稿"] {
                let pos = output
                    .shapes
                    .iter()
                    .find_map(|shape| match &shape.shape {
                        egui::epaint::Shape::Text(text) if text.galley.text() == caption => {
                            Some(text.pos + text.galley.size() * 0.5)
                        }
                        _ => None,
                    })
                    .expect("visible action button");
                assert!(pos.x < width && pos.y < 900.0);
                for pressed in [true, false] {
                    output = render(vec![
                        egui::Event::PointerMoved(pos),
                        egui::Event::PointerButton {
                            pos,
                            button: egui::PointerButton::Primary,
                            pressed,
                            modifiers: egui::Modifiers::NONE,
                        },
                    ]);
                }
            }
            assert_eq!(created.unwrap().method, "OPTIONS");
            assert!(state.input.is_empty());
            assert!(state.preview.is_none());
        }
    }

    #[test]
    fn imported_head_and_options_execute_against_disposable_local_server() {
        use std::{
            io::{Read, Write},
            net::TcpListener,
            thread,
            time::{Duration, Instant},
        };
        for method in ["HEAD", "OPTIONS"] {
            let listener = TcpListener::bind("127.0.0.1:0").unwrap();
            listener.set_nonblocking(true).unwrap();
            let address = listener.local_addr().unwrap();
            let server = thread::spawn(move || {
                let deadline = Instant::now() + Duration::from_secs(10);
                let mut stream = loop {
                    match listener.accept() {
                        Ok((stream, _)) => break stream,
                        Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                            assert!(Instant::now() < deadline);
                            thread::sleep(Duration::from_millis(10));
                        }
                        Err(error) => panic!("{error}"),
                    }
                };
                stream.set_nonblocking(false).unwrap();
                stream
                    .set_read_timeout(Some(Duration::from_secs(5)))
                    .unwrap();
                stream
                    .set_write_timeout(Some(Duration::from_secs(5)))
                    .unwrap();
                let mut bytes = Vec::new();
                while !bytes.ends_with(b"\r\n\r\n") {
                    let mut byte = [0];
                    stream.read_exact(&mut byte).unwrap();
                    bytes.push(byte[0]);
                    assert!(bytes.len() < 8192);
                }
                assert!(bytes.starts_with(format!("{method} /check HTTP/1.1").as_bytes()));
                stream
                    .write_all(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                    .unwrap();
            });
            let spec = parse(&format!("curl -X{method} http://{address}/check"))
                .unwrap()
                .request;
            let response = crate::dev_tools::execute_http(&spec);
            server.join().unwrap();
            assert_eq!(response.unwrap().status, "200 OK");
        }
    }
}
