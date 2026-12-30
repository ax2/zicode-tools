use anyhow::{Context, Result, anyhow};
use qrcode::{Color, QrCode};
pub struct QrImage {
    pub rgba: Vec<u8>,
    pub side: u32,
}
pub fn generate_qr(input: &str) -> Result<QrImage> {
    if input.is_empty() {
        return Err(anyhow!("请输入二维码内容"));
    }
    if input.len() > 2_048 {
        return Err(anyhow!("二维码内容不能超过 2048 字节"));
    }
    let code = QrCode::new(input.as_bytes()).context("内容无法编码为二维码")?;
    let width = code.width();
    const SCALE: usize = 6;
    const QUIET: usize = 4;
    let side = (width + QUIET * 2) * SCALE;
    let mut rgba = vec![255; side * side * 4];
    for (index, color) in code.to_colors().iter().enumerate() {
        if *color == Color::Dark {
            let x0 = (index % width + QUIET) * SCALE;
            let y0 = (index / width + QUIET) * SCALE;
            for y in y0..y0 + SCALE {
                for x in x0..x0 + SCALE {
                    let offset = (y * side + x) * 4;
                    rgba[offset..offset + 3].fill(0);
                }
            }
        }
    }
    Ok(QrImage {
        rgba,
        side: side as u32,
    })
}
