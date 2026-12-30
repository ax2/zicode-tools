//! UI-free lossless encoding algorithms shared by native Studio providers and WASI.
use anyhow::{Context, Result, ensure};
use chardetng::EncodingDetector;
use encoding_rs::{self, DecoderResult, EncoderResult, Encoding};
pub const MAX_INPUT: usize = 8 * 1024 * 1024;
pub const MAX_OUTPUT: usize = 16 * 1024 * 1024;

#[derive(Debug)]
pub struct OutputTooLarge;

impl std::fmt::Display for OutputTooLarge {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter.write_str("输出超过 16 MiB")
    }
}

impl std::error::Error for OutputTooLarge {}
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum Charset {
    #[default]
    Utf8,
    Utf16Le,
    Utf16Be,
    Gb18030,
    Big5,
    ShiftJis,
    Windows1252,
}
impl Charset {
    pub const ALL: [Self; 7] = [
        Self::Utf8,
        Self::Utf16Le,
        Self::Utf16Be,
        Self::Gb18030,
        Self::Big5,
        Self::ShiftJis,
        Self::Windows1252,
    ];
    pub fn label(self) -> &'static str {
        match self {
            Self::Utf8 => "UTF-8",
            Self::Utf16Le => "UTF-16 LE",
            Self::Utf16Be => "UTF-16 BE",
            Self::Gb18030 => "GB18030（含 GBK）",
            Self::Big5 => "Big5",
            Self::ShiftJis => "Shift_JIS",
            Self::Windows1252 => "Windows-1252",
        }
    }
    pub fn slug(self) -> &'static str {
        match self {
            Self::Utf8 => "utf8",
            Self::Utf16Le => "utf16le",
            Self::Utf16Be => "utf16be",
            Self::Gb18030 => "gb18030",
            Self::Big5 => "big5",
            Self::ShiftJis => "shiftjis",
            Self::Windows1252 => "windows1252",
        }
    }
    pub fn encoding(self) -> &'static Encoding {
        match self {
            Self::Utf8 => encoding_rs::UTF_8,
            Self::Utf16Le => encoding_rs::UTF_16LE,
            Self::Utf16Be => encoding_rs::UTF_16BE,
            Self::Gb18030 => encoding_rs::GB18030,
            Self::Big5 => encoding_rs::BIG5,
            Self::ShiftJis => encoding_rs::SHIFT_JIS,
            Self::Windows1252 => encoding_rs::WINDOWS_1252,
        }
    }
    pub fn unicode_bom(self) -> Option<&'static [u8]> {
        match self {
            Self::Utf8 => Some(b"\xef\xbb\xbf"),
            Self::Utf16Le => Some(b"\xff\xfe"),
            Self::Utf16Be => Some(b"\xfe\xff"),
            _ => None,
        }
    }
}

#[derive(Clone, Debug)]
pub struct Detection {
    pub charset: Option<Charset>,
    pub note: String,
    pub certain: bool,
}

pub fn bom_kind(bytes: &[u8]) -> Option<Charset> {
    if bytes.starts_with(b"\xef\xbb\xbf") {
        Some(Charset::Utf8)
    } else if bytes.starts_with(b"\xff\xfe") {
        Some(Charset::Utf16Le)
    } else if bytes.starts_with(b"\xfe\xff") {
        Some(Charset::Utf16Be)
    } else {
        None
    }
}

fn map_guess(encoding: &'static Encoding) -> Option<Charset> {
    if encoding == encoding_rs::GBK || encoding == encoding_rs::GB18030 {
        Some(Charset::Gb18030)
    } else {
        Charset::ALL
            .into_iter()
            .find(|kind| kind.encoding() == encoding)
    }
}

