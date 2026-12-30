//! Bounded frozen compute adapter. Every operation uses the native application's shared Rust core.
use anyhow::{Result, bail, ensure};
use base64::Engine;
use serde::Deserialize;
use serde_json::{Value, json, value::RawValue};
use zi_data_core::{DataFormat, Dataset};
pub const REQUEST_LIMIT: usize = 48 * 1024;
pub const PLUGIN_ID: &str = "com.zicode.devtools.compute";
struct RequiredNull;
impl<'de> Deserialize<'de> for RequiredNull {
    fn deserialize<D: serde::Deserializer<'de>>(d: D) -> std::result::Result<Self, D::Error> {
        if Value::deserialize(d)?.is_null() {
            Ok(Self)
        } else {
            Err(serde::de::Error::custom("null required"))
        }
    }
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Request<'a> {
    plugin_id: String,
    scene_id: String,
    capability_id: String,
    command_id: RequiredNull,
    #[serde(borrow)]
    input: &'a RawValue,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Input {
    text: String,
    #[serde(default)]
    options: String,
}
fn dataset(text: &str, format: &str) -> Result<Dataset> {
    ensure!(
        ["csv", "tsv", "json"].contains(&format),
        "格式须为 csv、tsv 或 json"
    );
    Dataset::parse(
        text,
        if format == "json" {
            DataFormat::Json
        } else {
            DataFormat::Csv
        },
        if format == "tsv" { b'\t' } else { b',' },
    )
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Transform {
    format: String,
    column: String,
    #[serde(default)]
    value: String,
    #[serde(default)]
    keep: Vec<String>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Join {
    format: String,
    right: String,
    #[serde(default)]
    left_key: String,
    #[serde(default)]
    right_key: String,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Table {
    format: String,
    #[serde(default)]
    query: String,
    #[serde(default)]
    sort: String,
    #[serde(default)]
    descending: bool,
    #[serde(default)]
    output: String,
}
fn table(op: &str, text: &str, options: &str) -> Result<String> {
    let settings: Table = serde_json::from_str(options)?;
    let data = dataset(text, &settings.format)?;
    let sort = if settings.sort.is_empty() {
        None
    } else {
        Some(
            data.headers
                .iter()
                .position(|h| h == &settings.sort)
                .ok_or_else(|| anyhow::anyhow!("排序列不存在"))?,
        )
    };
    let indices = data.view(&settings.query, sort, settings.descending);
    let output = match op {
        "table.json" => "json",
        "table.csv" => "csv",
        "table.query" if settings.output.is_empty() => "json",
        "table.query" => &settings.output,
        _ => bail!("操作无效"),
    };
    ensure!(
        ["csv", "tsv", "json"].contains(&output),
        "输出格式须为csv、tsv或json"
    );
    if op != "table.query" {
        ensure!(
            settings.output.is_empty(),
            "转换操作请勿指定output，按所选操作导出"
        );
    }
    let exported = data.export(
        &indices,
        if output == "json" {
            DataFormat::Json
        } else {
            DataFormat::Csv
        },
        if output == "tsv" { b'\t' } else { b',' },
    )?;
    Ok(serde_json::to_string_pretty(&json!({
        "inputRows": data.rows.len(), "selectedRows": indices.len(),
        "columns": data.headers, "format": output, "text": exported
    }))?)
}
fn compute(op: &str, input: Input) -> Result<String> {
    ensure!(
        input.text.len() <= 8192 && input.options.len() <= 16384,
        "字段超过字节上限"
    );
    let text = &input.text;
    let options = &input.options;
    match op {
        "ascii.table" => {
            ensure!(options.is_empty(), "此操作无选项");
            let rows:Vec<_>=(0..=127u8).filter_map(|code|{
   let name=zi_character_core::ascii_name(code);
   zi_character_core::ascii_matches(code,&name,text).then(||json!({"decimal":code,"hex":format!("0x{code:02X}"),"binary":format!("{code:08b}"),"name":name}))
  }).collect();
            Ok(serde_json::to_string_pretty(&rows)?)
        }
        "symbols.search" => {
            let category = if options.is_empty() {
                "全部"
            } else {
                options
            };
            ensure!(
                zi_character_core::CATEGORIES.contains(&category),
                "无效分类"
            );
            let rows: Vec<_> = zi_character_core::search_symbols(text, category)
                .iter()
                .map(|s| json!({"category":s.category,"name":s.name,"value":s.value}))
                .collect();
            Ok(serde_json::to_string_pretty(&rows)?)
        }
        "art.banner" => {
            ensure!(text.chars().count() <= 40, "标题最多40字符");
            let ink = if options.is_empty() {
                '#'
            } else {
                let mut chars = options.chars();
                let c = chars.next().unwrap();
                ensure!(
                    chars.next().is_none() && !c.is_control(),
                    "填充需为单个可见字符"
                );
                c
            };
            let (art, unsupported) = zi_character_core::banner(text, ink);
            Ok(serde_json::to_string_pretty(
                &json!({"art":art,"unsupported":unsupported}),
            )?)
        }
        "art.image" => {
            let width = if options.is_empty() {
                80
            } else {
                options.parse()?
            };
            let bytes = base64::engine::general_purpose::STANDARD.decode(text)?;
            // Tighter plugin bound protects the production worker's existing memory/fuel budgets.
            let (w, h) = image_dimensions(&bytes)?;
            ensure!(
                u64::from(w) * u64::from(h) <= 65536,
                "插件图片最多65536像素"
            );
            zi_character_core::image_art_bytes(&bytes, width)
        }
        "qr.png" => {
            ensure!(options.is_empty(), "此操作无选项");
            let image = zi_data_core::qr::generate_qr(text)?;
            let mut bytes = Vec::new();
            {
                let mut encoder = png::Encoder::new(&mut bytes, image.side, image.side);
                encoder.set_color(png::ColorType::Grayscale);
                encoder.set_compression(png::Compression::Fast);
                encoder.set_filter(png::Filter::NoFilter);
                encoder.set_depth(png::BitDepth::Eight);
                let gray: Vec<u8> = image
                    .rgba
                    .as_chunks::<4>()
                    .0
                    .iter()
                    .map(|pixel| pixel[0])
                    .collect();
                encoder.write_header()?.write_image_data(&gray)?;
            }
            Ok(serde_json::to_string_pretty(
                &json!({"mimeType":"image/png","width":image.side,"height":image.side,"dataUrl":format!("data:image/png;base64,{}",base64::engine::general_purpose::STANDARD.encode(bytes))}),
            )?)
        }
        "table.json" | "table.csv" | "table.query" => table(op, text, options),
        "quality.json" | "quality.csv" | "quality.tsv" => {
            ensure!(options.is_empty(), "此操作无选项");
            zi_data_core::quality(
                text,
                match op {
                    "quality.json" => 0,
                    "quality.csv" => 1,
                    _ => 2,
                },
            )
        }
        x if x.starts_with("transform.") => {
            use zi_data_core::transform::{Operation, propose, select_columns};
            let settings: Transform = serde_json::from_str(options)?;
            let data = dataset(text, &settings.format)?;
            let result = if x == "transform.select" {
                ensure!(
                    !settings.keep.is_empty()
                        && settings.keep.iter().all(|c| data.headers.contains(c)),
                    "保留列无效"
                );
                select_columns(
                    &data,
                    &data
                        .headers
                        .iter()
                        .map(|h| settings.keep.contains(h))
                        .collect::<Vec<_>>(),
                )?
            } else {
                let col = data
                    .headers
                    .iter()
                    .position(|h| h == &settings.column)
                    .ok_or_else(|| anyhow::anyhow!("列名不存在"))?;
                let operation = match x {
                    "transform.trim" => Operation::Trim,
                    "transform.lower" => Operation::Lower,
                    "transform.upper" => Operation::Upper,
                    "transform.empty_null" => Operation::EmptyToNull,
                    "transform.fill_null" => Operation::FillNull,
                    "transform.rename" => Operation::Rename,
                    "transform.text" => Operation::ToText,
                    "transform.integer" => Operation::ToInteger,
                    "transform.number" => Operation::ToNumber,
                    "transform.bool" => Operation::ToBool,
                    _ => bail!("操作无效"),
                };
                propose(&data, col, operation, &settings.value)?
            };
            Ok(serde_json::to_string_pretty(
                &json!({"changed":result.changed,"description":result.description,"examples":result.examples,"data":result.data,"csv":result.data.export(&(0..result.data.rows.len()).collect::<Vec<_>>(),DataFormat::Csv,b',')?}),
            )?)
        }
        x if x.starts_with("merge.") => {
            use zi_data_core::join::{Mode, combine};
            let settings: Join = serde_json::from_str(options)?;
            ensure!(settings.right.len() <= 8192, "右表超过8192字节");
            let left = dataset(text, &settings.format)?;
            let right = dataset(&settings.right, &settings.format)?;
            let mode = match x {
                "merge.left" => Mode::Left,
                "merge.inner" => Mode::Inner,
                "merge.append" => Mode::Append,
                "merge.columns" => Mode::Columns,
                _ => bail!("操作无效"),
            };
            let key = left
                .headers
                .iter()
                .position(|h| h == &settings.left_key)
                .unwrap_or(usize::MAX);
            let result = combine(
                &left,
                &right,
                mode,
                key,
                &settings.right_key,
                &std::sync::atomic::AtomicBool::new(false),
            )?;
            Ok(serde_json::to_string_pretty(
                &json!({"report":result.report,"data":result.data,"csv":result.data.export(&(0..result.data.rows.len()).collect::<Vec<_>>(),DataFormat::Csv,b',')?}),
            )?)
        }
        _ => bail!("操作无效"),
    }
}
// Read dimensions before allocating the decoded bitmap.
fn image_dimensions(bytes: &[u8]) -> Result<(u32, u32)> {
    zi_character_core::image_dimensions(bytes)
}
fn failure(code: &str, message: &str) -> Value {
    json!({"contractVersion":"1.0.0-rc.1","ok":false,"data":null,"error":{"code":code,"message":message}})
}
fn handle(bytes: &[u8]) -> Value {
    if bytes.len() > REQUEST_LIMIT {
        return failure("INPUT_TOO_LARGE", "请求超过48KiB");
    }
    let Ok(r) = serde_json::from_slice::<Request<'_>>(bytes) else {
        return failure("INVALID_INPUT", "请求结构无效");
    };
    let RequiredNull = r.command_id;
    if r.plugin_id != PLUGIN_ID || r.scene_id.is_empty() || r.scene_id.len() > 128 {
        return failure("INVALID_INPUT", "插件或场景无效");
    }
    let Some(op) = r.capability_id.strip_prefix("devtools.compute.") else {
        return failure("UNSUPPORTED_OPERATION", "能力无效");
    };
    let input = match serde_json::from_str::<Input>(r.input.get()) {
        Ok(v) => v,
        Err(_) => return failure("INVALID_INPUT", "输入字段无效"),
    };
    match compute(op, input) {
        Ok(text) => {
            json!({"contractVersion":"1.0.0-rc.1","ok":true,"data":{"text":text},"error":null})
        }
        Err(e) => failure("INVALID_INPUT", &e.to_string()),
    }
}
pub fn execute_request(bytes: &[u8]) -> Vec<u8> {
    let result = serde_json::to_vec(&handle(bytes)).unwrap();
    if result.len() > REQUEST_LIMIT {
        serde_json::to_vec(&failure("INPUT_TOO_LARGE", "输出超过48KiB，请缩小输入")).unwrap()
    } else {
        result
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn table_workbench_preserves_numeric_sort_and_export_types() {
        let result: Value = serde_json::from_str(
            &table(
                "table.query",
                r#"[{"id":10,"name":"中"},{"id":2,"name":"国"},{"id":1,"name":"other"}]"#,
                r#"{"format":"json","sort":"id","query":"中"}"#,
            )
            .unwrap(),
        )
        .unwrap();
        assert_eq!(result["selectedRows"], 1);
        let rows: Value = serde_json::from_str(result["text"].as_str().unwrap()).unwrap();
        assert_eq!(rows[0]["id"], 10);
        let result: Value = serde_json::from_str(
            &table(
                "table.json",
                r#"[{"id":10},{"id":2}]"#,
                r#"{"format":"json","sort":"id"}"#,
            )
            .unwrap(),
        )
        .unwrap();
        let rows: Value = serde_json::from_str(result["text"].as_str().unwrap()).unwrap();
        assert_eq!(rows[0]["id"], 2);
        assert!(table("table.csv", "x\n1", r#"{"format":"csv","sort":"missing"}"#).is_err());
        assert!(table("table.query", "x\n1", r#"{"format":"csv","output":"xml"}"#).is_err());
    }
    #[test]
    fn strict_wire() {
        for input in [
            b"{}".as_slice(),
            b"{\"pluginId\":\"a\",\"pluginId\":\"b\"}",
            b"[]",
        ] {
            let v: Value = serde_json::from_slice(&execute_request(input)).unwrap();
            assert_eq!(v["ok"], false);
        }
    }
    #[test]
    fn quality_and_join_preserve_semantics() {
        let r: Value = serde_json::from_str(
            &compute(
                "quality.json",
                Input {
                    text: r#"[{"x":1},{"x":null},{"x":1}]"#.into(),
                    options: String::new(),
                },
            )
            .unwrap(),
        )
        .unwrap();
        assert_eq!(r["duplicateRowsAfterFirst"], 1);
        let r:Value=serde_json::from_str(&compute("merge.left",Input{text:"id,name\n1,A\n2,B".into(),options:r#"{"format":"csv","right":"id,team\n1,X\n1,Y","left_key":"id","right_key":"id"}"#.into()}).unwrap()).unwrap();
        assert_eq!(r["data"]["rows"].as_array().unwrap().len(), 3);
    }
}
