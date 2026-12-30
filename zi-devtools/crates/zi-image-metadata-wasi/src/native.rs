//! Conformance-only CLI; the Studio plugin never launches this binary.
use anyhow::{Context, Result, ensure};
use std::{
    io::{Read, Write},
    path::Path,
};
use zi_image_metadata_wasi::{CLEAN, INPUT_MAX, INSPECT, Options, mime, process};
fn run() -> Result<()> {
    let args: Vec<String> = std::env::args().collect();
    ensure!(
        args.len() == 5,
        "usage: native inspect|clean INPUT OUTPUT_DIRECTORY QUALITY"
    );
    let capability = match args[1].as_str() {
        "inspect" => INSPECT,
        "clean" => CLEAN,
        _ => anyhow::bail!("invalid operation"),
    };
    let mut bytes = Vec::new();
    std::fs::File::open(&args[2])?
        .take((INPUT_MAX + 1) as u64)
        .read_to_end(&mut bytes)?;
    let format = image::guess_format(&bytes).context("invalid fixture image")?;
    let response = process(
        capability,
        &Options {
            quality: serde_json::json!(args[4]),
        },
        &bytes,
        mime(format)?,
    )?;
    let directory = Path::new(&args[3]);
    ensure!(directory.is_dir(), "fixture output directory absent");
    for (index, blob) in response.resources.iter().enumerate() {
        let mut output = std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(directory.join(format!("{index}.bin")))?;
        output.write_all(&blob.bytes)?;
        output.sync_all()?;
    }
    serde_json::to_writer(std::io::stdout(), &response.result)?;
    Ok(())
}
fn main() {
    if run().is_err() {
        eprintln!("metadata conformance fixture failed");
        std::process::exit(1)
    }
}
