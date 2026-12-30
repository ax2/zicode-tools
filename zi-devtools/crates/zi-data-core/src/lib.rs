//! Data quality and QR operations for the desktop and compute adapter.
use anyhow::Result;
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};
pub use zi_table_core::{DataFormat, Dataset, join, transform};

fn pretty(value: &Value) -> Result<String> {
    let text = serde_json::to_string_pretty(value)?;
    anyhow::ensure!(
        text.len() <= 8 * 1024 * 1024,
        "结果超过 8 MiB，请缩小输入范围"
    );
    Ok(text)
}

pub fn quality(input: &str, action: usize) -> Result<String> {
    let data = Dataset::parse(
        input,
        if action == 0 {
            DataFormat::Json
        } else {
            DataFormat::Csv
        },
        if action == 2 { b'\t' } else { b',' },
    )?;
    let mut seen = BTreeSet::new();
    let duplicates = data
        .rows
        .iter()
        .filter(|row| !seen.insert(serde_json::to_string(row).unwrap()))
        .count();
    let columns: Vec<_> = data.headers.iter().enumerate().map(|(i,name)| {
        let mut types: BTreeMap<&str,usize> = BTreeMap::new();
        let mut nulls = 0;
        let mut blanks = 0;
        for row in &data.rows {
            let v = &row[i];
            let kind = match v {
                Value::Null => {nulls += 1; "null"},
                Value::Bool(_) => "boolean", Value::Number(_) => "number",
                Value::String(s) => {if s.trim().is_empty() {blanks += 1;} "string"},
                Value::Array(_) => "array", Value::Object(_) => "object"
            };
            *types.entry(kind).or_default() += 1;
        }
        json!({"column":name,"missingOrNull":nulls,"blankStrings":blanks,"types":types,"mixedNonNullTypes":types.keys().filter(|k| **k != "null").count()>1})
    }).collect();
    pretty(
        &json!({"rows":data.rows.len(),"columns":columns,"duplicateRowsAfterFirst":duplicates,"notes":"缺失字段与 null 合计；空白字符串单独统计。CSV/TSV 字段保持字符串，不猜测类型。重复行按完整行值比较。"}),
    )
}

pub mod qr;
