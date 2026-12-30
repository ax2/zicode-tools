use super::*;
use std::io::{Cursor, Seek, SeekFrom, Write};

fn encoded(format: ImageFormat) -> Vec<u8> {
    let image = DynamicImage::ImageRgb8(image::ImageBuffer::from_fn(12, 7, |x, y| {
        image::Rgb([(x * 17) as u8, (y * 29) as u8, 100])
    }));
    let mut value = Cursor::new(Vec::new());
    zi_image_core::encode(&image, format, 85, &mut value).unwrap();
    value.into_inner()
}
#[test]
fn bounded_destination_rejects_growth_and_seeks_without_losing_previous_bytes() {
    let mut output = output::BoundedOutput::new(4);
    output.write_all(b"abcd").unwrap();
    assert!(output.write_all(b"x").is_err());
    assert!(output.seek(SeekFrom::Start(5)).is_err());
    output.seek(SeekFrom::Start(2)).unwrap();
    output.write_all(b"12").unwrap();
    assert_eq!(output.into_bytes(), b"ab12");
}
#[test]
fn native_operations_preserve_format_dimensions_and_recheck_all_three_cleaned_outputs() {
    for format in [ImageFormat::Png, ImageFormat::Jpeg, ImageFormat::WebP] {
        let bytes = encoded(format);
        let options = Options { quality: json!(85) };
        for capability in [INSPECT, CLEAN] {
            let response = process(capability, &options, &bytes, mime(format).unwrap()).unwrap();
            assert_eq!(response.result["report"]["schemaVersion"], 2);
            assert_eq!(response.result["report"]["source"]["displayWidth"], 12);
            assert_eq!(response.result["report"]["source"]["displayHeight"], 7);
            assert_eq!(response.result["report"]["source"]["bytes"], bytes.len());
            let thumbnail = response.resources.last().unwrap();
            assert_eq!(thumbnail.mime, "image/png");
            assert!(thumbnail.bytes.len() <= THUMBNAIL_MAX);
            if capability == CLEAN {
                assert_eq!(response.resources.len(), 2);
                let output = &response.resources[0];
                assert_eq!(output.mime, mime(format).unwrap());
                assert_eq!(
                    response.result["report"]["cleanedPreview"]["bytes"],
                    output.bytes.len()
                );
                assert!(!scan_metadata(&output.bytes).unwrap().has_source_metadata());
                assert!(response.result["report"]["cleanedPreview"]["saved"].is_null());
            } else {
                assert_eq!(response.resources.len(), 1);
                assert!(response.result["report"]["cleanedPreview"].is_null());
            }
        }
    }
}
#[test]
fn strict_parameters_mime_empty_and_corrupt_inputs_fail_without_resource_outputs() {
    let bytes = encoded(ImageFormat::Png);
    let defaults: Options = serde_json::from_str("{}").unwrap();
    assert_eq!(defaults.quality().unwrap(), 85);
    for quality in [
        json!(34),
        json!(96),
        json!(85.5),
        json!(" 85"),
        json!("085"),
        json!(true),
        Value::Null,
    ] {
        assert!(process(CLEAN, &Options { quality }, &bytes, "image/png").is_err());
    }
    for quality in [json!(35), json!(95), json!("35"), json!("95")] {
        assert!(Options { quality }.quality().is_ok());
    }
    assert!(process(CLEAN, &defaults, &bytes, "image/jpeg").is_err());
    assert!(process("invalid", &defaults, &bytes, "image/png").is_err());
    assert!(process(INSPECT, &defaults, &[], "image/png").is_err());
    assert!(
        process(
            INSPECT,
            &defaults,
            b"private invalid metadata value",
            "image/png"
        )
        .is_err()
    );
    assert!(serde_json::from_str::<Options>("{\"quality\":85,\"path\":\"private\"}").is_err());
    assert!(
        !public_failure(&anyhow::anyhow!("private fixture path"))
            .to_string()
            .contains("private")
    );
}
#[test]
fn runtime_fingerprint_is_bounded_anonymous_and_uses_the_native_report_algorithm() {
    let value = provenance();
    let fp = &value["runtimeFingerprint"];
    let canonical = format!(
        "ZiDevTools runtime environment v1\0{}\0{}\0{}\0{}",
        fp["appVersion"].as_str().unwrap(),
        fp["os"].as_str().unwrap(),
        fp["architecture"].as_str().unwrap(),
        fp["buildProfile"].as_str().unwrap()
    );
    assert_eq!(fp["sha256"], format!("{:x}", Sha256::digest(canonical)));
    assert_eq!(value["toolVersion"], TOOL_VERSION);
    assert_eq!(fp.as_object().unwrap().len(), 6);
}
