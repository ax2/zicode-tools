use super::*;
use image::{DynamicImage, ImageFormat};
use std::{cell::Cell, io::Cursor};

fn crc(bytes: &[u8]) -> u32 {
    let mut value = 0xffff_ffffu32;
    for byte in bytes {
        value ^= u32::from(*byte);
        for _ in 0..8 {
            value = (value >> 1) ^ (0xedb8_8320 & (0u32.wrapping_sub(value & 1)));
        }
    }
    !value
}
fn encoded(format: ImageFormat) -> Vec<u8> {
    let mut value = Cursor::new(Vec::new());
    DynamicImage::new_rgba8(3, 2)
        .write_to(&mut value, format)
        .unwrap();
    value.into_inner()
}
fn png_chunk(kind: &[u8; 4], data: &[u8]) -> Vec<u8> {
    let mut value = (data.len() as u32).to_be_bytes().to_vec();
    value.extend_from_slice(kind);
    value.extend_from_slice(data);
    value.extend_from_slice(&crc(&value[4..]).to_be_bytes());
    value
}

#[test]
fn png_counts_categories_and_never_returns_sensitive_values() {
    let mut image = encoded(ImageFormat::Png);
    let mut chunks = Vec::new();
    for kind in [b"tEXt", b"zTXt", b"iTXt", b"iCCP", b"eXIf", b"prIV"] {
        chunks.extend(png_chunk(kind, b"fixture-private-location-value"));
    }
    image.splice(33..33, chunks);
    let summary = scan_metadata(&image).unwrap();
    assert_eq!(
        (summary.text, summary.icc, summary.exif, summary.other),
        (3, 1, 1, 1)
    );
    assert!(summary.has_source_metadata());
    assert!(!format!("{summary:?}").contains("fixture-private"));
}

#[test]
fn jpeg_counts_exif_gps_xmp_icc_iptc_comments_and_trailing_bytes() {
    let mut image = encoded(ImageFormat::Jpeg);
    let mut segments = Vec::new();
    let mut exif =
        b"Exif\0\0II*\0\x08\0\0\0\x01\0\x25\x88\x04\0\x01\0\0\0\x1a\0\0\0\0\0\0\0\0\0".to_vec();
    exif.extend_from_slice(b"fixture-private-gps");
    for (marker, data) in [
        (0xe1, exif.as_slice()),
        (0xe1, b"http://ns.adobe.com/xap/1.0/\0private"),
        (0xe2, b"ICC_PROFILE\0private"),
        (0xed, b"private"),
        (0xfe, b"private"),
        (0xec, b"private"),
    ] {
        segments.extend([0xff, marker]);
        segments.extend_from_slice(&((data.len() + 2) as u16).to_be_bytes());
        segments.extend_from_slice(data);
    }
    image.splice(2..2, segments);
    image.extend_from_slice(b"fixture-private-trailer");
    let summary = scan_metadata(&image).unwrap();
    assert!(summary.gps);
    assert_eq!(
        (
            summary.exif,
            summary.xmp,
            summary.icc,
            summary.iptc,
            summary.text,
            summary.other
        ),
        (1, 1, 1, 1, 1, 2)
    );
}

#[test]
fn webp_metadata_and_animation_are_detected_without_reading_field_values() {
    let mut image = encoded(ImageFormat::WebP);
    for kind in [b"EXIF", b"ICCP", b"XMP ", b"ANIM"] {
        image.extend_from_slice(kind);
        image.extend_from_slice(&4u32.to_le_bytes());
        image.extend_from_slice(b"priv");
    }
    let length = (image.len() - 8) as u32;
    image[4..8].copy_from_slice(&length.to_le_bytes());
    let summary = scan_metadata(&image).unwrap();
    assert_eq!((summary.exif, summary.icc, summary.xmp), (1, 1, 1));
    assert!(summary.animation);
    assert!(decode_oriented(&image, |_, _| Ok(())).is_err());
}

#[test]
fn orientation_reserves_both_buffers_before_decode_and_swaps_dimensions() {
    let mut image = encoded(ImageFormat::Jpeg);
    let exif = b"Exif\0\0II*\0\x08\0\0\0\x01\0\x12\x01\x03\0\x01\0\0\0\x06\0\0\0\0\0\0\0";
    let mut segment = vec![0xff, 0xe1];
    segment.extend_from_slice(&((exif.len() + 2) as u16).to_be_bytes());
    segment.extend_from_slice(exif);
    image.splice(2..2, segment);
    let seen = Cell::new(None);
    let (_, decoded, ()) = decode_oriented(&image, |bytes, rotation| {
        seen.set(Some((bytes, rotation)));
        Ok(())
    })
    .unwrap();
    assert_eq!(seen.get(), Some((18, true)));
    assert_eq!((decoded.width(), decoded.height()), (2, 3));
}

#[test]
fn reservation_failure_happens_before_decoding_and_is_not_lost() {
    let error = decode_oriented::<()>(&encoded(ImageFormat::Png), |bytes, rotates| {
        assert_eq!((bytes, rotates), (24, false));
        anyhow::bail!("fixture allocation denied")
    })
    .unwrap_err();
    assert_eq!(error.to_string(), "fixture allocation denied");
}

#[test]
fn dimension_limits_are_checked_before_the_reservation_callback() {
    for (width, height) in [(12001u32, 1u32), (12000, 1400)] {
        let mut image = encoded(ImageFormat::Png);
        image[16..20].copy_from_slice(&width.to_be_bytes());
        image[20..24].copy_from_slice(&height.to_be_bytes());
        let checksum = crc(&image[12..29]);
        image[29..33].copy_from_slice(&checksum.to_be_bytes());
        let called = Cell::new(false);
        assert!(
            decode_oriented(&image, |_, _| {
                called.set(true);
                Ok(())
            })
            .is_err()
        );
        assert!(!called.get());
    }
}

#[test]
fn png_animation_is_rejected_before_allocating_pixels() {
    let mut image = encoded(ImageFormat::Png);
    image.splice(33..33, png_chunk(b"acTL", &[0, 0, 0, 2, 0, 0, 0, 0]));
    let called = Cell::new(false);
    assert!(
        decode_oriented(&image, |_, _| {
            called.set(true);
            Ok(())
        })
        .is_err()
    );
    assert!(!called.get());
}

#[test]
fn truncated_containers_fail_cleanly() {
    for format in [ImageFormat::Png, ImageFormat::Jpeg, ImageFormat::WebP] {
        let image = encoded(format);
        for length in [0, 1, 7, 10, 13] {
            assert!(scan_metadata(&image[..length.min(image.len())]).is_err());
        }
    }
}
