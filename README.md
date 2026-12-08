# Failure Modes and Enforcement Boundaries for Stateful Hash-Based Custody and Raw-Byte Transaction Authorization

Preliminary failure-analysis paper, Lean 4 formal model, software validation suites, internal audit, and companion design notes.

> **Scope notice.** Nothing in this repository is a production wallet, and nothing here has received an external security audit. All tests ran in software (QEMU/swtpm/local Anvil) without a hardware security module, physical TPM, or physical power cut. Every result is classified in Section 4.5 of `PAPER_MAIN.md` as recomputed from per-row records, resting on summary fields only, or independently rerun.

## Documents

- **Main paper (23 pp):** [`PAPER_MAIN.pdf`](PAPER_MAIN.pdf) ([Markdown](PAPER_MAIN.md) · [LaTeX](PAPER_MAIN.tex))
- **Companion design notes and call for outside work (8 pp):** [`COMPANION_DESIGN_AND_CTA.pdf`](COMPANION_DESIGN_AND_CTA.pdf) ([Markdown](COMPANION_DESIGN_AND_CTA.md) · [LaTeX](COMPANION_DESIGN_AND_CTA.tex))
- **Internal bundle audit:** [`audit_craig_work_torture/AUDIT_TORTURE_BUNDLE.md`](audit_craig_work_torture/AUDIT_TORTURE_BUNDLE.md)
- **Errata to frozen bundle files:** [`ERRATA.md`](ERRATA.md)

![Measured state-reuse outcomes across validation suites N1 to N3](ux/figures/fig_measured_n1_n3.png)

## Summary of Measured Outcomes

All six software validation suites completed with their specified outcomes across protected configurations and documented unsafe negative controls (details, caveats, and per-row audit status in [`PAPER_MAIN.md`](PAPER_MAIN.md) Sections 4–7):

| Area | Configuration / Suite | Measured Outcome |
|---|---|---|
| Formal model (`lean/`) | Lean `4.18.0`, `OmniWalletFormal_v2.lean` + `ConcurrentCounterAddendum.lean` | `47 + 4 = 51` theorems compiled cleanly; `0 sorryAx`, `0 Classical.choice` |
| Crash & restart (N1, QEMU) | SQLite WAL `synchronous=FULL` vs `OFF` | `0 / 153,696` key reuses (`FULL`) vs `78,259 / 844,435` (`OFF`, negative control) |
| Software TPM & cloning (N2, swtpm) | External NV counter vs VM-copied swtpm vs shared concurrent NV counter | `0` reuses across snapshot/rollback with external counter; `50` on copied swtpm; `29` and `87` under concurrent live copies |
| Real LMS & SLH-DSA (N3) | Separate CAS counter file vs block reservation under live fork | `0 / 159,718` real LMS reuses across `361` forced kills (`batch 1`, CAS file); `30` reuses under forked block reservation (`batch 32`); stateless SLH-DSA unaffected |
| Raw-byte Safe gate (N4) | Executed-byte policy gate against Bybit 2025, attacks, fuzz, mainnet corpus | Refused Bybit 2025 bytes, `27/27` attacks, `5,999/5,999` corrupted tx; passed `2,000/2,000` test ordinary transfers and `223/1,199` mainnet Safe tx under permissive policy |
| On-chain Solidity verifiers (Anvil) | Unaudited `LmsVerifier` & `SlhDsaVerifier` (Solidity `0.8.30`, local Anvil `1.10.1`) | Verified test vectors on local chain; local gas measurements only (not mainnet) |

## Repository Layout

- `PAPER_MAIN.{md,tex,pdf}` — main failure-analysis paper
- `COMPANION_DESIGN_AND_CTA.{md,tex,pdf}` — companion UX/architecture notes and call for outside work
- `lean/` — Lean 4 formal models (`OmniWalletFormal.lean`, `OmniWalletFormal_v2.lean`, `ConcurrentCounterAddendum.lean`) and verification logs
- `torture/` — validation harnesses (`n1_powercut/`, `n2_vtpm/`, `n3_sigs/`, `n4_decoder/`, `onchain_verify/`, `vendor/`, `RESULTS.md`, `results/`, `results_vast/ENV.json`, `results_vast/result.sha256`, `vast/vast_receipt.json`)
- `audit_craig_work/` and `audit_craig_work_torture/` — internal model v1 and torture-bundle audits
- `ux/` — architecture/UX specifications, capability matrix, source snapshots, and vector/raster figures (`figures/`, `screens/`, `index.html`)
- `BUNDLE.sha256` — frozen SHA-256 manifest (`1,004` files covering the test harnesses, raw result bundle, and v2 Lean model)
- `PAPER_SHA256SUMS.txt` — SHA-256 checksums for the six paper files, `ConcurrentCounterAddendum.lean`, and the release archive

## Full Raw Evidence Bundle (`torture/results_vast/`)

To keep the git clone small (`42 MB`), the `523 MB` raw software-run output directory (`torture/results_vast/`, containing SQLite crash streams and local Anvil logs) and the prebuilt `solc` binary (`torture/onchain_verify/bin/solc`) are omitted from git history. The complete `torture/results_vast/` directory is attached to release **`v0.1.0-evidence-bundle`** as `omni_wallet_1226_results_vast.tar.gz` (`94 MB`).

To reconstruct the hashed test-result tree and verify `torture/results_vast/result.sha256`:

```bash
gh release download v0.1.0-evidence-bundle -p omni_wallet_1226_results_vast.tar.gz
sha256sum -c PAPER_SHA256SUMS.txt --ignore-missing
tar -xzf omni_wallet_1226_results_vast.tar.gz -C torture/
(cd torture/results_vast && sha256sum -c result.sha256)
```

Note: `torture/vast/instance_at_start.json`, `instance_at_end.json`, and `instances_after.json` (raw cloud-host IP snapshots) and `torture/onchain_verify/bin/solc` (`solc 0.8.30` binary) are intentionally excluded from public git.

## License

Original code, Lean 4 models, and documentation in this repository are released under the [Apache License 2.0](LICENSE) (matching `Atlas3DSS/atlas-ingine`). Third-party vendored materials retain their respective upstream licenses, including [`cisco/hash-sigs`](https://github.com/cisco/hash-sigs) (commit `77688282`) under `torture/vendor/hash-sigs/` and Safe deployment snapshots under `ux/sources/`.

---

*Open frontier questions & prior-art calls: [nulspec.com/questions](https://nulspec.com/questions/) · Minimal Viable Corpus v1.1 (`btih:6bb952396faccd6d30d9b3e5b76d51b30582cc0b`) — pointers to earlier work or concrete counterexamples are welcome.*
