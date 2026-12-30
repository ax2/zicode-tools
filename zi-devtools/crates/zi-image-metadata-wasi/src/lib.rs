//! Shared native-conformance/WASI metadata operations. No file or network access.
use anyhow::{Context, Result, ensure};
use image::{DynamicImage, ImageFormat};
use serde::Deserialize;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use zi_image_core::metadata::{Summary, decode_oriented, scan_metadata};
mod output;

pub const PLUGIN_ID: &str = "com.zicode.devtools.image.metadata";
pub const INPUT_MAX: usize = 32 * 1024 * 1024;
pub const OUTPUT_MAX: usize = 128 * 1024 * 1024;
pub const THUMBNAIL_MAX: usize = 2 * 1024 * 1024;
pub const OUTPUT_PROFILE: &str = "resource.wasi.output.draft2";
pub const EXECUTION_PROFILE: &str = "resource.wasi.image.metadata.v1";
pub const INSPECT: &str = "devtools.image.metadata.inspect";
pub const CLEAN: &str = "devtools.image.metadata.clean";
pub const TOOL_VERSION: &str = "1.4.1";
pub const PRODUCER_VERSION: &str = "0.82.0";

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Options {
    #[serde(default = "default_quality")]
    pub quality: Value,
}
fn default_quality() -> Value {
    json!(85)
}
impl Options {
    pub fn quality(&self) -> Result<u8> {
        let quality = match &self.quality {
            Value::Number(number) => number.as_u64(),
            Value::String(text) if text.len() == 2 && text.bytes().all(|b| b.is_ascii_digit()) => {
                text.parse().ok()
            }
            _ => None,
        }
        .filter(|n| (35..=95).contains(n))
        .context("invalid metadata quality")?;
        Ok(quality as u8)
    }
}
pub struct Blob {
    pub mime: &'static str,
    pub bytes: Vec<u8>,
}
pub struct Response {
    pub result: Value,
    pub resources: Vec<Blob>,
}

pub fn mime(format: ImageFormat) -> Result<&'static str> {
    match format {
        ImageFormat::Png => Ok("image/png"),
        ImageFormat::Jpeg => Ok("image/jpeg"),
        ImageFormat::WebP => Ok("image/webp"),
        _ => anyhow::bail!("invalid metadata format"),
    }
}
fn blocks(value: &Summary) -> Value {
    json!({"format":value.label(),"exif":value.exif,"hasExifGpsDirectory":value.gps,
        "icc":value.icc,"xmp":value.xmp,"text":value.text,"iptc":value.iptc,
        "other":value.other,"animation":value.animation,"hasRecognizedMetadata":value.has_source_metadata()})
}
fn thumbnail(image: &DynamicImage) -> Result<Blob> {
    let small = image.thumbnail(640, 640);
    let mut output = output::BoundedOutput::new(THUMBNAIL_MAX);
    zi_image_core::encode(&small, ImageFormat::Png, 85, &mut output)?;
    Ok(Blob {
        mime: "image/png",
        bytes: output.into_bytes(),
    })
}
fn provenance() -> Value {
    let os = if cfg!(target_os = "wasi") {
        "wasi"
    } else {
        std::env::consts::OS
    };
    let architecture = std::env::consts::ARCH;
    let build = if cfg!(debug_assertions) {
        "debug"
    } else {
        "release"
    };
    let fingerprint = format!(
        "ZiDevTools runtime environment v1\0{PRODUCER_VERSION}\0{os}\0{architecture}\0{build}"
    );
    json!({"toolId":"image-metadata","toolVersion":TOOL_VERSION,
        "runtimeFingerprint":{"schema":1,"appVersion":PRODUCER_VERSION,"os":os,"architecture":architecture,
        "buildProfile":build,"sha256":format!("{:x}",Sha256::digest(fingerprint))}})
}

pub fn process(
    capability: &str,
    options: &Options,
    bytes: &[u8],
    declared_mime: &str,
) -> Result<Response> {
    ensure!(
        matches!(capability, INSPECT | CLEAN),
        "invalid metadata operation"
    );
    let quality = options.quality()?;
    ensure!(
        !bytes.is_empty() && bytes.len() <= INPUT_MAX,
        "metadata input budget exceeded"
    );
    ensure!(
        mime(image::guess_format(bytes)?)? == declared_mime,
        "metadata mime mismatch"
    );
    let (source, image, ()) = decode_oriented(bytes, |_, _| Ok(()))?;
    ensure!(
        mime(source.format)? == declared_mime,
        "metadata mime mismatch"
    );
    let width = image.width();
    let height = image.height();
    let mut resources = Vec::new();
    let cleaned = if capability == CLEAN {
        let mut output = output::BoundedOutput::new(OUTPUT_MAX);
        zi_image_core::encode(&image, source.format, quality, &mut output)?;
        let encoded = output.into_bytes();
        let summary = scan_metadata(&encoded)?;
        ensure!(
            !summary.has_source_metadata() && !summary.animation,
            "metadata output recheck failed"
        );
        let (_, verified, ()) = decode_oriented(&encoded, |_, _| Ok(()))?;
        ensure!(
            verified.width() == width && verified.height() == height,
            "metadata output dimensions changed"
        );
        let small = thumbnail(&verified)?;
        let result = json!({"bytes":encoded.len(),"metadata":blocks(&summary),
            "jpegQuality":if source.format==ImageFormat::Jpeg {Some(quality)} else {None},"kind":"encoded-preview","saved":null});
        resources.push(Blob {
            mime: mime(source.format)?,
            bytes: encoded,
        });
        resources.push(small);
        Some(result)
    } else {
        resources.push(thumbnail(&image)?);
        None
    };
    let preview_index = resources.len() - 1;
    let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)?;
    let utc = chrono::DateTime::from_timestamp(i64::try_from(now.as_secs())?, now.subsec_nanos())
        .context("metadata clock invalid")?
        .to_rfc3339_opts(chrono::SecondsFormat::Millis, true);
    let report = json!({"schemaVersion":2,"material":"image-metadata-report","generatedBy":provenance(),
        "origin":{"toolId":"image-metadata","version":TOOL_VERSION,"utc":utc},
        "source":{"bytes":bytes.len(),"displayWidth":width,"displayHeight":height,"metadata":blocks(&source)},
        "cleanedPreview":cleaned,
        "notes":"仅含元数据种类数量和标志，不含路径、GPS坐标或元数据原值。清理会移除ICC并重新编码，请检查颜色、方向和画质。标准块复检不保证不存在未知私有内容。资源尚未保存。"});
    let result = json!({"ok":true,"operation":if capability==CLEAN {"clean"} else {"inspect"},
        "report":report,"previewIndex":preview_index});
    ensure!(
        serde_json::to_vec(&result)?.len() <= 48 * 1024,
        "metadata report budget exceeded"
    );
    Ok(Response { result, resources })
}

pub fn public_failure(_: &anyhow::Error) -> Value {
    json!({"ok":false,"error":{"code":"IMAGE_METADATA_FAILED","message":"图片元数据操作失败。请使用32 MiB以内、12000边长和1600万像素以内的静态PNG/JPEG/WebP，并检查质量参数。"}})
}

#[cfg(test)]
mod tests;
