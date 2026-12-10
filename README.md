# Failure Modes and Enforcement Boundaries for Stateful Hash-Based Custody and Raw-Byte Transaction Authorization

## What We Cannot Say

`certifies_zero_unknowns: false`

- **Not a production wallet and not externally audited.** No chain adapter, pre-signing request decoder, on-chain guard contract, or production signer exists in this repository. Only an internal agent review (`audit_craig_work_torture/AUDIT_TORTURE_BUNDLE.md`) was performed, and that review reran only Lean 4 compilation; no test harness, gate verdict, signature verification, or Solidity contract review was rerun independently, and no existing wallet was tested or compared.
- **No hardware testing or physical durability evidence.** Every run used software emulation (`QEMU 6.2.0` raw disks with `cache=writeback`, `swtpm 0.6.3`, a locked `fsync`ed file on the same host as the LMS CAS counter, and local `Anvil 1.10.1`) with zero physical power cuts, zero block-layer write-drop replay (e.g., `dm-log-writes`), zero physical TPMs, zero NIST SP 800-208 HSMs, and zero Ethereum mainnet deployments. N1 `SIGKILL` tests write-before-release ordering against guest page-cache loss, not physical storage flush durability.
- **Summary-only evidence and on-host script edits.** Per `PAPER_MAIN.md` Section 4.5, headline counts for all of N3 LMS (`0 / 159,718` signatures, `361` kills), N3 SLH-DSA, N4 mutation fuzz (`0 / 5,999` passing), and N2 refusal/counter/TPM-kill metrics rest on summary JSON fields only because per-signature logs and mutant rows were not retained. Both N2 (`n2_vtpm.py`) and N3 (`n3_lms.py`) passed on second attempts after on-host edits—including a revised N3 burn pass criterion after `n3_lms_attempt1` recorded `pass: false` (with `0` reused leaves)—and the attempt-1 script versions and relaunch commands are absent from the bundle. The N1–N4 test programs exit `0` regardless of their `pass` field (`ERRATA.md`), and three records in the passing N3 run (`BUDGET_CAP_EXCEEDED` at stdout start, H10/H10 `150` kills vs `91` logged starts, and omission of each arm's final crash from burn-per-crash) remain unexplained or only partly explained.
- **Execution-gate boundaries (`torture/n4_decoder/safe_tx_gate.py`).** The gate was tested only on already-executed Ethereum Safe transaction bytes, showing a post-signing decision rather than pre-signing prevention. Its spending-cap window and Safe nonce live in volatile Python memory, `now` is a caller-supplied argument (no gate-restart or adversarial clock-manipulation test was run), and `Policy.safe_nonce` defaults to `None`, which skips SafeTx hash and owner-signature verification (the `1,200`-tx / `1,199`-decoded mainnet corpus ran with `safe_nonce=None` and `require_signatures=False`). Bitcoin regtest and Solana local validators were not run.
- **Abstract formal model, unaudited contracts, and unsigned manifest.** The `51` Lean 4 theorems apply to an abstract state machine with no refinement proof linking them to the Python, C, or Solidity code; byte-level decoding, signature-threshold checks, sliding cap windows, gate persistence, clocks, and lost writes are not modelled. `BUNDLE.sha256` (`1,004` entries) is unsigned and excludes `lean/ConcurrentCounterAddendum.lean`, `ux/`, and `38` files under hashed folders (`10` `.pyc`, `28` under `torture/vendor/hash-sigs/.git/`). `LmsVerifier` and `SlhDsaSha2Verifier` are unaudited and unreviewed by the internal auditor, `LmsVerifier` does not track used leaves, LMS `H20` was not run on chain (`LMS_SHA256_M32_H20_W8: null` in `onchain_verify.json`), and mainnet bytecode fixtures were fetched at `latest` without a pinned block number.
- **Post-audit edits and release drift.** `AUDIT_TORTURE_BUNDLE.md` Section 6 delta-checked `PAPER_MAIN.md` at `e7ec2b60` (`903` lines) and `COMPANION_DESIGN_AND_CTA.md` at `137d9cd1` (`320` lines), whereas `HEAD` includes later edits (commit `8dce2c0f`: `PAPER_MAIN.md` `2621e025`, `969` lines; `COMPANION_DESIGN_AND_CTA.md` `41941c7c`, `332` lines) and rebuilt repository PDFs (`291,888` B / `23` pp and `201,230` B / `9` pp) that differ from the earlier PDFs uploaded to release `v0.1.0-evidence-bundle` (`289,585` B and `198,620` B / `8` pp). Twenty source rows in `ux/CAPABILITY_MATRIX.md` remain to be re-checked against primary sources.

## What We Can Falsify

| ID | Falsifiable Statement | Binary Kill Condition | Status |
|---|---|---|---|
| F1 | `lean/OmniWalletFormal_v2.lean` (`47` theorems) and `lean/ConcurrentCounterAddendum.lean` (`4` theorems) compile with exit code `0` under Lean `4.18.0`, with `0 sorryAx`, `0 Classical.choice`, and `51` axiom reports (`47` on `[propext, Quot.sound]`, `3` on `[propext]`, `1` on no axioms). | Running Lean `4.18.0` on either file exits non-zero, omits any theorem, or reports `sorryAx`, `Classical.choice`, or an added axiom. | `not yet falsified` |
| F2 | Every tracked file in `PAPER_SHA256SUMS.txt` (`9` entries, including `omni_wallet_1226_results_vast.tar.gz` from `v0.1.0-evidence-bundle`) and all `648` unpacked files in `torture/results_vast/result.sha256` match their recorded SHA-256 checksums (`BUNDLE.sha256` covers `1,004` frozen files). | `sha256sum -c PAPER_SHA256SUMS.txt --ignore-missing` or `(cd torture/results_vast && sha256sum -c result.sha256)` exits non-zero on any mismatch. | `not yet falsified` |
| F3 | Under QEMU `SIGKILL` emulator cuts (`116` guests, `1,392` cuts per mode in `torture/n1_powercut/n1_powercut.py`), SQLite WAL `synchronous=FULL` recorded `0` reused leaves across `153,696` parsed releases (`153,699` after the `ERRATA.md` last-line recount), whereas `synchronous=NORMAL` reused `78,259` of `844,435` (`78,270` of `844,448` recounted) across `116/116` guests. | Re-parsing `torture/results_vast/n1_powercut/streams/` or rerunning `n1_powercut.py` under `synchronous=FULL` observes any leaf index released in two distinct boots. | `not yet falsified` |
| F4 | Stateful hash-based leaf reuse is prevented when a virtual TPM sits inside a rolled-back/copied VM snapshot (`N2`), when two live signers share a check-then-increment NV counter (`N2`), when an LMS ledger rolls back without an outside counter (`N3`), or when a live-forked LMS signer reserves batches of `1,024` leaves (`N3`). | Any leaf index is released more than once or signed over two distinct messages in those arrangements. Observed counterexamples: `50` reuses on copied/rolled-back `swtpm`, `29/196` and `87/203` reuses on concurrent live `swtpm` clones, `50` LMS leaves signed twice on unguarded ledger rollback, and `30` LMS leaves reused on forked `batch 1,024` reservation. | `falsified` |
| F5 | In `n3_lms.result.json` summary fields (`torture/n3_sigs/n3_lms.py`), the locked `fsync`ed CAS counter file recorded `0` LMS leaf reuses across `361` forced kills (`158,723` signatures / `332` kills at `batch 1,024` across H10, H15, H20, H10/H10; `995` signatures / `29` kills at `batch 1` on H10) and `0` reuses across `batch 1` live forks (`30` refused between calls; `29` refused and `1` same-leaf same-message duplicate inside the callback); SLH-DSA cross-verified `86/86` valid and rejected `166/166` tampered signatures. | Rerunning `n3_lms.py` or `n3_slhdsa.py` with full per-signature logging produces any leaf index signed over two distinct messages in a protected kill or `batch 1` fork arm, or any SLH-DSA cross-verification failure / tampered-signature acceptance. (Original per-signature logs were not retained.) | `not yet falsified` |
| F6 | Against executed transaction bytes (`torture/n4_decoder/safe_tx_gate.py`, `n4_anvil.py`, `n4_mainnet.py`), the gate blocked the Bybit 2025 raw transaction (`DELEGATECALL_UNLISTED_TARGET`), `27/27` attack transactions (`24` with 3 valid owner signatures, `3` signature/nonce attacks by design), and `5,999/5,999` mutated transactions (`604` executable by Safe; summary-only), while passing `2,000/2,000` test-generated ordinary transfers and `223/1,199` strictly decoded mainnet Safe calls (from `1,200` selected) under a permissive policy (`safe_nonce=None`, `require_signatures=False`). | Rerunning `n4_anvil.py` and `n4_mainnet.py` allows the Bybit 2025 fixture, any of the `27` attack fixtures, or any policy-violating mutant to pass `safe_tx_gate.py`, or disagrees with any of the `1,199` mainnet `ExecutionSuccess` SafeTx hashes. | `not yet falsified` |
| F7 | On local Anvil `1.10.1` (`Solidity 0.8.30`, `--optimize --optimize-runs 200 --via-ir`), `VerifyHarness.sol` wrapping `LmsVerifier` and `SlhDsaSha2Verifier` (plus `2` `ecrecover` ECDSA cases and `3` `noop` calldata baselines) matched `126/126` local test cases (`21` valid signatures + `3` `noop` calldata baselines accepted; `102/102` invalid rejected; PQ verifier gas `749,371`–`2,233,470`, transaction gas up to `2,668,296` on NIST ACVP `SLH-DSA-SHA2-128f`). | Rerunning `torture/onchain_verify/run_onchain_verify.py` against the recorded vectors produces any false acceptance, false rejection, or transaction revert among the `126` cases. | `not yet falsified` |
| F8 | Zero leaf reuse and policy enforcement hold under physical power loss or a block layer that drops unflushed writes (`dm-log-writes`), under physical TPM/HSM custody, before owner signing via a pre-signing request decoder, or across gate restarts and adversarial clock manipulation against `safe_tx_gate.py`. | Any leaf reuse under physical power-cut / `dm-log-writes` / hardware counter tests, or any policy bypass across gate restart, adversarial clock manipulation, or pre-signing request substitution. | `untested` |

## What We Cannot Falsify

The following items are chosen human commitments quarantined with zero weight inside formal or empirical verdicts:

- **Research scope selection:** Focusing this release on Ethereum Safe raw-byte authorization and hash-based signature state failures (`LMS` RFC 8554 / SP 800-208 and `SLH-DSA` FIPS 205), while deferring production wallet engineering, chain adapters, pre-signing decoders, and comparative wallet benchmarks.
- **Companion architecture and UX design preferences:** The five-layer architecture, enforcement-tier taxonomy, "Zero Chrome" signing view, Power Mode boundary, and open engineering call-to-action priorities described in `COMPANION_DESIGN_AND_CTA.md` and `ux/`.
- **Threat-model framing:** Separating adversary `R` (request/display compromise) from adversary `S` (signing-host compromise) and selecting fail-closed raw-byte policy rules (blocking unlisted `DELEGATECALL`, enforcing allowlists, spending caps, and time-locks) as the baseline policy design.
- **Repository packaging and exclusion choices:** Distributing the `523 MB` raw `torture/results_vast/` tree (`94 MB` tarball) via GitHub release `v0.1.0-evidence-bundle` to keep git clones small (`42 MB`), and excluding raw cloud-host IP snapshots and the prebuilt `solc` binary from git history.
- **Licensing and attribution choices:** Releasing original code, Lean 4 models, and documentation under Apache License 2.0 (matching `Atlas3DSS/atlas-ingine`), retaining upstream licenses on vendored materials (`cisco/hash-sigs` commit `77688282` and Safe deployment snapshots), and soliciting prior art or counterexamples via `nulspec.com/questions` and Minimal Viable Corpus v1.1.

## Documents

Preliminary failure-analysis paper, Lean 4 formal model, software validation suites, internal audit, and companion design notes. Every result is classified in Section 4.5 of `PAPER_MAIN.md` as recomputed from per-row records, resting on summary fields only, or independently rerun.

- **Main paper (23 pp):** [`PAPER_MAIN.pdf`](PAPER_MAIN.pdf) ([Markdown](PAPER_MAIN.md) · [LaTeX](PAPER_MAIN.tex))
- **Companion design notes and call for outside work (9 pp):** [`COMPANION_DESIGN_AND_CTA.pdf`](COMPANION_DESIGN_AND_CTA.pdf) ([Markdown](COMPANION_DESIGN_AND_CTA.md) · [LaTeX](COMPANION_DESIGN_AND_CTA.tex))
- **Internal bundle audit:** [`audit_craig_work_torture/AUDIT_TORTURE_BUNDLE.md`](audit_craig_work_torture/AUDIT_TORTURE_BUNDLE.md)
- **Errata to frozen bundle files:** [`ERRATA.md`](ERRATA.md)

![Measured state-reuse outcomes across validation suites N1 to N3](ux/figures/fig_measured_n1_n3.png)

## Summary of Measured Outcomes

All six software validation suites ran across protected configurations and documented unsafe negative controls. N2 and N3 passed on second attempts after on-host script edits (including a revised N3 burn pass criterion after attempt 1 returned `pass: false`), and N1–N4 scripts exit `0` regardless of their `pass` field (details, caveats, and per-row Section 4.5 audit status in [`PAPER_MAIN.md`](PAPER_MAIN.md) Sections 4–7 and [`ERRATA.md`](ERRATA.md)):

| Area | Configuration / Suite | Measured Outcome |
|---|---|---|
| Formal model (`lean/`) | Lean `4.18.0`, `OmniWalletFormal_v2.lean` + `ConcurrentCounterAddendum.lean` | `47 + 4 = 51` theorems compiled cleanly against the abstract model; `0 sorryAx`, `0 Classical.choice` (`47` on `[propext, Quot.sound]`, `3` on `[propext]`, `1` on no axioms; addendum outside `BUNDLE.sha256`; rerun by internal auditor) |
| Crash & restart (N1, QEMU) | SQLite WAL `synchronous=FULL` vs `NORMAL` (`cache=writeback` raw disk, `116` guests, `1,392` cuts/mode) | `0 / 153,696` key reuses (`FULL`; `153,699` after `ERRATA.md` last-line recount) vs `78,259 / 844,435` (`NORMAL`, negative control; `78,270 / 844,448` recounted across `116/116` guests; recomputed from per-row records; tests write-before-release ordering, not physical flush durability) |
| Software TPM & cloning (N2, swtpm) | External `swtpm` NV counter vs VM-copied `swtpm` vs shared concurrent NV counter | `0` reuses across snapshot/rollback (`160` released, `50/50` refused) and sequential clone (`70` released, `50/50` refused) with external counter; `50` on copied `swtpm`; `29/196` and `87/203` under concurrent live copies (unsupported mode, not part of `pass`; second attempt added `tpm2_flushcontext`; refusal, counter, and TPM-kill counts are summary-only) |
| Real LMS & SLH-DSA (N3) | Separate locked `fsync`ed CAS counter file vs block reservation under crash and live fork | `0 / 159,718` real LMS reuses across `361` forced kills (`batch 1,024` across H10/H15/H20/H10-H10: `158,723` sigs / `332` kills; `batch 1` on H10: `995` sigs / `29` kills); `30` reuses under forked block reservation (`batch 1,024`; forked `batch 1` gave `0` reuses and `30` refused; persist-late `batch 16` control gave `25` reuses in `6` kills); stateless SLH-DSA `86/86` cross-verified and `166/166` tampered rejected (all N3 figures are summary-only; LMS passed on second attempt) |
| Raw-byte Safe gate (N4) | Executed-byte policy gate against Bybit 2025, attacks, fuzz, mainnet corpus | Refused Bybit 2025 bytes, `27/27` attacks (`24` with 3 valid owner signatures, `3` signature/nonce attacks by design), and `5,999/5,999` corrupted tx (`604` executable by Safe; summary-only); passed `2,000/2,000` test-generated ordinary transfers and `223/1,199` decoded mainnet Safe tx (`1,200` selected) under permissive policy (`safe_nonce=None`, `require_signatures=False`) |
| On-chain Solidity verifiers (Anvil) | Unaudited `LmsVerifier` & `SlhDsaSha2Verifier` via `VerifyHarness` (Solidity `0.8.30`, local Anvil `1.10.1`) | `126/126` local-chain cases matched (`21` valid signatures incl. `1` `ecrecover` + `3` `noop` calldata baselines accepted; `102/102` invalid rejected incl. `1` `ecrecover`; `749,371`–`2,233,470` PQ verifier gas; local gas measurements only, not mainnet; LMS `H20` not run on chain; `LmsVerifier` does not track used leaves) |

## Repository Layout

- `PAPER_MAIN.{md,tex,pdf}` — main failure-analysis paper
- `COMPANION_DESIGN_AND_CTA.{md,tex,pdf}` — companion UX/architecture notes and call for outside work
- `lean/` — Lean 4 formal models (`OmniWalletFormal.lean`, `OmniWalletFormal_v2.lean`, `ConcurrentCounterAddendum.lean`) and verification logs
- `torture/` — validation harnesses (`n1_powercut/`, `n2_vtpm/`, `n3_sigs/`, `n4_decoder/`, `onchain_verify/`, `vendor/`, `RESULTS.md`, `results/`, `results_vast/ENV.json`, `results_vast/result.sha256`, `vast/vast_receipt.json`)
- `audit_craig_work/` and `audit_craig_work_torture/` — internal model v1 and torture-bundle audits
- `ux/` — architecture/UX specifications, capability matrix, source snapshots, and vector/raster figures (`figures/`, `screens/`, `index.html`)
- `BUNDLE.sha256` — frozen SHA-256 manifest (`1,004` files covering the test harnesses, raw result bundle, and v2 Lean model)
- `PAPER_SHA256SUMS.txt` — SHA-256 checksums for the six paper files, `ConcurrentCounterAddendum.lean`, `BUNDLE.sha256`, and the release archive

## Full Raw Evidence Bundle (`torture/results_vast/`)

To keep the git clone small (`42 MB`), the `523 MB` raw software-run output directory (`torture/results_vast/`, containing SQLite crash streams and local Anvil logs) and the prebuilt `solc` binary (`torture/onchain_verify/bin/solc`) are omitted from git history. The complete `torture/results_vast/` directory is attached to release **`v0.1.0-evidence-bundle`** as `omni_wallet_1226_results_vast.tar.gz` (`94 MB`).

To reconstruct the hashed test-result tree and verify `torture/results_vast/result.sha256`:

```bash
gh release download v0.1.0-evidence-bundle -p omni_wallet_1226_results_vast.tar.gz
sha256sum -c PAPER_SHA256SUMS.txt --ignore-missing
tar -xzf omni_wallet_1226_results_vast.tar.gz -C torture/
(cd torture/results_vast && sha256sum -c result.sha256)
```

Note: `torture/vast/instance_at_start.json`, `instance_at_end.json`, and `instances_after.json` (raw cloud-host IP snapshots) and `torture/onchain_verify/bin/solc` (`solc 0.8.30` binary) are intentionally excluded from public git. The PDFs in git history were rebuilt in commit `8dce2c0f` after the initial `v0.1.0-evidence-bundle` release upload; verify against `PAPER_SHA256SUMS.txt` on the branch you inspect.

## License

Original code, Lean 4 models, and documentation in this repository are released under the [Apache License 2.0](LICENSE) (matching `Atlas3DSS/atlas-ingine`). Third-party vendored materials retain their respective upstream licenses, including [`cisco/hash-sigs`](https://github.com/cisco/hash-sigs) (commit `77688282`) under `torture/vendor/hash-sigs/` and Safe deployment snapshots under `ux/sources/`.

---

*Open frontier questions & prior-art calls: [nulspec.com/questions](https://nulspec.com/questions/) · Minimal Viable Corpus v1.1 (`btih:6bb952396faccd6d30d9b3e5b76d51b30582cc0b`) — pointers to earlier work or concrete counterexamples are welcome.*
