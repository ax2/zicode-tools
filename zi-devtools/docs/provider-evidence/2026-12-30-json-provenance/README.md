# JSON provenance and signed delivery audit, 2026-12-30

Scope: ZiDevTools provider only. Related request: [Tools #39](https://github.com/ax2/zicode-tools/issues/39#issuecomment-8209664339).
Independent branch: `fix/provider-json-provenance`, based on `8b7d03549820f2c34935e8c931055218900a2421`.
The existing dirty checkout at `zi-devtools` was read for frozen candidate evidence and was not edited. No signing, publication, installation, or user-profile access was performed.

## Availability and blockers

- GitHub Release asset metadata was checked for all 70 releases from v0.14.0 through v0.82.0. No `.zicode-plugin` assets were listed. Native app update `.sig` files are not plugin publisher signatures.
- No `.zicode-plugin` was found under the local provider `release` tree. The candidates below are unsigned directories. There is no verified publisher fingerprint or signed upgrade chain in this audited material. This does not prove private or off-machine signed packages never existed.
- This checkout has JSON Object `0.1.1-candidate-03`; it does not have the requested `0.1.0-candidate-06` runtime directory. A candidate-07 revised receipt exists, but a receipt alone is insufficient to verify a missing frozen package. Do not substitute candidate-07 for candidate-06.
- Local timezone candidates use package ID `com.zicode.devtools.timezone`. Their source tool ID is `time-zone`; this is not evidence of a separate signed package `com.zicode.devtools.time-zone`. That separate package and its old/new signed containers remain unavailable in this audited tree.
- Existing local delivery notes describe unsigned development installations. No isolated historical installation with an authenticated original publisher and legacy grants was supplied. No daily user profile was inspected. Synthetic migration tests in Tools #39 remain synthetic evidence; they cannot complete real historical migration acceptance.

To reopen formal signing/upgrade acceptance, the provider custodian must supply already-issued old/new signed containers, their public publisher fingerprint and signature/inventory receipts. To reopen real legacy migration, supply an explicitly disposable historical test installation/profile with its original grant evidence. Do not send private keys or daily user data. Keep these acceptance items blocked until the actual artifacts exist.

## Verified operation source mapping

Each adjacent JSON document binds its mapping to the manifest, catalog, original external receipt, and a complete normalized SHA-256 file inventory. Six candidates / 195 files matched original receipts. All old bytes and original receipts remain unchanged.

| Frozen candidate | Source tool and version |
| --- | --- |
| json-object-0.1.1-candidate-03 | `json@1.3.0` for both `devtools.json.object.inspect` and `devtools.json.object.receive` |
| timezone-0.1.0-candidate-01 | `time-zone@0.1.3` |
| timezone-0.2.0-candidate-01 | `time-zone@0.1.3` |
| regex-replace-0.1.0-candidate-01 | `regex-replace@0.2.0` |
| regex-replace-0.1.0-candidate-02 | `regex-replace@0.2.0` |
| regex-replace-0.2.0-candidate-01 | `regex-replace@0.3.0` |

JSON source catalog uses `tools[].version`; timezone/regex catalogs use `sourceVersion`. The exporter handles those existing provider conventions and rejects conflicting values. Current standalone JSON version is 1.3.1, but the frozen object package declares 1.3.0. Neither standalone latest nor package 0.1.1 may replace that frozen source version.

This external `zi-devtools.operation-provenance/1` document is evidence, not a newly supported Host profile or publisher signature. Studio can review the exact operation mapping for its optional artifact `toolVersion` propagation. Bind any accepted mapping to the installed signed package identity and validated manifest/catalog hashes; never infer provenance from a bare operation ID, unsigned user-provided mapping, package version, or catalog fetched from the latest branch. Version and validate a public Host extension before advertising automatic runtime support. No unsupported fields were inserted into existing manifests or Worker output envelopes.

## Compression preflight

The exact JSON entry `verification/cases/009-reject-envelope-over-48k.request` is 49,153 bytes and produces a 66-byte raw DEFLATE stream at level 6 in this Python/zlib runtime, exceeding ratio 200. Tools #39 reported 65 bytes with its packager; both fail the same bound. The original bytes are a deliberate over-budget negative test and must remain unchanged.

Use ZIP STORE for entries whose actual compressed size would exceed the existing Host ratio limit, then run Host validation on the resulting container. Studio owns that default packager fix. This provider preflight only reports risk; it does not rewrite a signed container or relax the Host bound. The other five audited candidates had no ratio-over-200 entries under this preflight. Actual container validation is still required.

## Validation and replay

- `python -m unittest discover -s scripts -p test_provider_provenance.py -v`: 11 tests passed, including receipt tampering, extra files, wrong identity, missing/duplicate/conflicting/unknown mappings, source/package version distinction, and compressible negative fixtures.
- Six actual candidate exports passed complete inventory verification. The original JSON receipt digest using its original property order was validated before emitting a separate explicit normalized digest; no original digest was replaced.
- `python scripts/sync_tools.py --check`: passed; catalog 154 entries and zero accepted capabilities retained.
- `git diff --check`: passed.
- No Rust code changed and no new Cargo target or runtime copy was created. Rust builds and application acceptance were not run for this Python/evidence-only change.

Replay without overwriting previous evidence:

```powershell
python scripts/provider_provenance.py <frozen-candidate-directory> <original-external-receipt.json> <new-external-output.json>
```

The exporter fails if the output exists, output is inside the frozen candidate, receipt identity/inventory differs, or a linked candidate path is encountered. The generated documents deliberately state `publisherSignatureVerified: false` and `hostProfile: false`.
