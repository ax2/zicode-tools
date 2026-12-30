//! Operations over explicitly supplied bytes; no paths, environment or network access.
use serde::Deserialize;
use serde_json::{Value, json};
use zi_encoding_core::{Charset, OutputTooLarge, decode, detect, encode};

pub const PLUGIN_ID: &str = "com.zicode.devtools.encoding";
pub const INSPECT: &str = "devtools.encoding.inspect";
pub const TO_UTF8: &str = "devtools.encoding.to_utf8";
pub const CONVERT: &str = "devtools.encoding.convert";
pub const MAX_INSPECT_BYTES: usize = zi_encoding_core::MAX_INPUT;
const MAX_CONVERT_BYTES: usize = zi_encoding_core::MAX_INPUT;

#[derive(Clone, Debug, serde::Serialize)]
pub struct Failure {
    pub code: &'static str,
    pub message: &'static str,
}
pub fn failure(code: &'static str) -> Failure {
    Failure {
        code,
        message: match code {
            "EMPTY_RESOURCE" => "请选择非空文件。",
            "INPUT_TOO_LARGE" => "文件编码转换最多处理 8 MiB。",
            "OUTPUT_TOO_LARGE" => "转换输出超过 16 MiB；未生成输出。",
            "INVALID_BOM" => "只有 UTF-8 和 UTF-16 目标支持 BOM。",
            "INSPECT_INPUT_TOO_LARGE" => "编码检查最多处理 8 MiB。",
            "DECODE_FAILED" => "源编码与BOM不符，或无法严格解码；请核对编码，未生成输出。",
            "ENCODE_FAILED" => "无法无损生成UTF-8；未生成输出。",
            "RESOURCE_READ_FAILED" => "已授权资源不可读或发生变化，请重新选择。",
            "OUTPUT_FAILED" => "无法生成派生文件；原文件未改动。",
            _ => "请求、参数或资源描述无效。",
        },
    }
}
pub fn error_value(error: Failure) -> Value {
    json!({"ok":false,"error":error})
}

pub enum Operation {
    Inspect,
    ToUtf8 {
        source: Charset,
        bom: bool,
    },
    Convert {
        source: Charset,
        target: Charset,
        bom: bool,
    },
}
impl Operation {
    pub fn validate_length(&self, length: usize) -> Result<(), Failure> {
        if length == 0 {
            return Err(failure("EMPTY_RESOURCE"));
        }
        match self {
            Self::Inspect if length > MAX_INSPECT_BYTES => Err(failure("INSPECT_INPUT_TOO_LARGE")),
            Self::ToUtf8 { .. } | Self::Convert { .. } if length > MAX_CONVERT_BYTES => {
                Err(failure("INPUT_TOO_LARGE"))
            }
            _ => Ok(()),
        }
    }
}

