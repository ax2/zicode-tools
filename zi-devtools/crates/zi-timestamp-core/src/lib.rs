//! Timestamp algorithms shared by the native system-local wrapper and explicit-zone WASI adapter.
use anyhow::{Context, Result, anyhow};
use chrono::{DateTime, FixedOffset, LocalResult, NaiveDateTime, Offset, TimeZone};
pub fn to_local<T: TimeZone>(input: &str, zone: &T) -> Result<String>
where
    T::Offset: std::fmt::Display,
{
    let raw: i64 = input.trim().parse().context("请输入整数时间戳")?;
    let seconds = if raw.unsigned_abs() > 10_000_000_000 {
        raw / 1_000
    } else {
        raw
    };
    match zone.timestamp_opt(seconds, 0) {
        LocalResult::Single(value) => {
            let format = if value.offset().fix().local_minus_utc() % 60 == 0 {
                "%Y-%m-%d %H:%M:%S %:z"
            } else {
                "%Y-%m-%d %H:%M:%S %::z"
            };
            Ok(value.format(format).to_string())
        }
        _ => Err(anyhow!("时间戳超出可转换范围")),
    }
}

// Chrono's percent-colon-z parser does not read its seconds-precision output.
// Accept only the exact numeric offset shapes that this tool can display.
fn parse_displayed(input: &str) -> Option<DateTime<FixedOffset>> {
    let (date, offset) = input.rsplit_once(' ')?;
    let (sign, digits) = if let Some(value) = offset.strip_prefix('+') {
        (1, value)
    } else {
        (-1, offset.strip_prefix('-')?)
    };
    if ![5, 8].contains(&digits.len()) {
        return None;
    }
    let parts: Vec<_> = digits.split(':').collect();
    if !(2..=3).contains(&parts.len())
        || parts
            .iter()
            .any(|part| part.len() != 2 || !part.bytes().all(|byte| byte.is_ascii_digit()))
    {
        return None;
    }
    let hour: i32 = parts[0].parse().ok()?;
    let minute: i32 = parts[1].parse().ok()?;
    let second: i32 = if parts.len() == 3 {
        parts[2].parse().ok()?
    } else {
        0
    };
    if hour > 23 || minute > 59 || second > 59 {
        return None;
    }
    let zone = FixedOffset::east_opt(sign * (hour * 3600 + minute * 60 + second))?;
    let naive = NaiveDateTime::parse_from_str(date, "%Y-%m-%d %H:%M:%S").ok()?;
    zone.from_local_datetime(&naive).single()
}

pub fn to_unix<T: TimeZone>(input: &str, zone: &T) -> Result<String> {
    let trimmed = input.trim();
    if let Ok(value) = DateTime::parse_from_rfc3339(trimmed) {
        return Ok(value.timestamp().to_string());
    }
    if let Some(value) = parse_displayed(trimmed) {
        return Ok(value.timestamp().to_string());
    }
    let naive = NaiveDateTime::parse_from_str(trimmed, "%Y-%m-%d %H:%M:%S")
        .context("请输入 YYYY-MM-DD HH:MM:SS 或 RFC 3339 时间")?;
    match zone.from_local_datetime(&naive) {
        LocalResult::Single(value) => Ok(value.timestamp().to_string()),
        LocalResult::Ambiguous(_, _) => Err(anyhow!("该本地时间处于时区切换歧义区间")),
        LocalResult::None => Err(anyhow!("该本地时间不存在")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use chrono::Utc;
    use chrono_tz::{America::New_York, Asia::Shanghai, UTC};
    #[test]
    fn epoch_and_original_auto_unit_boundary() {
        assert_eq!(to_local("0", &UTC).unwrap(), "1970-01-01 00:00:00 +00:00");
        assert_eq!(
            to_local("0", &Shanghai).unwrap(),
            "1970-01-01 08:00:00 +08:00"
        );
        assert_eq!(to_local("-1", &UTC).unwrap(), "1969-12-31 23:59:59 +00:00");
        assert_eq!(
            to_local("10000000000", &UTC).unwrap(),
            "2286-11-20 17:46:40 +00:00"
        );
        assert_eq!(
            to_local("10000000001", &UTC).unwrap(),
            to_local("10000000", &UTC).unwrap()
        );
        assert_eq!(
            to_local("-10000000001", &UTC).unwrap(),
            to_local("-10000000", &UTC).unwrap()
        );
        assert!(to_local(&i64::MIN.to_string(), &UTC).is_err());
        assert!(to_local(&i64::MAX.to_string(), &UTC).is_err());
    }
    #[test]
    fn explicit_offsets_and_naive_zone_interpretation() {
        assert_eq!(
            to_unix("1970-01-01T08:00:00+08:00", &New_York).unwrap(),
            "0"
        );
        assert_eq!(to_unix("1970-01-01 08:00:00", &Shanghai).unwrap(), "0");
        assert!(to_unix("2026-02-30 00:00:00", &UTC).is_err());
        for offset in [
            "+24:00",
            "+00:60",
            "+00:00:60",
            "+0:00",
            "+00:00:00:00",
            "+AA:00",
        ] {
            assert!(to_unix(&format!("1970-01-01 00:00:00 {offset}"), &UTC).is_err());
        }
    }
    #[test]
    fn daylight_saving_gaps_and_folds_require_explicit_offset() {
        assert!(
            to_unix("2026-03-08 02:30:00", &New_York)
                .unwrap_err()
                .to_string()
                .contains("不存在")
        );
        assert!(
            to_unix("2026-11-01 01:30:00", &New_York)
                .unwrap_err()
                .to_string()
                .contains("歧义")
        );
        let first: i64 = to_unix("2026-11-01T01:30:00-04:00", &New_York)
            .unwrap()
            .parse()
            .unwrap();
        let second: i64 = to_unix("2026-11-01T01:30:00-05:00", &New_York)
            .unwrap()
            .parse()
            .unwrap();
        assert_eq!(second - first, 3600);
    }
    #[test]
    fn displayed_values_convert_back_to_seconds() {
        let historical = to_local("-2208988800", &chrono_tz::Europe::Paris).unwrap();
        assert_eq!(historical, "1900-01-01 00:09:21 +00:09:21");
        assert_eq!(to_unix(&historical, &UTC).unwrap(), "-2208988800");
        let local = to_local("0", &Shanghai).unwrap();
        assert_eq!(to_unix(&local, &New_York).unwrap(), "0");
    }
    #[test]
    fn extreme_representable_timestamp_does_not_panic() {
        let value = (DateTime::<Utc>::MAX_UTC.timestamp() * 1000).to_string();
        let result = std::panic::catch_unwind(|| to_local(&value, &Shanghai));
        assert!(result.is_ok());
        assert!(result.unwrap().is_ok());
    }
}
