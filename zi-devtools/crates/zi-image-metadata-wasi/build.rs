fn main() {
    if std::env::var("TARGET").as_deref() == Ok("wasm32-wasip1") {
        // Explicit metadata profile only; other resource/compute modules keep their ceilings.
        println!("cargo:rustc-link-arg-bin=zi-image-metadata-wasi=--max-memory=671088640");
    }
}
