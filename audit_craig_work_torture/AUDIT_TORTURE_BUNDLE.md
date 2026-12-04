# Independent audit of the N1–N4 bundle (2026-11-29 PST)

Scope: `torture/`, `lean/`, `BUNDLE.sha256` as hashed (sha256 `7c60ef06…`), `ux/CAPABILITY_MATRIX.md`
results table, and `PAPER_DRAFT.md` as it stood at 19:00 PST (to be re-read once its revised hash is sent).
Nothing in the bundle was edited or re-run. No test program, QEMU, Anvil, Lean or network was used.

## Verdict

The numbers in `torture/RESULTS.md` match the result files, and both hash lists check clean
(`BUNDLE.sha256` 1,004 of 1,004; `results_vast/result.sha256` 648 of 648). I found no number that is wrong
in a way that changes a conclusion. The bundle supports what `RESULTS.md` says once the corrections in
sections 1 and 2 are made. It does not support "iron-clad" or "6/6 passed" as a statement of safety:
three of the headline results rest on summary fields only, two programs were edited on the machine between
a failed and a passing attempt, and the tests leave the gaps in section 3.

## 1. Evidence chain

1. **Exit code 0 carries no information for six of the eight programs.** `n1_powercut.py`, `n2_vtpm.py`,
   `n3_lms.py`, `n3_slhdsa.py`, `n4_mainnet.py` and `n4_anvil.py` compute `pass`, print and end; none exits
   non-zero on a false pass. `n3_lms_attempt1/n3_lms.result.json` has `pass: false`. "6/6 exit 0" should be
   replaced by the `pass` field of each final result file, and the programs should exit on it.
2. **N2 and N3 passed on a second attempt with a program edited on the machine.** `n2_vtpm.py` was modified
   at 01:55:29Z, after the attempt-1 log (01:54:12Z); `n3_lms.py` at 02:17:14Z, after the attempt-1 result
   (02:13:55Z). The attempt-1 versions of both programs are not in the bundle, the relaunch commands and
   the re-hash at 02:41:01Z are not logged, and `result.sha256` covers outputs, not programs. `RESULTS.md`
   discloses both second attempts. For N3 the pass criterion changed after a failing run; the attempt-1
   file shows 0 reused leaves in all five kill arms, so the change did not turn a reuse into a pass.
3. **Recomputed from per-row records, and equal:** N1 (streams, cuts, released, reused, chain on all 232
   disks), the N2 leaf logs, N4 ordinary transactions (2,000 hashes and SafeTx hashes), the 27 attacks,
   the 15 earlier mutants, the mainnet corpus (1,199 of 1,199 SafeTx hashes, policy counts 223 / 517 / 294),
   the Bybit bytes (Keccak equals the transaction hash; SafeTx hash equals the receipt log), on-chain gas,
   and the Lean counts.
4. **Summary fields only; no per-item record in the bundle:** all of N3 LMS (0 reuse in 159,718 signatures,
   361 kills, burns, verification counts, clone and rollback arms), N3 SLH-DSA, the N4 fuzz (0 of 5,999;
   604), and in N2 the refusal counts, the 151 to 101 counter values and the TPM-kill arm. These cannot be
   recomputed. The next run should keep the released-signature log (leaf index, message hash) and the
   mutant rows.
5. **Unexplained records.**
   - `results_vast/n3_lms.stdout.log` of the passing run starts with `update failed: BUDGET_CAP_EXCEEDED`
     (written at `n3_lms.py:199`). `RESULTS.md` does not mention it.
   - H10/H10 arm: 150 kills, 91 process starts, 90 crashes that burned leaves.
   - Burn per crash leaves out each arm's last crash. The H10 row prints burn 0 while
     `leaves_reserved_never_released` is 804.
6. **Integrity anchor.** `BUNDLE.sha256` is unsigned, in the same writable folder, and git-ignored. `ux/`
   is outside it, and `CAPABILITY_MATRIX.md` was modified after it. 38 files under the hashed folders are
   not listed (10 `.pyc`, 28 under `vendor/hash-sigs/.git/`). The matrix cites the earlier local-run files
   for three rows; the values equal the Vast files. The mainnet bytecode was fetched at tag `latest` with
   no block number, and the Anvil binary is not in the bundle.

## 2. Text corrections

