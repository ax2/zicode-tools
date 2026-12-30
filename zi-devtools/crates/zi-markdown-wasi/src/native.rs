//! Fixture-only native adapter; never shipped as a Studio runtime dependency.
use anyhow::{Result, ensure};
use std::io::{Read, Write};
fn run() -> Result<()> {
    let args = std::env::args().collect::<Vec<_>>();
    ensure!(
        (3..=4).contains(&args.len()),
        "expected input, fresh output and optional file/draft mode"
    );
    let mode = match args.get(3).map(String::as_str).unwrap_or("file") {
        "file" => zi_markdown_wasi::SourceMode::File,
        "draft" => zi_markdown_wasi::SourceMode::Draft,
        _ => anyhow::bail!("invalid source mode"),
    };
    let mut bytes = Vec::new();
    std::fs::File::open(&args[1])?
        .take((zi_markdown_core::MAX_MARKDOWN_BYTES + 1) as u64)
        .read_to_end(&mut bytes)?;
    let response = zi_markdown_wasi::process(
        zi_markdown_wasi::CAPABILITY,
        &zi_markdown_wasi::Options { source_mode: mode },
        &bytes,
        "text/markdown",
    )?;
    let mut output = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&args[2])?;
    output.write_all(&response.html)?;
    output.sync_all()?;
    serde_json::to_writer(std::io::stdout(), &response.result)?;
    Ok(())
}
fn main() {
    if run().is_err() {
        eprintln!("Markdown conformance fixture failed");
        std::process::exit(1);
    }
}
