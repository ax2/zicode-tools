fn main() {
    if std::env::var("TARGET").as_deref() == Ok("wasm32-wasip1") {
        println!("cargo:rustc-link-arg-bin=zi-markdown-wasi=--max-memory=268435456");
    }
}