pub fn detect(bytes: &[u8]) -> Detection {
    if let Some(kind) = bom_kind(bytes) {
        return Detection {
            charset: Some(kind),
            note: format!("发现 {} BOM，可确定字节序。", kind.label()),
            certain: true,
        };
    }
    if bytes.contains(&0) {
        let (pairs, remainder) = bytes.as_chunks::<2>();
        let pair_count = pairs.len();
        if remainder.is_empty() && pair_count >= 2 {
            let le_zeros = pairs
                .iter()
                .filter(|pair| pair[1] == 0 && pair[0] != 0)
                .count();
            let be_zeros = pairs
                .iter()
                .filter(|pair| pair[0] == 0 && pair[1] != 0)
                .count();
            let hint = if le_zeros * 4 >= pair_count * 3 && be_zeros == 0 {
                Some(Charset::Utf16Le)
            } else if be_zeros * 4 >= pair_count * 3 && le_zeros == 0 {
                Some(Charset::Utf16Be)
            } else {
                None
            };
            if let Some(kind) = hint {
                return Detection {
                    charset: Some(kind),
                    note: format!(
                        "无 BOM，NUL 字节位置像 {}；仅是推测，请核对解码内容。",
                        kind.label()
                    ),
                    certain: false,
                };
            }
        }
        return Detection {
            charset: None,
            note: "存在 NUL 字节，可能是 UTF-16 或二进制文件；请明确选择源编码并检查预览。".into(),
            certain: false,
        };
    }
    if bytes.iter().all(u8::is_ascii) && std::str::from_utf8(bytes).is_ok() {
        return Detection {
            charset: Some(Charset::Utf8),
            note: "仅包含 ASCII 字节，多种编码均可解释；默认 UTF-8，请核对来源。".into(),
            certain: false,
        };
    }
    if std::str::from_utf8(bytes).is_ok() {
        return Detection {
            charset: Some(Charset::Utf8),
            note: "字节符合 UTF-8，但无 BOM；仍请核对文本预览。".into(),
            certain: false,
        };
    }
    let mut detector = EncodingDetector::new();
    detector.feed(bytes, true);
    let (guess, assessed) = detector.guess_assess(None, false);
    let charset = map_guess(guess);
    Detection {
        charset,
        note: match charset {
            Some(kind) => format!(
                "启发式推测为 {}（{}）；不是确定检测，必须核对文字。",
                kind.label(),
                if assessed {
                    "候选得分领先"
                } else {
                    "证据较弱"
                }
            ),
            None => format!("推测为 {}，当前未支持；请选择源编码。", guess.name()),
        },
        certain: false,
    }
}

pub fn decode(bytes: &[u8], charset: Charset) -> Result<String> {
    ensure!(
        !bytes.is_empty() && bytes.len() <= MAX_INPUT,
        "输入需为非空且不超过 8 MiB"
    );
    if let Some(bom) = bom_kind(bytes) {
        ensure!(bom == charset, "文件 BOM 与选择的源编码不一致");
    }
    let content = if let Some(bom) = charset.unicode_bom() {
        bytes.strip_prefix(bom).unwrap_or(bytes)
    } else {
        bytes
    };
    if matches!(charset, Charset::Utf16Le | Charset::Utf16Be) {
        ensure!(content.len().is_multiple_of(2), "UTF-16 字节数必须为偶数");
    }
    let decoded = charset
        .encoding()
        .decode_without_bom_handling_and_without_replacement(content)
        .with_context(|| format!("{} 严格解码失败；请选择正确的源编码", charset.label()))?;
    ensure!(
        !decoded.chars().any(
            |ch| ch == '\0' || (ch.is_control() && !matches!(ch, '\r' | '\n' | '\t' | '\u{c}'))
        ),
        "文本含 NUL 或异常控制字符；可能是二进制文件或编码选择错误"
    );
    Ok(decoded.into_owned())
}

