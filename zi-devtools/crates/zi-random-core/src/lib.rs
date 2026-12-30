//! Shared secure and explicitly non-secure reproducible string generation.
use serde::{Deserialize, Serialize};
#[derive(Clone, Debug, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct Settings {
    pub length: usize,
    pub count: usize,
    pub alphabet: String,
    pub seed: u64,
}
impl Default for Settings {
    fn default() -> Self {
        Self {
            length: 24,
            count: 5,
            alphabet: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_".into(),
            seed: 42,
        }
    }
}
#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    InvalidInput(&'static str),
    EntropyUnavailable,
}
impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::InvalidInput(message) => f.write_str(message),
            Self::EntropyUnavailable => f.write_str("安全随机源不可用，未生成结果"),
        }
    }
}
impl std::error::Error for Error {}
pub fn from_json(input: &str, seeded: bool) -> Result<String, Error> {
    let settings: Settings = serde_json::from_str(input).map_err(|_| {
        Error::InvalidInput("请输入 JSON 参数：length、count、alphabet、seed（均可省略）")
    })?;
    generate(&settings, seeded)
}
pub fn generate(settings: &Settings, seeded: bool) -> Result<String, Error> {
    generate_with(settings, seeded, |bytes| {
        getrandom::fill(bytes).map_err(|_| ())
    })
}
fn generate_with(
    settings: &Settings,
    seeded: bool,
    mut fill: impl FnMut(&mut [u8]) -> Result<(), ()>,
) -> Result<String, Error> {
    if !(1..=256).contains(&settings.length) || !(1..=100).contains(&settings.count) {
        return Err(Error::InvalidInput("length 范围 1–256；count 范围 1–100"));
    }
    // Keep the original scalar ordering without building tree nodes for repeated input.
    let mut chars = Vec::new();
    for c in settings.alphabet.chars() {
        if let Err(index) = chars.binary_search(&c) {
            chars.insert(index, c);
            if chars.len() > 256 {
                return Err(Error::InvalidInput(
                    "字符集去重后需包含 2–256 个非空白、非控制字符",
                ));
            }
        }
    }
    if !(2..=256).contains(&chars.len())
        || chars.iter().any(|c| c.is_control() || c.is_whitespace())
    {
        return Err(Error::InvalidInput(
            "字符集去重后需包含 2–256 个非空白、非控制字符",
        ));
    }
    let mut state = settings.seed;
    let mut rows = Vec::with_capacity(settings.count);
    let mut entropy = [0u8; 1024];
    let mut cursor = entropy.len();
    let limit = 256 - (256 % chars.len());
    for _ in 0..settings.count {
        let mut value = String::with_capacity(settings.length * 4);
        for _ in 0..settings.length {
            let index = if seeded {
                state = state.wrapping_add(0x9e3779b97f4a7c15);
                let mut z = state;
                z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
                z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
                ((z ^ (z >> 31)) % chars.len() as u64) as usize
            } else {
                loop {
                    if cursor == entropy.len() {
                        fill(&mut entropy).map_err(|_| Error::EntropyUnavailable)?;
                        cursor = 0
                    }
                    let byte = entropy[cursor] as usize;
                    cursor += 1;
                    if byte < limit {
                        break byte % chars.len();
                    }
                }
            };
            value.push(chars[index]);
        }
        rows.push(value)
    }
    #[derive(Serialize)]
    struct Output {
        mode: &'static str,
        values: Vec<String>,
    }
    let text = serde_json::to_string_pretty(&Output {
        mode: if seeded {
            "可复现测试数据；不得用作密码或令牌"
        } else {
            "操作系统安全随机；seed 不参与生成"
        },
        values: rows,
    })
    .expect("fixed JSON types");
    if text.len() > 8 * 1024 * 1024 {
        return Err(Error::InvalidInput("结果超过 8 MiB，请缩小输入范围"));
    }
    Ok(text)
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn seeded_mode_preserves_original_splitmix_vectors() {
        let settings = Settings {
            length: 8,
            count: 2,
            alphabet: "cbaabc".into(),
            seed: 42,
        };
        let one = generate_with(&settings, true, |_| {
            panic!("seeded must not request entropy")
        })
        .unwrap();
        assert_eq!(one, generate(&settings, true).unwrap());
        let value: serde_json::Value = serde_json::from_str(&one).unwrap();
        assert_eq!(value["values"][0], "bbaababc");
    }
    #[test]
    fn rejection_sampling_skips_bias_tail_and_secure_ignores_seed() {
        let mut settings = Settings {
            length: 6,
            count: 1,
            alphabet: "cba".into(),
            seed: 0,
        };
        let fill = |bytes: &mut [u8]| {
            for (i, b) in bytes.iter_mut().enumerate() {
                *b = [255, 0, 1, 2][i % 4]
            }
            Ok(())
        };
        let one = generate_with(&settings, false, fill).unwrap();
        settings.seed = u64::MAX;
        assert_eq!(one, generate_with(&settings, false, fill).unwrap());
        let value: serde_json::Value = serde_json::from_str(&one).unwrap();
        assert_eq!(value["values"][0], "abcabc");
    }
    #[test]
    fn entropy_failure_returns_no_partial_result() {
        let settings = Settings::default();
        assert_eq!(
            generate_with(&settings, false, |_| Err(())),
            Err(Error::EntropyUnavailable)
        );
        let settings = Settings {
            length: 256,
            count: 5,
            ..settings
        };
        let mut fills = 0;
        assert_eq!(
            generate_with(&settings, false, |bytes| {
                fills += 1;
                bytes.fill(0);
                if fills == 1 { Ok(()) } else { Err(()) }
            }),
            Err(Error::EntropyUnavailable)
        );
        assert_eq!(fills, 2);
    }
    #[test]
    fn complete_bounds_and_unicode_alphabets() {
        let settings = Settings {
            length: 256,
            count: 100,
            alphabet: (0x1f600..0x1f700)
                .map(|v| char::from_u32(v).unwrap())
                .collect(),
            seed: u64::MAX,
        };
        let value: serde_json::Value =
            serde_json::from_str(&generate(&settings, true).unwrap()).unwrap();
        assert_eq!(value["values"].as_array().unwrap().len(), 100);
        for row in value["values"].as_array().unwrap() {
            assert_eq!(row.as_str().unwrap().chars().count(), 256)
        }
    }
    #[test]
    fn invalid_settings_do_not_request_entropy() {
        for settings in [
            Settings {
                length: 0,
                ..Settings::default()
            },
            Settings {
                count: 101,
                ..Settings::default()
            },
            Settings {
                alphabet: "a".into(),
                ..Settings::default()
            },
            Settings {
                alphabet: "a ".into(),
                ..Settings::default()
            },
            Settings {
                alphabet: (0x400..0x501).map(|v| char::from_u32(v).unwrap()).collect(),
                ..Settings::default()
            },
        ] {
            assert!(generate_with(&settings, false, |_| panic!()).is_err())
        }
        assert!(from_json(r#"{"lenght":10}"#, true).is_err());
    }
}
