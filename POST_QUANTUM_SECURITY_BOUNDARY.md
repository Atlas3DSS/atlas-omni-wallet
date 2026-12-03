# Post-Quantum Security Boundary (ePrint 2026/2665)

This specification defines the cryptographic enforcement boundary of `atlas-omni-wallet` against the LDPC-cat fault-tolerant Shor compilation of Pappalardo et al. (Alice & Bob et al.), *"Shor's algorithm compiled on cat qubits: 22 593 qubits for RSA-2048 in 3.14 days"*, IACR ePrint 2026/2665 (19 November 2026, 128 pp.).

> **Scope notice.** Nothing in this repository is a production wallet, and no Solidity verifier contract in `torture/onchain_verify/` has received an external audit or mainnet deployment. Every statement below maps directly to code present in this repository or marks external components as unimplemented.

## 1. Reference Resource Estimates (ePrint 2026/2665)

Pappalardo et al. compile Shor's algorithm at the physical level onto an LDPC-cat flip-chip architecture assuming error-correction cycle time `T_round = 1 us`, decoder reaction time `T_react = 10 us`, circuit-level phase-flip noise `p_Z = 5e-4`, and negligible bit-flips (Tables 1, 2, 7, 29, 31, and 32; Appendices C and D).

| Problem | Regime (ePrint 2026/2665) | Cat qubits | Logical qubits | Expected runtime | Source table |
|---|---|---:|---:|---:|---|
| FFDLP-512 (512-bit prime, 80-bit exp.) | Space-efficient | `5,251` | `208` | `58.5 min` | Table 2 / App. D.2 |
| FFDLP-512 (512-bit prime, 80-bit exp.) | Balanced | `6,656` | `208` | `21.2 min` | Table 1 / App. D.2 |
| FFDLP-512 (10 chips) | Time-efficient | `66,560` | — | `2.6 min` | Table 2 |
| RSA-2048 (bare LDPC-cat, `p_Z = 5e-4`) | Space-efficient | `21,188` | `1,433` | `8.08 days` | Table 2 / Table 33 |
| RSA-2048 (bare LDPC-cat, `p_Z = 5e-4`) | Balanced | `22,593` | `1,433` | `3.14 days` | Table 1 / App. C |
| RSA-2048 (bare LDPC-cat, `p_Z = 1e-3`) | Balanced (`p_Z = 1e-3`) | `25,673` | `1,433` | `3.63 days` | Table 29 |
| RSA-2048 (distance-3 Elevator code) | `1.3 hr` bit-flip time | `44,850` (`~45,000`) | `1,433` | `>= 3.14 days` | Sec. C.9.4 / Table 32 |
| RSA-2048 (10 chips, 7 engines) | Time-efficient | `610,530` | — | `1.25 hours` | Table 2 / Table 35 |
| ECDLP-256 (`secp256k1`, upper bound) | Space-efficient | `28,183` | `1,462` | `146 min` | Table 2 / App. D.3 |
| ECDLP-256 (`secp256k1`, upper bound) | Balanced | `29,588` | `1,462` | `61.8 min` | Table 1 / App. D.3 |
| Generic 254..256-bit prime curve (BN254) | ECDLP-256 regime | `~30,000` | `~1,462` | `~1–2 hours` | Table 7 + App. D.3 |

For generic 256-bit prime curves, Table 7 of ePrint 2026/2665 reports `2^26.33` to `2^26.66` Toffoli gates versus `2^25.78` to `2^26.11` for `secp256k1` (a `~1.46x` Toffoli ratio), placing 254-bit BN254 (`alt_bn128`) in the same `~30,000` cat-qubit, `~1–2 hour` regime.

**Hardware caveat.** ePrint 2026/2665 is a fault-tolerant compilation estimate, not a demonstrated machine. Its bare baseline requires idle bit-flip lifetimes `T_Z >= 101 years` for RSA-2048 (`>= 16.9 years` for ECDLP-256, `>= 1.9 months` for FFDLP-512; Table 31), or `1.3 hours` (`~11.1` photons) when adding a distance-3 Elevator outer code at `+99%` qubit overhead (`44,850` cat qubits; Section C.9.4, Table 32). Experimental cat-qubit bit-flip lifetimes cited in Section C.9.2 remain `15 s` at rest (`> 10 s` driven, `22 s` squeezed cat). Custody systems still must isolate Abelian-HSP assumptions ahead of hardware maturity because on-chain public keys, smart-account upgrade paths, and identity bridges have multi-year migration lead times.

## 2. Mathematical Boundary