pub fn encode(text: &str, charset: Charset, bom: bool) -> Result<Vec<u8>> {
    ensure!(
        !bom || charset.unicode_bom().is_some(),
        "所选目标编码不支持 BOM"
    );
    let prefix = charset.unicode_bom().filter(|_| bom).unwrap_or_default();
    let result = match charset {
        Charset::Utf8 => {
            let length = prefix.len() + text.len();
            ensure!(length <= MAX_OUTPUT, OutputTooLarge);
            let mut output = Vec::with_capacity(length);
            output.extend_from_slice(prefix);
            output.extend_from_slice(text.as_bytes());
            output
        }
        Charset::Utf16Le | Charset::Utf16Be => {
            let length = prefix.len() + text.encode_utf16().count() * 2;
            ensure!(length <= MAX_OUTPUT, OutputTooLarge);
            let mut output = Vec::with_capacity(length);
            output.extend_from_slice(prefix);
            for unit in text.encode_utf16() {
                output.extend_from_slice(&if charset == Charset::Utf16Le {
                    unit.to_le_bytes()
                } else {
                    unit.to_be_bytes()
                });
            }
            output
        }
        _ => {
            let mut encoder = charset.encoding().new_encoder();
            // Reserve spare space for the largest encoded scalar. Some encoders need that
            // room even for a shorter final character at the exact output boundary.
            let capacity = encoder
                .max_buffer_length_from_utf8_without_replacement(text.len())
                .unwrap_or(MAX_OUTPUT + 4)
                .min(MAX_OUTPUT + 4);
            let mut output = Vec::with_capacity(capacity);
            match encoder
                .encode_from_utf8_to_vec_without_replacement(text, &mut output, true)
                .0
            {
                EncoderResult::InputEmpty => ensure!(output.len() <= MAX_OUTPUT, OutputTooLarge),
                EncoderResult::OutputFull => return Err(OutputTooLarge.into()),
                EncoderResult::Unmappable(_) => {
                    anyhow::bail!("目标编码无法无损表示全部字符，请改用 UTF-8 或其他编码")
                }
            }
            output
        }
    };
    ensure!(
        verify_roundtrip(&result, charset, text)?,
        "目标编码回读与原文不同，已拒绝导出"
    );
    Ok(result)
}

fn verify_roundtrip(bytes: &[u8], charset: Charset, text: &str) -> Result<bool> {
    let mut source = charset
        .unicode_bom()
        .and_then(|bom| bytes.strip_prefix(bom))
        .unwrap_or(bytes);
    if charset == Charset::Utf8 {
        return Ok(std::str::from_utf8(source).context("输出回读失败")? == text);
    }

    let mut decoder = charset.encoding().new_decoder_without_bom_handling();
    let mut remaining = text.as_bytes();
    let mut chunk = [0; 64 * 1024];
    loop {
        let (status, read, written) =
            decoder.decode_to_utf8_without_replacement(source, &mut chunk, true);
        let Some(suffix) = remaining.strip_prefix(&chunk[..written]) else {
            return Ok(false);
        };
        remaining = suffix;
        source = &source[read..];
        match status {
            DecoderResult::InputEmpty => return Ok(remaining.is_empty() && source.is_empty()),
            DecoderResult::OutputFull => ensure!(read > 0 || written > 0, "输出回读失败"),
            DecoderResult::Malformed(_, _) => anyhow::bail!("输出回读失败"),
        }
    }
}

impl Charset {
    pub fn from_slug(value: &str) -> Option<Self> {
        Self::ALL
            .into_iter()
            .find(|charset| charset.slug() == value)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn native_charsets_decode_and_roundtrip_without_replacement() {
        for (kind, text) in [
            (Charset::Utf8, "中文 😀\r\n"),
            (Charset::Utf16Le, "中文 😀\r\n"),
            (Charset::Utf16Be, "中文 😀\r\n"),
            (Charset::Gb18030, "测试订单\r\n"),
            (Charset::Big5, "繁體中文\r\n"),
            (Charset::ShiftJis, "日本語\r\n"),
            (Charset::Windows1252, "Café\r\n"),
        ] {
            let bytes = encode(text, kind, false).unwrap();
            assert_eq!(decode(&bytes, kind).unwrap(), text);
            assert_eq!(Charset::from_slug(kind.slug()), Some(kind));
        }
    }
    #[test]
    fn bom_and_guesses_have_different_certainty() {
        assert!(detect(b"\xff\xfeA\0").certain);
        assert!(!detect(b"plain ASCII").certain);
        assert_eq!(detect(b"A\0B\0").charset, Some(Charset::Utf16Le));
        assert!(!detect(b"A\0B\0").certain);
    }
    #[test]
    fn strict_validation_rejects_loss_and_wrong_source() {
        assert!(decode(b"\xff\xfeA\0", Charset::Utf8).is_err());
        assert!(decode(b"\xff\xfeA", Charset::Utf16Le).is_err());
        assert!(decode(b"a\0b", Charset::Utf8).is_err());
        assert!(decode(b"a\x01b", Charset::Utf8).is_err());
        assert!(encode("中文", Charset::Windows1252, false).is_err());
        assert!(Charset::from_slug("auto").is_none());
    }
}
