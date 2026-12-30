//! Container-only metadata counts. Sensitive field values are never exposed.
use anyhow::{Context, Result, bail, ensure};
use image::ImageFormat;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Summary {
    pub format: ImageFormat,
    pub exif: u32,
    pub gps: bool,
    pub icc: u32,
    pub xmp: u32,
    pub text: u32,
    pub iptc: u32,
    pub other: u32,
    pub animation: bool,
}

impl Default for Summary {
    fn default() -> Self {
        Self {
            format: ImageFormat::Png,
            exif: 0,
            gps: false,
            icc: 0,
            xmp: 0,
            text: 0,
            iptc: 0,
            other: 0,
            animation: false,
        }
    }
}

impl Summary {
    pub fn has_source_metadata(&self) -> bool {
        self.exif + self.icc + self.xmp + self.text + self.iptc + self.other > 0
    }
    pub fn label(&self) -> &'static str {
        match self.format {
            ImageFormat::Jpeg => "JPEG",
            ImageFormat::Png => "PNG",
            ImageFormat::WebP => "WebP",
            _ => "未知",
        }
    }
    pub fn extension(&self) -> &'static str {
        match self.format {
            ImageFormat::Jpeg => "jpg",
            ImageFormat::Png => "png",
            ImageFormat::WebP => "webp",
            _ => "bin",
        }
    }
}

fn be16(data: &[u8]) -> Result<usize> {
    ensure!(data.len() >= 2, "元数据长度截断");
    Ok(u16::from_be_bytes([data[0], data[1]]) as usize)
}
fn be32(data: &[u8]) -> Result<usize> {
    ensure!(data.len() >= 4, "元数据长度截断");
    Ok(u32::from_be_bytes([data[0], data[1], data[2], data[3]]) as usize)
}
fn le32(data: &[u8]) -> Result<usize> {
    ensure!(data.len() >= 4, "元数据长度截断");
    Ok(u32::from_le_bytes([data[0], data[1], data[2], data[3]]) as usize)
}

fn has_gps_ifd(tiff: &[u8]) -> bool {
    gps_ifd(tiff).unwrap_or(false)
}
fn gps_ifd(tiff: &[u8]) -> Option<bool> {
    if tiff.len() < 8 {
        return Some(false);
    }
    let little = match &tiff[..4] {
        b"II*\0" => true,
        b"MM\0*" => false,
        _ => return Some(false),
    };
    let read16 = |bytes: &[u8]| -> Option<u16> {
        let array: [u8; 2] = bytes.get(..2)?.try_into().ok()?;
        Some(if little {
            u16::from_le_bytes(array)
        } else {
            u16::from_be_bytes(array)
        })
    };
    let read32 = |bytes: &[u8]| -> Option<u32> {
        let array: [u8; 4] = bytes.get(..4)?.try_into().ok()?;
        Some(if little {
            u32::from_le_bytes(array)
        } else {
            u32::from_be_bytes(array)
        })
    };
    let offset = read32(tiff.get(4..8)?)? as usize;
    let count = read16(tiff.get(offset..offset.checked_add(2)?)?)? as usize;
    if count > 4096 {
        return Some(false);
    }
    for index in 0..count {
        let start = offset.checked_add(2)?.checked_add(index.checked_mul(12)?)?;
        let entry = tiff.get(start..start.checked_add(12)?)?;
        if read16(entry)? == 0x8825 {
            let gps_offset = read32(&entry[8..12])? as usize;
            if gps_offset != 0 && tiff.get(gps_offset..gps_offset.checked_add(2)?).is_some() {
                return Some(true);
            }
        }
    }
    Some(false)
}

pub fn scan_metadata(bytes: &[u8]) -> Result<Summary> {
    if bytes.starts_with(&[0xff, 0xd8]) {
        scan_jpeg(bytes)
    } else if bytes.starts_with(b"\x89PNG\r\n\x1a\n") {
        scan_png(bytes)
    } else if bytes.len() >= 12 && &bytes[..4] == b"RIFF" && &bytes[8..12] == b"WEBP" {
        scan_webp(bytes)
    } else {
        bail!("仅支持 PNG、JPEG、WebP")
    }
}

fn scan_jpeg(bytes: &[u8]) -> Result<Summary> {
    let mut summary = Summary {
        format: ImageFormat::Jpeg,
        ..Default::default()
    };
    let mut pos = 2usize;
    loop {
        ensure!(pos < bytes.len(), "JPEG 元数据结构截断");
        ensure!(bytes[pos] == 0xff, "JPEG marker 无效");
        while pos < bytes.len() && bytes[pos] == 0xff {
            pos += 1;
        }
        ensure!(pos < bytes.len(), "JPEG marker 截断");
        let marker = bytes[pos];
        pos += 1;
        if marker == 0xd9 || marker == 0xda {
            break;
        }
        if marker == 0x01 || (0xd0..=0xd7).contains(&marker) {
            continue;
        }
        let length = be16(bytes.get(pos..).context("JPEG 长度截断")?)?;
        ensure!(length >= 2, "JPEG 段长度无效");
        let end = pos.checked_add(length).context("JPEG 段长度溢出")?;
        ensure!(end <= bytes.len(), "JPEG 段超出文件");
        let data = &bytes[pos + 2..end];
        match marker {
            0xe1 if data.starts_with(b"Exif\0\0") => {
                summary.exif += 1;
                summary.gps |= has_gps_ifd(&data[6..]);
            }
            0xe1 if data.starts_with(b"http://ns.adobe.com/xap/1.0/\0") => summary.xmp += 1,
            0xe2 if data.starts_with(b"ICC_PROFILE\0") => summary.icc += 1,
            0xed => summary.iptc += 1,
            0xfe => summary.text += 1,
            0xe1..=0xef if marker != 0xee => summary.other += 1,
            _ => {}
        }
        pos = end;
    }
    if let Some(end) = bytes.windows(2).rposition(|pair| pair == [0xff, 0xd9])
        && end + 2 < bytes.len()
    {
        summary.other += 1;
    }
    Ok(summary)
}

