#[cfg(target_os = "wasi")]
mod wasi;
#[cfg(target_os = "wasi")]
fn main() {
    wasi::main();
}
#[cfg(not(target_os = "wasi"))]
fn main() {
    eprintln!("Use the native conformance binary for generated fixtures");
    std::process::exit(1);
}
