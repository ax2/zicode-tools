//! Shared streaming digest computation. Resource access and file identity remain
//! the responsibility of the caller, not of this path-free calculation core.
pub mod manifest;

use sha2::{Digest, Sha256, Sha512};

#[derive(Default)]
pub struct FileHasher {
    sha256: Sha256,
    sha512: Sha512,
}

pub struct FileHashes {
    pub sha256: String,
    pub sha512: String,
}

impl FileHasher {
    pub fn update(&mut self, bytes: &[u8]) {
        self.sha256.update(bytes);
        self.sha512.update(bytes);
    }

    pub fn finish(self) -> FileHashes {
        FileHashes {
            sha256: format!("{:x}", self.sha256.finalize()),
            sha512: format!("{:x}", self.sha512.finalize()),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn known_digests_are_independent_of_chunking() {
        let mut hash = FileHasher::default();
        hash.update(b"a");
        hash.update(b"");
        hash.update(b"bc");
        let result = hash.finish();
        assert_eq!(
            result.sha256,
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
        assert_eq!(
            result.sha512,
            "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f"
        );
    }

    #[test]
    fn empty_input_has_standard_digests() {
        let result = FileHasher::default().finish();
        assert_eq!(
            result.sha256,
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        );
        assert_eq!(
            result.sha512,
            "cf83e1357eefb8bdf1542850d66d8007d620e4050b5715dc83f4a921d36ce9ce47d0d13c5d85f2b0ff8318d2877eec2f63b931bd47417a81a538327af927da3e"
        );
    }
}