| Where | Says | Files show |
|---|---|---|
| `RESULTS.md:141`, paper N4 | each attack "validly signed by three owners" | 24 of 27; `only_two_owner_signatures`, `three_signatures_from_non_owners` and `stale_safe_nonce_replay` are not, by design |
| `RESULTS.md:184`, matrix `:239` | 46 axiom reports; `batch_init_safe` has no line | 47 reports; `batch_init_safe` "does not depend on any axioms" (the paper has this right) |
| `RESULTS.md:156` | 1,200 consecutive calls, blocks 26,521,858 to 26,524,097 | 1,200 selected; 88 logs skipped; the blocks are scan bounds |
| `RESULTS.md:171-177` | gas ranges | 32-byte-message cases only; valid ACVP 128f cases reach 2,233,470 verifier gas and 2,668,296 per transaction |
| `RESULTS.md:167` | 24 valid accepted | 21 signatures and 3 no-signature calldata cases |
| N1 table | 978 of 1,392 cuts rolled back a leaf | 978 of the first 1,276; the 12th cut per stream is not counted (1,070 of 1,392 from the verify boot) |
| N1 | released and reused counts | the analyzer drops an unterminated last line: +3 released at FULL, +13 released and +11 reused at NORMAL; conclusions unchanged |

## 3. What the tests do not show

1. **N1 does not test that a flush reaches stable storage.** QEMU runs a raw disk with `cache=writeback`
   and only the emulator is killed, so the host keeps every write the guest issued, flushed or not. What is
   lost is the guest's page cache. "0 reused at FULL" shows the ledger writes before it releases a leaf. A
   missing barrier, or a drive that drops unflushed writes, would pass this test. The stated limit covers
   only drives that acknowledge a flush and lose it. A block layer that discards unflushed writes at the
   cut (dm-log-writes replay, for example) would close this.
2. **The N4 gate's own state has none of the protection N1–N3 test for the signer.**
   `safe_tx_gate.py:474` keeps the spending window in a Python list and `:573` the Safe nonce in the policy
   object; a restart gives a fresh 24-hour cap. `now` is an argument (`:501`): a clock moved forward clears
   the cap and the recipient time-lock. No test restarts the gate or moves the clock against it.
3. **The gate's default is not fail-closed.** `Policy.safe_nonce` defaults to `None`, and then neither the
   SafeTx hash nor the owner signatures are checked (`:443`, `:559`). A PASS under that default says nothing
   about owner approval.
4. **N4 shows the decision, not prevention.** The gate reads the outer transaction, which exists only after
   the owners have signed, and anyone holding three signatures can broadcast it from another machine.
   `RESULTS.md` and the paper state the pre-signing limit; the consequence is that the same policy has to run
   on the `SafeTx` fields in each owner's signer, or on chain as a guard, before the Bybit result is a
   prevention claim.
5. **Reading the 574 lines of the gate I found no input that passes and should not**, within its stated
   policy. Cases traced: inner delegatecall through either MultiSend library, self-calls inside a batch,
   token calls other than `transfer`, native value on a token call, calls with data to an allowlisted
   recipient, non-canonical ABI offsets and padding, trailing bytes, legacy pre-EIP-155 and type 3 and 4
   envelopes, extra or non-canonical signature slots, stale nonce. This is a reading, not a test.
6. **The 2,000 ordinary transactions are built by the test to fit the policy.** On other people's traffic
   the gate passes 223 of 1,199 with every paid address allowlisted and no caps. Both facts belong together
   wherever "0 false blocks" is quoted.
7. **Live clones.** N2 and N3 show that a counter without compare-and-swap, or a batch larger than one,
   reuses leaves when a running signer is copied. The only arrangement with 0 reuse under a live fork is
   batch 1 with a compare-and-swap counter, and that counter is a file on the same host. No hardware
   counter was tested.

## 4. Paper draft (version of 19:00 PST)

Arithmetic checked against the files and consistent: gas ratios and block shares, the 5.5 and 5.4 ratios,
86 and 166 totals, the 44 / 2 / 1 axiom split, the median verifier gas figures, burned-leaf totals, 55
minutes. Wording to change:

- "Fails closed" in *Status and scope* needs the exceptions in 3.2 and 3.3, or the gate changed. "A refusal
  cannot be overridden from the signing screen" is design; no signing screen exists.
- Operating rule 1 cites N1 for `synchronous=FULL`; N1 supports ordering, not durability (3.1).
- Abstract: "one real counter" is a software TPM. "2,000 of 2,000 … no false block" should say
  test-generated and carry the 223 of 1,199 figure.
- "27 of 27 attack transactions": 24 carry three valid owner signatures (section 2).

## Not checked

Gate verdicts were not re-run. Fixture bytes were not compared with live mainnet. No signature was verified
by me. Lean was not recompiled; exit 0 is read from the transcript of 2026-11-29T23:13:46Z. The Solidity
verifiers were not reviewed.

## 5. Re-read of `PAPER_DRAFT.md` revision 2 (sha256 `fc39bd5c…180f`, 857 lines)

