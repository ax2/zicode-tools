//! Shared deterministic numeric five-field Cron preview. No ambient clock.
use anyhow::{Context, Result, ensure};
use chrono::{DateTime, Datelike, Duration, FixedOffset, TimeZone};
use serde_json::{Value, json};
use std::collections::BTreeSet;
fn pretty(value: &Value) -> Result<String> {
    let text = serde_json::to_string_pretty(value)?;
    ensure!(
        text.len() <= 8 * 1024 * 1024,
        "结果超过 8 MiB，请缩小输入范围"
    );
    Ok(text)
}

fn cron_field(text: &str, min: u32, max: u32, sunday: bool) -> Result<BTreeSet<u32>> {
    let mut set = BTreeSet::new();
    for part in text.split(',') {
        let (range, step) = if let Some((range, step)) = part.split_once('/') {
            let step: u32 = step.parse().context("Cron 步长必须为正整数")?;
            ensure!(step > 0 && step <= max + 1, "Cron 步长越界");
            (range, step)
        } else {
            (part, 1)
        };
        let (start, end) = if range == "*" {
            (min, max)
        } else if let Some((a, b)) = range.split_once('-') {
            (
                a.parse::<u32>().context("Cron 范围无效")?,
                b.parse::<u32>().context("Cron 范围无效")?,
            )
        } else {
            let n = range
                .parse::<u32>()
                .context("Cron 仅支持数字、*、范围、列表和步长")?;
            (n, if part.contains('/') { max } else { n })
        };
        ensure!(
            start >= min && start <= end && end <= max,
            "Cron 数值应在 {min}..={max} 内且范围不能倒置"
        );
        for n in (start..=end).step_by(step as usize) {
            set.insert(if sunday && n == 7 { 0 } else { n });
        }
    }
    Ok(set)
}

pub fn preview(input: &str, reference: &str) -> Result<String> {
    ensure!(
        input.len() <= 1024 && reference.len() <= 100,
        "Cron 或参考时间过长"
    );
    let parts: Vec<_> = input.split_whitespace().collect();
    ensure!(
        parts.len() == 5,
        "请输入 5 个字段：分 时 日 月 周；不支持秒、年、L/W/# 或月份名称"
    );
    let minutes = cron_field(parts[0], 0, 59, false)?;
    let hours = cron_field(parts[1], 0, 23, false)?;
    let days = cron_field(parts[2], 1, 31, false)?;
    let months = cron_field(parts[3], 1, 12, false)?;
    let weekdays = cron_field(parts[4], 0, 7, true)?;
    let reference: DateTime<FixedOffset> = DateTime::parse_from_rfc3339(reference.trim())
        .context("参考时间需为 RFC3339，例如 2026-09-26T09:00:00+08:00")?;
    let mut result = Vec::new();
    for offset in 0..=366 * 5 {
        let date = reference
            .date_naive()
            .checked_add_signed(Duration::days(offset))
            .context("日期超出支持范围")?;
        if !months.contains(&date.month()) {
            continue;
        }
        let dom = days.contains(&date.day());
        let dow = weekdays.contains(&date.weekday().num_days_from_sunday());
        let matches = if parts[2].starts_with('*') || parts[4].starts_with('*') {
            dom && dow
        } else {
            dom || dow
        };
        if !matches {
            continue;
        }
        for hour in &hours {
            for minute in &minutes {
                let naive = date.and_hms_opt(*hour, *minute, 0).context("日期无效")?;
                let time = reference
                    .offset()
                    .from_local_datetime(&naive)
                    .single()
                    .context("日期超出范围")?;
                if time > reference {
                    result.push(time.to_rfc3339());
                }
                if result.len() == 10 {
                    return pretty(
                        &json!({"reference":reference.to_rfc3339(),"timezone":"固定 UTC 偏移，不模拟夏令时","next":result}),
                    );
                }
            }
        }
    }
    ensure!(
        !result.is_empty(),
        "未来 5 年内没有匹配时间，请检查日期组合"
    );
    pretty(
        &json!({"reference":reference.to_rfc3339(),"timezone":"固定 UTC 偏移，不模拟夏令时","note":"仅列出未来 5 年内的匹配","next":result}),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    fn next(expression: &str, reference: &str) -> Value {
        serde_json::from_str(&preview(expression, reference).unwrap()).unwrap()
    }
    #[test]
    fn weekdays_offsets_and_exclusive_reference() {
        let report = next("*/15 9-10 * * 1-5", "2026-09-25T10:45:00+08:00");
        assert_eq!(report["next"][0], "2026-09-28T09:00:00+08:00");
        assert_eq!(report["next"].as_array().unwrap().len(), 10);
        assert_eq!(
            next("* * * * *", "2026-01-01T00:00:59.999+05:45")["next"][0],
            "2026-01-01T00:01:00+05:45"
        );
    }
    #[test]
    fn leap_days_and_impossible_dates_keep_five_year_horizon() {
        let report = next("0 0 29 2 *", "2026-01-01T00:00:00Z");
        assert_eq!(report["next"][0], "2028-02-29T00:00:00+00:00");
        assert!(report["note"].is_string());
        assert!(preview("0 0 31 2 *", "2026-01-01T00:00:00Z").is_err());
    }
    #[test]
    fn ranges_lists_sunday_alias_and_dom_dow_union() {
        assert_eq!(
            next("0 0 * * 0", "2026-01-01T00:00:00Z"),
            next("0 0 * * 7", "2026-01-01T00:00:00Z")
        );
        assert_eq!(
            next("5/20 0 * * *", "2026-01-01T00:05:00Z")["next"][0],
            "2026-01-01T00:25:00+00:00"
        );
        assert_eq!(
            next("0 0 1 * 1", "2026-01-01T00:00:00Z")["next"][0],
            "2026-01-05T00:00:00+00:00"
        );
        assert_eq!(
            next("0,30 9-10 * * 1-5", "2026-09-25T10:30:00+08:00")["next"][0],
            "2026-09-28T09:00:00+08:00"
        );
    }
    #[test]
    fn rejects_invalid_fields_and_ambient_time() {
        for expression in [
            "",
            "0 0 * *",
            "0 0 * * * *",
            "*/0 * * * *",
            "60 * * * *",
            "0 24 * * *",
            "0 0 * 13 *",
            "0 0 * * 8",
            "0 0 0 * *",
            "0 0 1-0 * *",
            "0 0 * JAN *",
            "0 0 L * *",
            "0 0 * * MON",
            "0,,2 * * * *",
        ] {
            assert!(
                preview(expression, "2026-01-01T00:00:00Z").is_err(),
                "{expression}"
            );
        }
        for reference in ["", "now", "2026-01-01T00:00:00", "2026-02-30T00:00:00Z"] {
            assert!(preview("* * * * *", reference).is_err());
        }
        assert!(preview(&"*".repeat(1025), "2026-01-01T00:00:00Z").is_err());
    }
}
