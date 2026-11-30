# Claims check of the capability matrix v0.1: where each required edit stands

Checked against `ux/CAPABILITY_MATRIX.md` v0.3 on 2026-11-29. Edits 1 to 9 are the tier-table, no-bypass and
section (d) items of `CLAIMS_CHECK_matrix_v0.1.txt`. All nine were already made in v0.2 by the document's author;
each was re-read against the current text. v0.3 added measured results and pending cells and changed no tier cell.

| Edit | What changed, and where | Status |
|---|---|---|
| 1. Solana allowlist and velocity cap | Section (a), Solana row: both cells read "2 for the spending-limit path (C3.2); threshold proposals 3, with the time lock (C3.3)". The time-lock cell says whether the spending-limit path waits for it is not confirmed. (b) Solana and the H3 cell say the same. Figure: both cells drawn "2 / 3" | applied |
| 2. Osmosis | Section (a), Cosmos row: hash-based cell is "3. Osmosis: 2† only if the classic key can be disabled: not confirmed"; no Osmosis dagger remains in the velocity cell. (b) Cosmos says a contract there enforces nothing against the classic key. Figure shows 3 | applied |
| 3. Ethereum time-lock and Squads address | Section (a): time-lock cell cites a chain query for the Delay mastercopy (A3.16) and limits tier 2 to module-initiated transactions; owner-signed is 2†. Paragraph under the table says the Squads address is from the README (C3.1) and a chain query found an executable account (C3.4) | applied |
| 4. "EVM L2s" row | Renamed "Ethereum L2s" in (a), (b) and (c). First cell: "EVM-equivalent L2s: not confirmed (no row)"; Starknet named as not an EVM chain. No "EVM L2s" string remains in `ux/*.md` or the figure data | applied |
| 5. Dagger definition | Header: "The cost of verifying a hash-based signature on-chain is not estimated in any source row, so a dagger does not show that the route is feasible." v0.3 adds that a first local measurement exists and that it is not a deployed verifier, so every dagger stands | applied; v0.3 wording added, see note A |
| 6. No-bypass condition, H2, Ethereum | Section (c), Ethereum H2 cell: protected only in a contract account that accepts only a hash-based signature and that no ECDSA key can upgrade; exposed with an ECDSA owner or an EIP-7702 delegation. "Limits that apply in every row": bundler or relayer key decides only who submits; token admin keys are outside the design | applied |
| 7. No-bypass condition, H3 twin | Section (c), Ethereum H3 cell: tier 2 rules hold only if the keys on the host cannot remove or route around the contract (A3.8 to A3.11). Control-change list in (a): `setGuard`, `setModuleGuard`, `enableModule`, owner add, remove and swap, threshold change, fallback handler change. (b): the guard must refuse or time-lock those calls. Solana H3 cell: threshold proposals and the config authority | applied |
| 8. Section (d), executed against approved | (d) now has "What was executed", "What the signers approved" (EIP-712 `SafeTx` hash, A3.12) and "What this design's gate would have seen", by form of request; a hash-only request is a BLOCK. Decoder list in (a) adds EIP-712 typed data, the `SafeTx` struct and `approveHash`. Source row A3.12 added. v0.3 adds "What was tested (N4)": the executed bytes, not a signing request | applied; v0.3 result added, see note B |
| 9. Safe batches | Decoder list in (a) and a bullet in (b): a batch is a delegatecall to MultiSend with packed inner transactions; the call-only library is the one to list. Sourced from the Safe repository (A3.14, A3.15). Deployed addresses remain in the not-looked-up list | applied |

Items 10 to 19 of the same file (wording wider than the row, and the two items from the Lean audit) are recorded
as done in the matrix's review log for v0.2. They were not re-checked here.

## Notes

A. Edit 5 asked for "not estimated". That was true of the source rows and still is. Since then verification gas
was measured on a local Anvil chain with our own unaudited contracts
(`torture/onchain_verify/results/onchain_verify.json`, 126 of 126 cases as expected). The matrix keeps the
sentence, scopes it to the source rows, and reports the measurement in "Test results so far" as a local cost, not
a mainnet cost and not a deployed verifier.

B. The N4 result in (d) is for the executed transaction's raw bytes. No decoder for a typed-data signing request
exists, so the two "would have seen" bullets remain design statements. The matrix says so.

## Cells left pending, with the file each will come from

| Where in the matrix | Pending value | Source file |
|---|---|---|
| "Test results so far", N4 live Safe row | ordinary transfers passed and executed, attack variants blocked, mutated transactions passing | `torture/results_vast/n4/n4_anvil.result.json` |
| "Test results so far", N1 row | reused leaves at FULL and at NORMAL, power cuts | `torture/results_vast/n1_powercut/n1_powercut.result.json` |
| "Test results so far", N2 row | reused leaves with the TPM inside and outside the snapshot | `torture/results_vast/n2_vtpm/n2_vtpm.result.json` |
| "Test results so far", N3 LMS row; "Published timings" closing sentence | reuse, burned leaves, sign and verify latency | `torture/results_vast/n3_lms/n3_lms.result.json` |
| "Test results so far", N3 SLH-DSA row; "Published timings" closing sentence | cross-verification counts, hybrid, latency | `torture/results_vast/n3_slhdsa/n3_slhdsa.result.json` |

## Not changed

- `fig_enforcement_tiers` was not regenerated: no tier cell changed after v0.2, and its crosscheck file matches
  section (a) cell for cell. Its caption still reads "Verification cost is not estimated" and "Nothing in this
  wallet is built"; both now lag the matrix's status line and should be reworded by the figure's author when the
  pending cells are filled.
- `ARCHITECTURE.md`, `UX_SPEC.md` and `index.html` were not edited. `index.html` still says the cost of checking a
  hash-based signature in a contract is not estimated.
