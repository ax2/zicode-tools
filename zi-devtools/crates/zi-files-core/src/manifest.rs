//! Path-free SHA256SUMS parsing shared by native and plugin adapters.
//! Opening files and enforcing directory/symlink boundaries remain with the host.
use std::collections::HashSet;

pub const MAX_FILES: usize = 64;
pub const MAX_MANIFEST: usize = 32 * 1024;

pub fn safe_name(name: &str) -> Result<(), &'static str> {
    if name.is_empty() || name == "." || name == ".." || name.ends_with(['.', ' ']) {
        return Err("文件名为空或无效");
    }
    if name.chars().any(|c| {
        c.is_control() || matches!(c, '/' | '\\' | ':' | '<' | '>' | '"' | '|' | '?' | '*')
    }) {
        return Err("清单只允许 Windows 普通文件名，不允许路径分隔符或保留字符");
    }
    let stem = name
        .split('.')
        .next()
        .unwrap_or_default()
        .to_ascii_uppercase();
    if matches!(stem.as_str(), "CON" | "PRN" | "AUX" | "NUL")
        || ((stem.starts_with("COM") || stem.starts_with("LPT"))
            && stem.len() == 4
            && stem.as_bytes()[3].is_ascii_digit()
            && stem.as_bytes()[3] != b'0')
    {
        return Err("清单不允许 Windows 设备名");
    }
    Ok(())
}

pub fn parse(text: &str) -> Result<Vec<(String, String)>, String> {
    if text.len() > MAX_MANIFEST {
        return Err("清单超过 32 KiB".into());
    }
    let mut entries = Vec::new();
    let mut seen = HashSet::new();
    for (i, line) in text.lines().enumerate() {
        if line.trim().is_empty() {
            continue;
        }
        let (hash, name) = line
            .split_once("  ")
            .ok_or_else(|| format!("第 {} 行不是 SHA256SUMS 格式", i + 1))?;
        if hash.len() != 64 || !hash.bytes().all(|b| b.is_ascii_hexdigit()) {
            return Err(format!("第 {} 行 SHA-256 摘要无效", i + 1));
        }
        safe_name(name).map_err(|_| format!("第 {} 行文件名无效", i + 1))?;
        if !seen.insert(name.to_lowercase()) {
            return Err(format!("清单有重复文件名：{name}"));
        }
        entries.push((hash.to_ascii_lowercase(), name.to_owned()));
        if entries.len() > MAX_FILES {
            return Err("清单最多 64 个文件".into());
        }
    }
    if entries.is_empty() {
        return Err("清单为空".into());
    }
    Ok(entries)
}

/// Formats already-computed SHA-256 values; the caller controls all file access.
pub fn format(entries: &[(String, String)]) -> Result<String, String> {
    if entries.is_empty() || entries.len() > MAX_FILES {
        return Err("请选择 1–64 个文件".into());
    }
    let mut seen = HashSet::new();
    let mut lines = Vec::with_capacity(entries.len());
    for (hash, name) in entries {
        safe_name(name).map_err(str::to_owned)?;
        if hash.len() != 64 || !hash.bytes().all(|byte| byte.is_ascii_hexdigit()) {
            return Err("SHA-256 摘要无效".into());
        }
        if !seen.insert(name.to_lowercase()) {
            return Err(format!("文件名重复：{name}"));
        }
        lines.push(format!("{}  {}", hash.to_ascii_lowercase(), name));
    }
    lines.sort_by_key(|line| line.to_lowercase());
    let text = format!("{}\n", lines.join("\n"));
    if text.len() > MAX_MANIFEST {
        return Err("生成的清单超过 32 KiB".into());
    }
    Ok(text)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn accepts_names_and_normalizes_digest_without_opening_files() {
        let text = format!(
            "{}  文件 A.txt\r\n\n{}  second.bin\n",
            "A".repeat(64),
            "b".repeat(64)
        );
        assert_eq!(
            parse(&text).unwrap(),
            vec![
                ("a".repeat(64), "文件 A.txt".into()),
                ("b".repeat(64), "second.bin".into())
            ]
        );
    }
    #[test]
    fn format_is_deterministic_and_round_trips_with_parser() {
        let entries = vec![
            ("b".repeat(64), "second.txt".into()),
            ("A".repeat(64), "first.txt".into()),
        ];
        let text = format(&entries).unwrap();
        assert_eq!(
            parse(&text).unwrap(),
            vec![
                ("a".repeat(64), "first.txt".into()),
                ("b".repeat(64), "second.txt".into())
            ]
        );
        assert!(format(&[("a".repeat(64), "../secret".into())]).is_err());
        assert!(format(&[("short".into(), "a.txt".into())]).is_err());
    }
    #[test]
    fn rejects_traversal_devices_duplicate_names_and_limits() {
        for name in [
            "../secret",
            "sub/file",
            "C:\\secret",
            "a\rfile",
            "CON.txt",
            "LPT1",
            "name. ",
            "a?.txt",
        ] {
            assert!(parse(&format!("{}  {name}\n", "0".repeat(64))).is_err());
        }
        assert!(
            parse(&format!(
                "{}  File\n{}  file\n",
                "a".repeat(64),
                "b".repeat(64)
            ))
            .is_err()
        );
        assert!(parse(&"x".repeat(MAX_MANIFEST + 1)).is_err());
        assert!(parse("\n").is_err());
        assert!(
            parse(
                &(0..65)
                    .map(|i| format!("{}  {i}.txt\n", "a".repeat(64)))
                    .collect::<String>()
            )
            .is_err()
        );
    }
}