Read once in full. The audit findings and the five external-review items are folded in accurately. Figures
added in this revision that I checked against the files: 332 kills and 158,723 signatures at batch 1,024;
the batch-16 control (25 reused in 6 kills); ledger rollback with the counter (0 reused in 200); the three
fork arms (30 reused and 0 refused; 0 and 30; 0 and 29 with one same-message duplicate); the mainnet corpus
run with `safe_nonce=None` and `require_signatures=False` (`n4_mainnet.py:94-96`); 8.9% of the block.

Lean, recompiled locally on an x86_64 Linux workstation with Lean 4.18.0 from copies that carry the stated hashes:
`OmniWalletFormal_v2.lean` exit 0, 47 axiom reports (46 list axioms, 1 none), no `sorryAx`, no
`Classical.choice`; `ConcurrentCounterAddendum.lean` (sha256 `72080a53…`) exit 0, 4 reports. I read the
addendum: the two statements are what the paper's table says. 6a's result depends on the released leaf
being the counter value at the swap and on `pending` never being copied; both are stated. The addendum is
still outside `BUNDLE.sha256`.

Four wording corrections:

1. Abstract, first "what held" item: "a counter outside the machine image". In these arms the counter is a
   locked file on the same host and nothing separates it from the machine. Say "a separate counter file
   stepped by compare-and-swap".
2. Section 1: "The first N3 attempt exited 0 with `pass: false`." No exit record of that attempt was kept.
   The result file has `pass: false` and the program has no non-zero exit for it; say that.
3. Availability finding, "What happened": the log shows 53 `Esys_StartAuthSession` failures with the TPM
   error code cut off. That a killed signer leaves a session loaded and the slots ran out is the author's
   diagnosis, supported by the flush making the arm pass. Mark it as a diagnosis.
4. Section 4: "was not recompiled after the tests" can now cite the recompilation above.

Still open before publication, all already on the author's list: `torture/RESULTS.md` and the matrix's Lean
row keep the superseded lines (an errata file beside them would do, since they are hashed); the hot-wallet
contrast has no source; the Bybit interface statement rests on two rows not yet re-checked; the MultiSend
addresses in the test gate were written from memory; the figures were not re-read.

## 6. Delta check of the split (2026-11-29 PST)

`PAPER_MAIN.md` sha256 `e7ec2b60…cae3` (903 lines) and `COMPANION_DESIGN_AND_CTA.md` sha256 `137d9cd1…277f`
(320 lines). I extracted every line not carried verbatim from the cleared draft (`PAPER_DRAFT_v3.md`,
`960bec05…`) by script: 372 lines in the paper and 127 in the companion, and read those.

Checked and consistent:
- 51 theorems and the axiom split (47 on both axioms, 3 on `propext` alone, 1 on none) against my recompilation.
- The Bybit transaction hash equals the fixture. Six quotes from the CertiK, NCC Group and Sygnia pages were
  fetched again by me and are verbatim, with the stated dates; the JavaScript file name appears on the NCC
  page only inside a link, as the paper says.
- The three Safe library addresses equal the chain-1 canonical entries in the saved deployment records and
  the addresses in the test code.
- Figures 1 and 2, viewed: the 23 and 779 ratios, the 40-gas floor values, the caption medians, and every
  tier cell against Appendix B.
- The pass conditions quoted in section 4.2 for N1 and N2 against the program lines.

Five wording corrections for `PAPER_MAIN.md`:
1. Section 4.4 says the tool versions listed are in `ENV.json`. That file has QEMU, swtpm, OpenSSL, Anvil,
   gcc, Python and the pip list. The hash-sigs commit is in `vendor/hash-sigs.commit` and the N3 result,
   Solidity in `onchain_verify.json`, tpm2-tools in the N2 result.
2. Section 1.3 item 3, "specified outcomes fixed in its program": N3's burn criterion was changed after a
   first attempt. Say so there, with the pointer to section 4.5.
3. Abstract, "Four other arrangements reused keys": at least six did (also the ledger rolled back with no
   outside counter, and sequential clones each carrying a TPM copy). Say "arrangements that reused keys
   include".
4. Section 4.1, "Policy violation": the list reads as complete. The gate has further reason codes (wrong
   chain, outer target not the Safe, outer value, delegatecall with a value field, token call that is not a
   transfer, malformed transfer, no effect recognised). Say "include", or list them all.
5. Section 2.2, "Holds against R: yes" for tiers 1 and 2: true for the rules the chain or contract encodes.
   Say that.

One for the companion: section 2.3 says "a compare-and-swap counter outside the snapshot"; in the test it is
a file on the same host. Add that clause.

Not verified by me: the rows of Figure 1 for parameter sets that were not tested (sizes taken from the
standards and the draft); the chain-by-chain consequences in the companion, which rest on matrix source
rows of which twenty are still to be re-checked; the remaining pass conditions in section 4.2.
