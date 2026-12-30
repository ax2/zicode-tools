//! Shared IANA conversion for ZiDevTools and the Studio Worker.
use chrono::{DateTime, LocalResult, NaiveDateTime, Offset, TimeZone, Utc};
pub use chrono_tz::{IANA_TZDB_VERSION, Tz};

pub fn parse_local_time(value: &str) -> Result<NaiveDateTime, String> {
    NaiveDateTime::parse_from_str(value, "%Y-%m-%d %H:%M")
        .or_else(|_| NaiveDateTime::parse_from_str(value, "%Y-%m-%d %H:%M:%S"))
        .map_err(|_| "时间格式应为 YYYY-MM-DD HH:MM[:SS]".to_owned())
}

pub const MAX_TARGET_ZONES: usize = 8;
const SEARCH_GAP_MINUTES: i64 = 24 * 60;

fn nearest_valid_minute(zone: Tz, local: NaiveDateTime, direction: i64) -> Option<NaiveDateTime> {
    let at_distance = |minutes: i64| {
        let candidate = if direction < 0 {
            local.checked_sub_signed(chrono::Duration::minutes(minutes))
        } else {
            local.checked_add_signed(chrono::Duration::minutes(minutes))
        }?;
        (!matches!(zone.from_local_datetime(&candidate), LocalResult::None)).then_some(candidate)
    };

    let mut invalid_distance = 0;
    let mut valid_distance = 1;
    while valid_distance <= SEARCH_GAP_MINUTES && at_distance(valid_distance).is_none() {
        invalid_distance = valid_distance;
        valid_distance = (valid_distance * 2).min(SEARCH_GAP_MINUTES + 1);
    }
    if valid_distance > SEARCH_GAP_MINUTES {
        valid_distance = SEARCH_GAP_MINUTES;
        at_distance(valid_distance)?;
    }

    while valid_distance - invalid_distance > 1 {
        let midpoint = invalid_distance + (valid_distance - invalid_distance) / 2;
        if at_distance(midpoint).is_some() {
            valid_distance = midpoint;
        } else {
            invalid_distance = midpoint;
        }
    }
    at_distance(valid_distance)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AmbiguousChoice {
    Earlier,
    Later,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum LocalTimeStatus {
    Unique(DateTime<Utc>),
    Ambiguous {
        earlier: DateTime<Utc>,
        later: DateTime<Utc>,
    },
    Nonexistent {
        previous_valid: Option<NaiveDateTime>,
        next_valid: Option<NaiveDateTime>,
    },
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ConversionRow {
    pub zone: Tz,
    pub local: String,
    pub offset: String,
    pub abbreviation: String,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Conversion {
    pub utc: DateTime<Utc>,
    pub source_zone: Tz,
    pub source_local: String,
    pub rows: Vec<ConversionRow>,
}

pub fn resolve_local_status(zone: Tz, local: NaiveDateTime) -> LocalTimeStatus {
    match zone.from_local_datetime(&local) {
        LocalResult::Single(value) => LocalTimeStatus::Unique(value.with_timezone(&Utc)),
        LocalResult::Ambiguous(first, second) => {
            let first = first.with_timezone(&Utc);
            let second = second.with_timezone(&Utc);
            LocalTimeStatus::Ambiguous {
                earlier: first.min(second),
                later: first.max(second),
            }
        }
        LocalResult::None => LocalTimeStatus::Nonexistent {
            previous_valid: nearest_valid_minute(zone, local, -1),
            next_valid: nearest_valid_minute(zone, local, 1),
        },
    }
}

pub fn format_source_offset(zone: Tz, utc: DateTime<Utc>) -> String {
    let value = utc.with_timezone(&zone);
    let pattern = if value.offset().fix().local_minus_utc() % 60 == 0 {
        "%:z"
    } else {
        "%::z"
    };
    value.format(pattern).to_string()
}

pub fn convert_local(
    local: NaiveDateTime,
    source_zone: Tz,
    targets: &[Tz],
    ambiguous_choice: Option<AmbiguousChoice>,
) -> Result<Conversion, String> {
    if targets.is_empty() || targets.len() > MAX_TARGET_ZONES {
        return Err(format!("目的时区数量必须在 1 到 {MAX_TARGET_ZONES} 之间"));
    }
    let utc = match resolve_local_status(source_zone, local) {
        LocalTimeStatus::Unique(utc) => utc,
        LocalTimeStatus::Ambiguous { earlier, later } => match ambiguous_choice {
            Some(AmbiguousChoice::Earlier) => earlier,
            Some(AmbiguousChoice::Later) => later,
            None => return Err("该本地时间出现两次，请明确选择较早或较晚的时刻".into()),
        },
        LocalTimeStatus::Nonexistent {
            previous_valid,
            next_valid,
        } => {
            let previous = previous_valid
                .map(|value| value.format("%Y-%m-%d %H:%M").to_string())
                .unwrap_or_else(|| "无".into());
            let next = next_valid
                .map(|value| value.format("%Y-%m-%d %H:%M").to_string())
                .unwrap_or_else(|| "无".into());
            return Err(format!(
                "该本地时间因时区切换而不存在；附近有效时间：之前 {previous}，之后 {next}"
            ));
        }
    };
    let rows = targets
        .iter()
        .map(|zone| {
            let value = utc.with_timezone(zone);
            ConversionRow {
                zone: *zone,
                local: value.format("%Y-%m-%d %H:%M:%S").to_string(),
                offset: format_source_offset(*zone, utc),
                abbreviation: value.format("%Z").to_string(),
            }
        })
        .collect();
    Ok(Conversion {
        utc,
        source_zone,
        source_local: local.format("%Y-%m-%d %H:%M:%S").to_string(),
        rows,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use chrono::NaiveDate;

    fn local(year: i32, month: u32, day: u32, hour: u32, minute: u32) -> NaiveDateTime {
        NaiveDate::from_ymd_opt(year, month, day)
            .unwrap()
            .and_hms_opt(hour, minute, 0)
            .unwrap()
    }

    #[test]
    fn converts_one_source_time_to_multiple_zones_with_date_rollover() {
        let result = convert_local(
            local(2026, 1, 1, 9, 0),
            chrono_tz::Asia::Shanghai,
            &[chrono_tz::America::Los_Angeles, chrono_tz::Europe::London],
            None,
        )
        .unwrap();
        assert_eq!(result.utc.to_rfc3339(), "2026-01-01T01:00:00+00:00");
        assert_eq!(result.rows[0].local, "2025-12-31 17:00:00");
        assert_eq!(result.rows[0].offset, "-08:00");
        assert_eq!(result.rows[1].local, "2026-01-01 01:00:00");
        assert_eq!(result.rows[1].offset, "+00:00");
    }

    #[test]
    fn repeated_dst_time_requires_an_explicit_earlier_or_later_choice() {
        let time = local(2026, 11, 1, 1, 30);
        let zone = chrono_tz::America::New_York;
        let LocalTimeStatus::Ambiguous { earlier, later } = resolve_local_status(zone, time) else {
            panic!("expected a repeated local time")
        };
        assert_eq!(earlier.to_rfc3339(), "2026-11-01T05:30:00+00:00");
        assert_eq!(later.to_rfc3339(), "2026-11-01T06:30:00+00:00");
        assert_eq!(format_source_offset(zone, earlier), "-04:00");
        assert_eq!(format_source_offset(zone, later), "-05:00");
        assert!(convert_local(time, zone, &[chrono_tz::UTC], None).is_err());
        assert_eq!(
            convert_local(time, zone, &[chrono_tz::UTC], Some(AmbiguousChoice::Later))
                .unwrap()
                .utc,
            later
        );
    }

    #[test]
    fn skipped_dst_time_reports_nearest_valid_wall_times() {
        let time = local(2026, 3, 8, 2, 30);
        let LocalTimeStatus::Nonexistent {
            previous_valid,
            next_valid,
        } = resolve_local_status(chrono_tz::America::New_York, time)
        else {
            panic!("expected a skipped local time")
        };
        assert_eq!(previous_valid, Some(local(2026, 3, 8, 1, 59)));
        assert_eq!(next_valid, Some(local(2026, 3, 8, 3, 0)));
        assert!(
            convert_local(time, chrono_tz::America::New_York, &[chrono_tz::UTC], None)
                .unwrap_err()
                .contains("不存在")
        );
    }

    #[test]
    fn skipped_calendar_day_finds_both_nearest_valid_minutes() {
        let time = local(2011, 12, 30, 12, 0);
        let LocalTimeStatus::Nonexistent {
            previous_valid,
            next_valid,
        } = resolve_local_status(chrono_tz::Pacific::Apia, time)
        else {
            panic!("expected the skipped calendar day to be nonexistent")
        };
        assert_eq!(previous_valid, Some(local(2011, 12, 29, 23, 59)));
        assert_eq!(next_valid, Some(local(2011, 12, 31, 0, 0)));
    }

    #[test]
    fn historical_second_offsets_remain_exact() {
        let result = convert_local(
            local(1900, 1, 1, 0, 0),
            chrono_tz::UTC,
            &[chrono_tz::Europe::Paris],
            None,
        )
        .unwrap();
        assert_eq!(result.rows[0].offset, "+00:09:21");
        assert_eq!(
            format_source_offset(chrono_tz::Europe::Paris, result.utc),
            "+00:09:21"
        );
    }

    #[test]
    fn half_hour_fold_choices_keep_actual_instants() {
        let time = local(2026, 4, 5, 1, 45);
        let earlier = convert_local(
            time,
            chrono_tz::Australia::Lord_Howe,
            &[chrono_tz::UTC],
            Some(AmbiguousChoice::Earlier),
        )
        .unwrap();
        let later = convert_local(
            time,
            chrono_tz::Australia::Lord_Howe,
            &[chrono_tz::UTC],
            Some(AmbiguousChoice::Later),
        )
        .unwrap();
        assert_eq!((later.utc - earlier.utc).num_seconds(), 1800);
    }

    #[test]
    fn rejects_empty_or_excessive_destination_sets() {
        assert!(convert_local(local(2026, 1, 1, 0, 0), chrono_tz::UTC, &[], None).is_err());
        let zones = vec![chrono_tz::UTC; MAX_TARGET_ZONES + 1];
        assert!(convert_local(local(2026, 1, 1, 0, 0), chrono_tz::UTC, &zones, None).is_err());
    }
}