fn scan_png(bytes: &[u8]) -> Result<Summary> {
    let mut summary = Summary {
        format: ImageFormat::Png,
        ..Default::default()
    };
    let mut pos = 8usize;
    let mut ended = false;
    while pos < bytes.len() {
        ensure!(pos + 12 <= bytes.len(), "PNG 块头截断");
        let length = be32(&bytes[pos..pos + 4])?;
        let kind = &bytes[pos + 4..pos + 8];
        let end = pos
            .checked_add(12)
            .and_then(|v| v.checked_add(length))
            .context("PNG 块长度溢出")?;
        ensure!(end <= bytes.len(), "PNG 块超出文件");
        match kind {
            b"eXIf" => {
                summary.exif += 1;
                summary.gps |= has_gps_ifd(&bytes[pos + 8..pos + 8 + length]);
            }
            b"iCCP" => summary.icc += 1,
            b"iTXt" | b"tEXt" | b"zTXt" => summary.text += 1,
            b"tIME" => summary.other += 1,
            b"acTL" | b"fcTL" | b"fdAT" => summary.animation = true,
            b"IEND" => {
                ended = true;
                if end < bytes.len() {
                    summary.other += 1;
                }
                break;
            }
            _ if kind[0].is_ascii_lowercase() => summary.other += 1,
            _ => {}
        }
        pos = end;
    }
    ensure!(ended, "PNG 缺少 IEND 块");
    Ok(summary)
}

fn scan_webp(bytes: &[u8]) -> Result<Summary> {
    let expected = le32(&bytes[4..8])?
        .checked_add(8)
        .context("WebP 长度溢出")?;
    ensure!(expected <= bytes.len(), "WebP RIFF 长度超出文件");
    let mut summary = Summary {
        format: ImageFormat::WebP,
        ..Default::default()
    };
    let mut pos = 12usize;
    while pos < expected {
        ensure!(pos + 8 <= expected, "WebP 块头截断");
        let kind = &bytes[pos..pos + 4];
        let length = le32(&bytes[pos + 4..pos + 8])?;
        let end = pos
            .checked_add(8)
            .and_then(|v| v.checked_add(length))
            .context("WebP 块长度溢出")?;
        ensure!(end <= expected, "WebP 块超出文件");
        match kind {
            b"EXIF" => {
                summary.exif += 1;
                let payload = &bytes[pos + 8..end];
                let tiff = payload.strip_prefix(b"Exif\0\0").unwrap_or(payload);
                summary.gps |= has_gps_ifd(tiff);
            }
            b"ICCP" => summary.icc += 1,
            b"XMP " => summary.xmp += 1,
            b"ANIM" | b"ANMF" => summary.animation = true,
            b"VP8 " | b"VP8L" | b"VP8X" | b"ALPH" => {}
            _ => summary.other += 1,
        }
        pos = end + (length % 2);
    }
    ensure!(pos == expected, "WebP 块对齐或长度无效");
    if expected < bytes.len() {
        summary.other += 1;
    }
    Ok(summary)
}

/// Decode only static supported containers and apply their EXIF orientation.
/// The owner reserves pixel/rotation memory before decoding allocates pixels.
pub fn decode_oriented<G>(
    bytes: &[u8],
    reserve: impl FnOnce(usize, bool) -> Result<G>,
) -> Result<(Summary, image::DynamicImage, G)> {
    use image::{DynamicImage, ImageDecoder, ImageReader, Limits, metadata::Orientation};
    use std::io::Cursor;
    let summary = scan_metadata(bytes)?;
    ensure!(!summary.animation, "动画图片暂不支持清理，以免丢失帧");
    let mut reader = ImageReader::new(Cursor::new(bytes)).with_guessed_format()?;
    ensure!(
        reader.format() == Some(summary.format),
        "图片容器与解码格式不一致"
    );
    let mut limits = Limits::default();
    limits.max_image_width = Some(crate::MAX_EDGE);
    limits.max_image_height = Some(crate::MAX_EDGE);
    limits.max_alloc = Some(crate::MAX_DECODED_BYTES as u64);
    reader.limits(limits);
    let mut decoder = reader.into_decoder()?;
    let (width, height) = decoder.dimensions();
    ensure!(
        width > 0
            && height > 0
            && width <= crate::MAX_EDGE
            && height <= crate::MAX_EDGE
            && u64::from(width) * u64::from(height) <= crate::MAX_PIXELS,
        "输入图片尺寸超限"
    );
    let raw_bytes = usize::try_from(decoder.total_bytes())?;
    ensure!(raw_bytes <= crate::MAX_DECODED_BYTES, "输入图片解码超限");
    let orientation = decoder.orientation().context("无法读取图片方向")?;
    let rotates = matches!(
        orientation,
        Orientation::Rotate90
            | Orientation::Rotate270
            | Orientation::Rotate90FlipH
            | Orientation::Rotate270FlipH
    );
    let reservation = reserve(raw_bytes, rotates)?;
    let mut image = DynamicImage::from_decoder(decoder)?;
    image.apply_orientation(orientation);
    Ok((summary, image, reservation))
}

#[cfg(test)]
#[path = "metadata_tests.rs"]
mod tests;