RSA factoring, finite-field discrete logarithms (FFDLP), and elliptic-curve discrete logarithms (ECDLP over `secp256k1` and BN254) all reduce to the Abelian Hidden Subgroup Problem (Section A.1 of ePrint 2026/2665) and admit polynomial-time quantum attacks (`O(n^3)`).

Pure hash-based signatures (LMS/HSS under RFC 8554 / NIST SP 800-208 and SLH-DSA under NIST FIPS 205), SHA-256 hash-chained receipts, and deterministic Keccak-256 transaction-digest binding rely solely on unstructured 256-bit hash functions with no Abelian HSP reduction. Shor's algorithm does not apply to them. Generic unstructured quantum search (Grover) provides at most a quadratic preimage speedup, leaving a `2^128` quantum query floor on 256-bit SHA-256 and Keccak-256 preimages (and `O(2^(256/3))` BHT collision complexity with exponential memory and circuit-depth overhead).

## 3. What Is Shor-Immune Today (Shipped Code)

The following components in this repository carry zero RSA, ECDLP, FFDLP, or lattice assumptions:

| Component | Repository path | Cryptographic basis | Verified state and current limits |
|---|---|---|---|
| Stateful LMS/HSS signer & verifier | `torture/vendor/hash-sigs/` (`cisco/hash-sigs` commit `77688282`), `torture/n3_sigs/n3_lms.py` | RFC 8554 / NIST SP 800-208 pure SHA-256 Merkle signatures | `0 / 159,718` leaf reuses across `361` forced kills with external CAS counter; live memory clones still reuse leaves under software execution without a non-exportable hardware module |
| Stateless SLH-DSA signer & verifier | `torture/n3_sigs/n3_slhdsa.py` | NIST FIPS 205 `SLH-DSA-SHA2-128s` and `128f` (pure SHA-256) | Cross-verified OpenSSL `3.5.9` against pure-Python `slh-dsa`; stateless (no leaf-counter rollback hazard) |
| On-chain Solidity hash verifiers | `torture/onchain_verify/contracts/LmsVerifier.sol`, `SlhDsaSha2Verifier.sol` | Pure EVM SHA-256 precompile (`0x02`) | `126 / 126` cases passed on local Anvil (`56` NIST ACVP vectors); median verify gas `772,572` (SLH-DSA-128s), `1,265,951` (LMS H10), `1,268,056` (LMS H15), `2,209,460` (SLH-DSA-128f); unaudited, not deployed on mainnet; `LmsVerifier.sol` checks single-level LMS (`H5..H25`, `LMOTS_SHA256_N32_W8`) only and does not track used leaves or multi-level HSS |
| Verified Ledger receipt chain | `torture/vendor/ledger_neuron_lens_gate.py` (`AlignmentVerifiedLedger`) | SQLite CAS + append-only SHA-256 hash chain (`prev_hash`, `proposal_sha256`, `chain_sha256`) | Deterministic out-of-process commit gate; pure SHA-256 integrity chain |
| Raw-byte authorization gate (decoding and policy layer) | `torture/n4_decoder/safe_tx_gate.py` | Deterministic RLP/ABI/MultiSend decoding + Keccak-256 EIP-712 digest recomputation | Refused Bybit 2025 raw bytes, `27/27` attacks, and `5,999/5,999` corrupted transactions; note that `ecrecover_address` inside `safe_tx_gate.py` checks legacy `secp256k1` Safe owner signatures and belongs to Section 4 below |

## 4. What Is Not Shor-Immune Today (Explicitly Isolated)

The following layers are vulnerable at the ePrint 2026/2665 thresholds and are strictly excluded from any Shor-immunity claim:

1. **Legacy outer Ethereum `secp256k1` EOA transaction envelopes, ECDSA owners, EIP-7702 delegation, and Tier 3 off-chain co-signing.**
   `secp256k1` ECDLP-256 falls at `28,183` cat qubits (`146 min`, space-efficient) to `29,588` cat qubits (`61.8 min`, balanced). Running LMS/HSS or `safe_tx_gate.py` off-chain in front of a legacy Ethereum EOA or an ECDSA-owned Safe (Tier 3) protects approval workflow integrity only; it does not protect on-chain funds once an adversary recovers the exposed `secp256k1` private key and signs directly. Likewise, a Tier 2 smart account that verifies LMS/HSS or SLH-DSA on-chain still fails under Shor if it retains any ECDSA owner, EIP-7702 delegation, or ECDSA contract/guard upgrade key as an alternate authorization route. Required remediation: enforce LMS/HSS or SLH-DSA directly inside an audited on-chain Account Abstraction (AA) / smart-account contract with zero ECDSA fallback or upgrade route (a bundler or relayer key orders submission only and cannot move funds; `ux/ARCHITECTURE.md`).

