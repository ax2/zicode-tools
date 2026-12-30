use std::io::{Read, Write};
fn main() {
    let mut bytes = Vec::new();
    if std::io::stdin()
        .take((zi_timestamp_wasi::REQUEST_LIMIT + 1) as u64)
        .read_to_end(&mut bytes)
        .is_err()
    {
        bytes.clear();
    }
    let result = zi_timestamp_wasi::execute_request(&bytes);
    if std::io::stdout().write_all(&result).is_err() {
        std::process::exit(1);
    }
}
