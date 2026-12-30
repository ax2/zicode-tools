//! Bounded resource ABI. The WASI adapter receives bytes only by explicit Host grants.
#[cfg(target_os = "wasi")]
mod wasi;
#[cfg(target_os = "wasi")]
fn main() {
    wasi::main();
}
#[cfg(not(target_os = "wasi"))]
fn main() {
    eprintln!("Use the native conformance binary for fixture checks");
    std::process::exit(1);
}
