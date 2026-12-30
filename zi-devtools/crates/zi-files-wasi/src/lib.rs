//! Path-free report construction shared by native fixtures and the WASI adapter.
use serde::Deserialize;
use serde_json::{Value, json};
use zi_files_core::FileHashes;

pub const PLUGIN: &str = "com.zicode.devtools.files";
pub const CAPABILITY: &str = "devtools.files.hash";
pub const MAX_BYTES: usize = 32 * 1024 * 1024;
pub const MAX_FILES: usize = 4;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Options {
    #[serde(default)]
    pub expected: String,
}
impl Options {
    pub fn parse(input: Value) -> Result<Self, &'static str> {
        let options: Self = serde_json::from_value(input).map_err(|_| "INVALID_REQUEST")?;
        let expected = options.expected.trim();
        if !expected.is_empty()
            && (!matches!(expected.len(), 64 | 128)
                || !expected.bytes().all(|byte| byte.is_ascii_hexdigit()))
        {
            return Err("INVALID_EXPECTED_DIGEST");
        }
        Ok(options)
    }
    pub fn result(&self, index: usize, bytes: u64, hashes: FileHashes) -> Value {
        let expected = self.expected.trim();
        let matches = if expected.is_empty() {
            Value::Null
        } else {
            Value::Bool(if expected.len() == 64 {
                expected.eq_ignore_ascii_case(&hashes.sha256)
            } else {
                expected.eq_ignore_ascii_case(&hashes.sha512)
            })
        };
        json!({"index":index,"bytes":bytes,"sha256":hashes.sha256,"sha512":hashes.sha512,"matches":matches})
    }
}
pub fn report(files: Vec<Value>) -> Value {
    json!({"ok":true,"schemaVersion":2,"material":"file-integrity-report-list","files":files})
}
pub fn error(code: &'static str) -> Value {
    json!({"ok":false,"error":{"code":code,"message":"文件校验未完成；原文件未修改。"}})
}

#[cfg(test)]
mod tests {
    use super::*;
    use zi_files_core::FileHasher;
    #[test]
    fn compares_either_digest_and_reports_nonmatches_without_paths() {
        let mut hash = FileHasher::default();
        hash.update(b"abc");
        let hashes = hash.finish();
        let expected = hashes.sha512.to_uppercase();
        let option = Options::parse(json!({"expected":expected})).unwrap();
        let result = option.result(0, 3, hashes);
        assert_eq!(result["matches"], true);
        assert!(result.get("path").is_none());
        let mut hash = FileHasher::default();
        hash.update(b"different");
        assert_eq!(option.result(1, 9, hash.finish())["matches"], false);
    }
    #[test]
    fn rejects_unknown_options_and_invalid_expected_digest() {
        assert!(Options::parse(json!({"expected":"abc"})).is_err());
        assert!(Options::parse(json!({"expected":"x".repeat(64)})).is_err());
        assert!(Options::parse(json!({"unexpected":true})).is_err());
        assert!(Options::parse(json!({})).is_ok());
    }
}