pub struct Outcome {
    pub report: Value,
    pub output: Option<Vec<u8>>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Utf8Conversion {
    source_encoding: String,
    #[serde(default)]
    bom: bool,
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Conversion {
    source_encoding: String,
    target_encoding: String,
    #[serde(default)]
    bom: bool,
}

pub fn operation(capability: &str, input: Value) -> Result<Operation, Failure> {
    match capability {
        INSPECT if input.as_object().is_some_and(serde_json::Map::is_empty) => {
            Ok(Operation::Inspect)
        }
        TO_UTF8 => {
            let request: Utf8Conversion =
                serde_json::from_value(input).map_err(|_| failure("INVALID_REQUEST"))?;
            let source = Charset::from_slug(&request.source_encoding)
                .ok_or_else(|| failure("INVALID_REQUEST"))?;
            Ok(Operation::ToUtf8 {
                source,
                bom: request.bom,
            })
        }
        CONVERT => {
            let request: Conversion =
                serde_json::from_value(input).map_err(|_| failure("INVALID_REQUEST"))?;
            let source = Charset::from_slug(&request.source_encoding)
                .ok_or_else(|| failure("INVALID_REQUEST"))?;
            let target = Charset::from_slug(&request.target_encoding)
                .ok_or_else(|| failure("INVALID_REQUEST"))?;
            if request.bom && target.unicode_bom().is_none() {
                return Err(failure("INVALID_BOM"));
            }
            Ok(Operation::Convert {
                source,
                target,
                bom: request.bom,
            })
        }
        _ => Err(failure("INVALID_REQUEST")),
    }
}
pub fn process(bytes: &[u8], operation: Operation) -> Result<Outcome, Failure> {
    operation.validate_length(bytes.len())?;
    match operation {
        Operation::Inspect => {
            let detection = detect(bytes);
            let text = detection
                .charset
                .and_then(|source| decode(bytes, source).ok());
            Ok(Outcome {
                report: json!({"ok":true,"operation":"inspect","sourceByteCount":bytes.len(),
                "encoding":detection.charset.map_or("unknown",Charset::slug),
                "encodingLabel":detection.charset.map_or("未确定",Charset::label),"certain":detection.certain,
                "note":detection.note,"strictlyDecodable":text.is_some(),
                "preview":text.as_deref().unwrap_or("").chars().take(256).collect::<String>()}),
                output: None,
            })
        }
        Operation::ToUtf8 { source, bom } => convert(bytes, source, Charset::Utf8, bom, "to_utf8"),
        Operation::Convert {
            source,
            target,
            bom,
        } => convert(bytes, source, target, bom, "convert"),
    }
}

fn convert(
    bytes: &[u8],
    source: Charset,
    target: Charset,
    bom: bool,
    operation: &str,
) -> Result<Outcome, Failure> {
    let text = decode(bytes, source).map_err(|_| failure("DECODE_FAILED"))?;
    let output = encode(&text, target, bom).map_err(|error| {
        if error.is::<OutputTooLarge>() {
            failure("OUTPUT_TOO_LARGE")
        } else {
            failure("ENCODE_FAILED")
        }
    })?;
    let mut report = json!({"ok":true,"operation":operation,"sourceByteCount":bytes.len(),
        "sourceEncoding":source.slug(),"targetEncoding":target.slug(),"outputByteCount":output.len(),
        "bom":bom,"characterCount":text.chars().count(),"preview":text.chars().take(256).collect::<String>()});
    if operation == "convert" {
        use std::fmt::Write;
        let mut prefix = String::new();
        for byte in output.iter().take(64) {
            write!(prefix, "{byte:02x}").expect("writing to String cannot fail");
        }
        report["bytePreviewHex"] = json!(prefix);
    }
    Ok(Outcome {
        report,
        output: Some(output),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn conversion_reuses_every_native_charset_and_preserves_exact_newlines() {
        for (source, text) in [
            (Charset::Utf8, "中文 😀\r\n"),
            (Charset::Utf16Le, "中文 😀\r\n"),
            (Charset::Utf16Be, "中文 😀\r\n"),
            (Charset::Gb18030, "测试订单\r\n"),
            (Charset::Big5, "繁體中文\r\n"),
            (Charset::ShiftJis, "日本語\r\n"),
            (Charset::Windows1252, "Café\r\n"),
        ] {
            let input = encode(text, source, false).unwrap();
            let result = process(&input, Operation::ToUtf8 { source, bom: false }).unwrap();
            assert_eq!(result.output.unwrap(), text.as_bytes());
        }
    }
    #[test]
    fn boundary_and_bom_are_explicit() {
        let input = vec![b'a'; MAX_CONVERT_BYTES];
        let result = process(
            &input,
            Operation::ToUtf8 {
                source: Charset::Utf8,
                bom: true,
            },
        )
        .unwrap();
        assert_eq!(result.output.unwrap().len(), MAX_CONVERT_BYTES + 3);
        assert_eq!(
            process(
                &vec![b'a'; MAX_CONVERT_BYTES + 1],
                Operation::ToUtf8 {
                    source: Charset::Utf8,
                    bom: false
                }
            )
            .err()
            .unwrap()
            .code,
            "INPUT_TOO_LARGE"
        );
        assert_eq!(
            process(
                b"\xff\xfeA\0",
                Operation::ToUtf8 {
                    source: Charset::Utf8,
                    bom: false
                }
            )
            .err()
            .unwrap()
            .code,
            "DECODE_FAILED"
        );
        assert_eq!(
            process(&[], Operation::Inspect).err().unwrap().code,
            "EMPTY_RESOURCE"
        );
    }
    #[test]
    fn conversion_honors_the_full_output_limit() {
        let input = vec![0xe9; MAX_CONVERT_BYTES];
        let output = process(
            &input,
            Operation::ToUtf8 {
                source: Charset::Windows1252,
                bom: false,
            },
        )
        .unwrap()
        .output
        .unwrap();
        assert_eq!(output.len(), zi_encoding_core::MAX_OUTPUT);
        assert_eq!(&output[..4], "éé".as_bytes());
        assert_eq!(
            process(
                &input,
                Operation::ToUtf8 {
                    source: Charset::Windows1252,
                    bom: true
                }
            )
            .err()
            .unwrap()
            .code,
            "OUTPUT_TOO_LARGE"
        );
    }

    #[test]
    fn max_size_inspection_checks_the_complete_file_beyond_the_preview() {
        let mut bytes = vec![b'a'; MAX_INSPECT_BYTES];
        bytes[..3].copy_from_slice(b"\xef\xbb\xbf");
        let result = process(&bytes, Operation::Inspect).unwrap();
        assert_eq!(result.report["sourceByteCount"], MAX_INSPECT_BYTES);
        assert_eq!(result.report["preview"].as_str().unwrap().len(), 256);
        assert_eq!(result.report["strictlyDecodable"], true);
        *bytes.last_mut().unwrap() = 0xff;
        let result = process(&bytes, Operation::Inspect).unwrap();
        assert_eq!(result.report["strictlyDecodable"], false);
        assert!(result.output.is_none());
        bytes.push(b'a');
        assert_eq!(
            process(&bytes, Operation::Inspect).err().unwrap().code,
            "INSPECT_INPUT_TOO_LARGE"
        );
    }

    #[test]
    fn inspect_is_read_only_and_rejects_ambiguous_or_corrupt_text_as_decodable() {
        let result = process(b"plain", Operation::Inspect).unwrap();
        assert_eq!(result.report["certain"], false);
        assert!(result.output.is_none());
        assert_eq!(
            process(b"\xff\xfeA", Operation::Inspect).unwrap().report["strictlyDecodable"],
            false
        );
        assert!(operation(CONVERT, json!({"sourceEncoding":"auto"})).is_err());
        assert!(operation(INSPECT, json!({"path":"C:/not-allowed"})).is_err());
        assert!(operation(CONVERT, json!({"sourceEncoding":"utf8","bom":1})).is_err());
    }
}
