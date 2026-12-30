//! UUID v4 formatting shared by native and WASI; entropy failure never produces an identifier.
pub fn from_random_bytes(bytes: [u8; 16]) -> String {
    uuid::Builder::from_random_bytes(bytes)
        .into_uuid()
        .to_string()
}
fn from_entropy<E>(fill: impl FnOnce(&mut [u8]) -> Result<(), E>) -> Result<String, E> {
    let mut bytes = [0u8; 16];
    fill(&mut bytes)?;
    Ok(from_random_bytes(bytes))
}
pub fn generate() -> Result<String, getrandom::Error> {
    from_entropy(getrandom::fill)
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rfc_9562_appendix_a4_vector() {
        assert_eq!(
            from_random_bytes([
                0x91, 0x91, 0x08, 0xf7, 0x52, 0xd1, 0x33, 0x20, 0x5b, 0xac, 0xf8, 0x47, 0xdb, 0x41,
                0x48, 0xa8
            ]),
            "919108f7-52d1-4320-9bac-f847db4148a8"
        );
    }
    #[test]
    fn extreme_bytes_keep_version_and_variant() {
        assert_eq!(
            from_random_bytes([0; 16]),
            "00000000-0000-4000-8000-000000000000"
        );
        assert_eq!(
            from_random_bytes([255; 16]),
            "ffffffff-ffff-4fff-bfff-ffffffffffff"
        );
    }
    #[test]
    fn only_six_fixed_bits_change() {
        for bit in 0..128 {
            let mut original = [0; 16];
            original[bit / 8] = 1 << (bit % 8);
            let parsed = uuid::Uuid::parse_str(&from_random_bytes(original)).unwrap();
            let mut expected = original;
            expected[6] = (expected[6] & 15) | 64;
            expected[8] = (expected[8] & 63) | 128;
            assert_eq!(*parsed.as_bytes(), expected);
        }
    }
    #[test]
    fn entropy_failure_returns_no_output() {
        let result = from_entropy(|bytes| {
            bytes.fill(123);
            Err("fixture unavailable")
        });
        assert_eq!(result, Err("fixture unavailable"));
    }
    #[test]
    fn native_entropy_produces_fresh_well_formed_values() {
        let mut values = std::collections::BTreeSet::new();
        for _ in 0..128 {
            let value = generate().unwrap();
            let parsed = uuid::Uuid::parse_str(&value).unwrap();
            assert_eq!(value.len(), 36);
            assert_eq!(parsed.get_version_num(), 4);
            assert_eq!(parsed.get_variant(), uuid::Variant::RFC4122);
            assert!(values.insert(value));
        }
    }
}
