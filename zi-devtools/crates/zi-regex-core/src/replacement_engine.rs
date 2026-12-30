//! Preserve syntax/capture semantics while bounding optional engine construction.
use anyhow::{Context, Result};
use regex_automata::{Anchored, Input, MatchKind, meta, util::captures::Captures};

pub(super) struct Compiled {
    regex: meta::Regex,
    minimum_bytes: Option<usize>,
}

impl Compiled {
    pub(super) fn group_names(&self) -> Vec<Option<String>> {
        self.regex
            .group_info()
            .pattern_names(regex_automata::PatternID::ZERO)
            .map(|name| name.map(str::to_owned))
            .collect()
    }

    pub(super) fn captures_iter<'a>(
        &'a self,
        text: &'a str,
    ) -> Box<dyn Iterator<Item = Captures> + 'a> {
        // If at least 128 bytes are required and only at most 64 excess bytes
        // remain, there can be at most one non-overlapping match. Searching
        // anchored at each possible UTF-8 start avoids thousands of impossible
        // late NFA threads. Keep the whole haystack for assertions/look-behind.
        if self.minimum_bytes.is_some_and(|minimum| {
            minimum >= 128 && text.len() >= minimum && text.len() - minimum <= 64
        }) {
            return Box::new(
                std::iter::once_with(move || {
                    let last = text.len() - self.minimum_bytes.unwrap();
                    let mut captures = self.regex.create_captures();
                    for start in 0..=last {
                        if !text.is_char_boundary(start) {
                            continue;
                        }
                        self.regex.captures(
                            Input::new(text)
                                .range(start..text.len())
                                .anchored(Anchored::Yes),
                            &mut captures,
                        );
                        if captures.is_match() {
                            return Some(captures);
                        }
                    }
                    None
                })
                .flatten(),
            );
        }
        Box::new(self.regex.captures_iter(text))
    }
}

pub(super) fn compile(pattern: &str) -> Result<Compiled> {
    let hir = regex_syntax::Parser::new()
        .parse(pattern)
        .context("正则表达式无效")?;
    let minimum_bytes = hir.properties().minimum_len();
    let regex = meta::Regex::builder()
        .configure(
            meta::Config::new()
                .match_kind(MatchKind::LeftmostFirst)
                .utf8_empty(true)
                .nfa_size_limit(Some(10 * (1 << 20)))
                .hybrid_cache_capacity(2 * (1 << 20))
                .dfa(false)
                // Small expressions can capture large text in a single pass.
                // Avoid eagerly constructing that optional engine for long
                // expressions; both paths keep the same language and limits.
                .onepass(pattern.len() <= 256),
        )
        .build_from_hir(&hir)
        .context("正则表达式无效")?;
    Ok(Compiled {
        regex,
        minimum_bytes,
    })
}
