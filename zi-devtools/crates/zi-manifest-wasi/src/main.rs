use std::io::{Read, Write};
fn main() {
    let mut input = Vec::new();
    if std::io::stdin()
        .take((zi_manifest_wasi::REQUEST_LIMIT + 1) as u64)
        .read_to_end(&mut input)
        .is_err()
    {
        input.clear();
    }
    if std::io::stdout()
        .write_all(&zi_manifest_wasi::execute_request(&input))
        .is_err()
    {
        std::process::exit(1);
    }
}