2. **Classical BN254 (`alt_bn128`) Groth16 proof bridges (external; not implemented in this repository).**
   BN254 is a 254-bit prime elliptic curve in the `~30,000` cat-qubit, `~1–2 hour` ECDLP-256 regime (ePrint 2026/2665 Table 7). Any ZK privacy, rollup, or identity bridge whose soundness depends on BN254 Groth16 allows forged proofs under a Shor adversary even when wallet signing uses LMS/HSS. Required remediation: replace BN254 Groth16 bridge verification with pure-hash FRI-STARK proofs (SHA-256 / hash-only commitments, zero pairing or elliptic-curve assumptions).

3. **Classical ICAO RSA-2048 passport and identity bridges (external; not implemented in this repository).**
   RSA-2048 falls at `21,188` cat qubits (`8.08 days`, space-efficient) to `22,593` cat qubits (`3.14 days`, balanced), or `44,850` (`~45,000`) cat qubits under the 1.3-hour bit-flip Elevator code. Any account-recovery or compliance bridge trusting ICAO RSA-2048 CSCA/DS signatures loses forgery resistance before `secp256k1` does. Required remediation: isolate passport-based identity assertions out of fund-authorization paths until issuers migrate to hash-based signatures and proofs migrate to pure-hash FRI-STARK circuits.

4. **Base-layer chains without hash-based verification and key exchange.**
   Bitcoin, Solana, Cosmos SDK, and Sui do not verify hash-based signatures natively (`ux/CAPABILITY_MATRIX.md`). Encrypted transport and key exchange (KEM) have no hash-only replacement in this design (`ux/ARCHITECTURE.md`).

## 5. Formal Boundary Model (`lean/PqSecurityBoundaryAddendum.lean`)

`lean/PqSecurityBoundaryAddendum.lean` adds a standalone zero-Mathlib Lean 4 formal addendum alongside `lean/ConcurrentCounterAddendum.lean` (outside frozen `BUNDLE.sha256` and `PAPER_SHA256SUMS.txt`). Every theorem is a statement about the formal assumption and authorization-route model defined in that file, not a proof about concrete SHA-256, Solidity bytecode, or physical quantum hardware.

- **28 theorems, 28 `#print axioms` reports** verified on Lean `4.18.0` (matching the repository's existing models) and Lean `4.36.0` plus `leanchecker`: `15` theorems depend on no axioms, `13` depend on `[propext]` only, and `0` depend on `sorryAx`, `Classical.choice`, `Quot.sound`, or custom axioms (`lean/lean_verify_pq_boundary_addendum.log`).
- **Threshold and HSP theorems:** `hash_primitives_not_abelian_hsp`, `hash256_grover_preimage_floor`, `eprint_2026_2665_collapse_order`, `shor_breaks_only_abelian_hsp`, `hash256_shor_immune_all_budgets`, `shor_monotone_in_qubits`, and exact break witnesses for FFDLP-512 (`5,251` / `6,656`), RSA-2048 (`21,188` / `22,593` / `44,850`), and ECDLP-256 (`28,183` / `29,588`).
- **Positive enforcement theorems:** `contract_enforced_hash_account_shor_immune` (any account policy whose every on-chain route enforces at least one non-Abelian hash check is Shor-unforgeable for all `q : Nat`), instantiated for contract-only LMS (`tier2_contract_only_lms_shor_immune`), contract-only SLH-DSA (`tier2_contract_only_slhdsa_shor_immune`), and bypass-free hybrid AND ECDSA+LMS (`tier2_hybrid_and_no_bypass_shor_immune`).
- **Negative bypass theorems:** `legacy_eoa_bypass_breaks_shor_immunity` and `ecdsa_upgrade_bypass_breaks_shor_immunity`, instantiated for Tier 3 LMS-over-EOA (`tier3_lms_over_eoa_forgeable_at_29588`) and Tier 2 AA with an ECDSA upgrade/fallback key (`tier2_aa_with_ecdsa_bypass_forgeable_at_29588`).
- **Bridge soundness theorems:** `bn254_groth16_bridge_breaks_pipeline_at_29588`, `icao_rsa2048_bridge_breaks_pipeline_at_22593`, and `fri_stark_upgrade_restores_shor_soundness` (proving zero Shor soundness breaks across all cat-qubit budgets with the `2^128` Grover floor retained).
