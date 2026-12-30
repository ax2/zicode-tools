use std::io::{Error, Result, Seek, SeekFrom, Write};

/// A seekable encoder destination that refuses growth before allocation.
pub(crate) struct BoundedOutput {
    bytes: Vec<u8>,
    position: usize,
    limit: usize,
}
impl BoundedOutput {
    pub(crate) fn new(limit: usize) -> Self {
        Self {
            bytes: Vec::new(),
            position: 0,
            limit,
        }
    }
    pub(crate) fn into_bytes(self) -> Vec<u8> {
        self.bytes
    }
}
impl Write for BoundedOutput {
    fn write(&mut self, bytes: &[u8]) -> Result<usize> {
        let end = self
            .position
            .checked_add(bytes.len())
            .filter(|end| *end <= self.limit)
            .ok_or_else(|| Error::other("metadata output budget exceeded"))?;
        if end > self.bytes.len() {
            self.bytes
                .try_reserve_exact(end - self.bytes.len())
                .map_err(Error::other)?;
            self.bytes.resize(end, 0);
        }
        self.bytes[self.position..end].copy_from_slice(bytes);
        self.position = end;
        Ok(bytes.len())
    }
    fn flush(&mut self) -> Result<()> {
        Ok(())
    }
}
impl Seek for BoundedOutput {
    fn seek(&mut self, from: SeekFrom) -> Result<u64> {
        let next = match from {
            SeekFrom::Start(offset) => i128::from(offset),
            SeekFrom::Current(offset) => self.position as i128 + i128::from(offset),
            SeekFrom::End(offset) => self.bytes.len() as i128 + i128::from(offset),
        };
        if !(0..=self.limit as i128).contains(&next) {
            return Err(Error::other("metadata output seek exceeded"));
        }
        self.position = next as usize;
        Ok(self.position as u64)
    }
}
