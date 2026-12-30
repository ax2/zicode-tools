//! Engineering-only phase probe. Never included in a production plugin package.
#[path = "../../zi-regex-core/src/replacement_engine.rs"]
mod engine;
use std::io::Read;

fn main() {
    let mut input = String::new();
    std::io::stdin()
        .take(256 * 1024)
        .read_to_string(&mut input)
        .unwrap();
    let request: serde_json::Value = serde_json::from_str(&input).unwrap();
    let input = &request["input"];
    let compiled = engine::compile(input["pattern"].as_str().unwrap()).unwrap();
    let _group_count = compiled.group_names().len();
    let count = if input["phase"] == "search" {
        compiled
            .captures_iter(input["text"].as_str().unwrap())
            .count()
    } else {
        0
    };
    println!(
        "{}",
        serde_json::json!({"ok":true,"phase":input["phase"],"matches":count})
    );
}
