/-
  Audit addendum to OmniWalletFormal.lean (sha256 4832458d...). Not standalone: it uses that file's definitions.
  Check with:  cat ../lean/OmniWalletFormal.lean AuditAddendum.lean > Combined.lean && lean Combined.lean
  Each theorem below states a limit of the model in the audited file.
-/

namespace OmniWalletFormal.Audit
open OmniWalletFormal

/-! ## A. Batch mode: a restored live lease reuses leaves

`BatchStep` has no step that restores an earlier `(activeEpoch, nextOffset)`. A VM snapshot that includes memory,
or a clone of a running signer, does exactly that, and the epoch guard `e + 1 = hwCounter` still passes because
the external counter has not moved. Adding that one step makes leaf reuse reachable. -/

inductive BatchStepLive (B : Nat) (hB : 0 < B) : BatchWorld B → BatchWorld B → Prop
  | base {w w' : BatchWorld B} : BatchStep B hB w w' → BatchStepLive B hB w w'
  | restoreLiveLease (w : BatchWorld B) (k : Nat) (hk : k ≤ w.nextOffset) :
      -- memory-inclusive rollback or live clone: same epoch, earlier offset, external counter untouched
      BatchStepLive B hB w { w with nextOffset := k }

inductive BatchReachableLive (B : Nat) (hB : 0 < B) : BatchWorld B → Prop
  | init : BatchReachableLive B hB {
      hwCounter := 0, activeEpoch := none, nextOffset := 0, released := [], lastCrashBurn := 0 }
  | step {w w' : BatchWorld B} :
      BatchReachableLive B hB w → BatchStepLive B hB w w' → BatchReachableLive B hB w'

/-- For every batch size, a state with a reused leaf is reachable once a live lease can be restored. -/
theorem batch_live_restore_reuses_leaf (B : Nat) (hB : 0 < B) :
    ∃ w : BatchWorld B, BatchReachableLive B hB w ∧ ¬ w.released.Nodup := by
  let w0 : BatchWorld B :=
    { hwCounter := 0, activeEpoch := none, nextOffset := 0, released := [], lastCrashBurn := 0 }
  let w1 : BatchWorld B :=
    { hwCounter := 1, activeEpoch := some 0, nextOffset := 0, released := [], lastCrashBurn := 0 }
  let w2 : BatchWorld B :=
    { hwCounter := 1, activeEpoch := some 0, nextOffset := 1, released := [0 * B + 0], lastCrashBurn := 0 }
  let w3 : BatchWorld B := { w2 with nextOffset := 0 }
  let w4 : BatchWorld B :=
    { hwCounter := 1, activeEpoch := some 0, nextOffset := 1, released := [0 * B + 0, 0 * B + 0],
      lastCrashBurn := 0 }
  have h0 : BatchReachableLive B hB w0 := BatchReachableLive.init
  have h1 : BatchReachableLive B hB w1 :=
    BatchReachableLive.step h0 (BatchStepLive.base (BatchStep.reserveBatch w0))
  have h2 : BatchReachableLive B hB w2 :=
    BatchReachableLive.step h1 (BatchStepLive.base (BatchStep.signInBatch w1 0 rfl rfl hB))
  have h3 : BatchReachableLive B hB w3 :=
    BatchReachableLive.step h2 (BatchStepLive.restoreLiveLease w2 0 (Nat.zero_le _))
  have h4 : BatchReachableLive B hB w4 :=
    BatchReachableLive.step h3 (BatchStepLive.base (BatchStep.signInBatch w3 0 rfl rfl hB))
  exact ⟨w4, h4, by simp [w4]⟩

/-! ## B. Part 3 as stated does not mention rollback

In `software_hash_chain_does_not_prevent_rollback_reuse` the list `combinedReleased` is not tied to the two
chains, so the statement holds with empty chains. A statement that says what the comment says follows it. -/

/-- The audited statement, satisfied by two empty chains: it carries no information about rollback. -/
theorem part3_statement_holds_for_empty_chains :
    ∃ (c1 c2 : List ChainEntry) (h1 h2 : Nat) (rel : List Nat),
      validChain c1 h1 = true ∧ validChain c2 h2 = true ∧ ¬ rel.Nodup :=
  ⟨[], [], 0, 0, [0, 0], rfl, rfl, by simp⟩

def headHash : List ChainEntry → Nat
  | [] => 0
  | e :: _ => e.entryHash

/-- A software-only signer: the next leaf is the length of the chain on disk. -/
structure SwWorld where
  disk      : List ChainEntry
  snapshots : List (List ChainEntry)
  released  : List Nat

def signEntry (disk : List ChainEntry) : ChainEntry :=
  { prevHash := headHash disk, leafIdx := disk.length, entryHash := chainHash (headHash disk) disk.length }

inductive SwStep : SwWorld → SwWorld → Prop
  | sign (w : SwWorld) :
      SwStep w { w with disk := signEntry w.disk :: w.disk, released := w.disk.length :: w.released }
  | snapshot (w : SwWorld) : SwStep w { w with snapshots := w.disk :: w.snapshots }
  | rollback (w : SwWorld) (s : List ChainEntry) (hs : s ∈ w.snapshots) : SwStep w { w with disk := s }

inductive SwReachable : SwWorld → Prop
  | init : SwReachable { disk := [], snapshots := [], released := [] }
  | step {w w' : SwWorld} : SwReachable w → SwStep w w' → SwReachable w'

theorem valid_after_sign (d : List ChainEntry) (h : validChain d (headHash d) = true) :
    validChain (signEntry d :: d) (headHash (signEntry d :: d)) = true := by
  show validChain (signEntry d :: d) (signEntry d).entryHash = true
  simp only [validChain, signEntry, beq_self_eq_true, Bool.true_and]
  exact h

/-- The chain check passes in every reachable state, on disk and in every snapshot: it never sees a rollback. -/
theorem sw_chain_always_verifies {w : SwWorld} (hR : SwReachable w) :
    validChain w.disk (headHash w.disk) = true ∧
    ∀ s ∈ w.snapshots, validChain s (headHash s) = true := by
  induction hR with
  | init => exact ⟨rfl, by intro s hs; cases hs⟩
  | step _ hStep ih =>
    cases hStep with
    | sign => exact ⟨valid_after_sign _ ih.1, ih.2⟩
    | snapshot =>
      refine ⟨ih.1, ?_⟩
      intro s hs
      simp only [List.mem_cons] at hs
      cases hs with
      | inl h => subst h; exact ih.1
      | inr h => exact ih.2 s h
    | rollback s hs => exact ⟨ih.2 s hs, ih.2⟩

/-- Snapshot, sign, roll back, sign: leaf 0 is released twice, and by the theorem above the chain verifies
    at every point. -/
theorem sw_rollback_reuses_leaf :
    ∃ w : SwWorld, SwReachable w ∧ validChain w.disk (headHash w.disk) = true ∧ ¬ w.released.Nodup := by
  let w0 : SwWorld := { disk := [], snapshots := [], released := [] }
  let w1 : SwWorld := { w0 with snapshots := w0.disk :: w0.snapshots }
  let w2 : SwWorld := { w1 with disk := signEntry w1.disk :: w1.disk, released := w1.disk.length :: w1.released }
  let w3 : SwWorld := { w2 with disk := [] }
  let w4 : SwWorld := { w3 with disk := signEntry w3.disk :: w3.disk, released := w3.disk.length :: w3.released }
  have h0 : SwReachable w0 := SwReachable.init
  have h1 : SwReachable w1 := SwReachable.step h0 (SwStep.snapshot w0)
  have h2 : SwReachable w2 := SwReachable.step h1 (SwStep.sign w1)
  have h3 : SwReachable w3 := SwReachable.step h2 (SwStep.rollback w2 [] (by simp [w2, w1, w0]))
  have h4 : SwReachable w4 := SwReachable.step h3 (SwStep.sign w3)
  exact ⟨w4, h4, (sw_chain_always_verifies h4).1, by simp [w4, w3, w2, w1, w0]⟩

/-! ## C. Custody gate: zero-native-value calls pass the cap and the time lock

`RawTx` has no field for a token amount or a token recipient. A token transfer is a call with `valueWei = 0`
to the token contract, so if that contract is on the allowlist the gate approves it whatever the calldata
moves, with the window cap already spent and the time lock not elapsed. -/

theorem gate_approves_any_zero_value_call_to_listed_contract
    (p : CustodyPolicy) (tx : RawTx) (c : UntrustedClaim)
    (hOk : tx.decodedOk = true) (hCall : tx.op = TxOp.call) (hNoImpl : tx.writesImplSlot = false)
    (hListed : tx.target ∈ p.allowlist) (hZero : tx.valueWei = 0)
    (hCap : p.spentInWindowWei ≤ p.windowCapWei) :
    evalCustodyGate p tx c = GateDecision.approve := by
  simp [evalCustodyGate, hOk, hCall, hNoImpl, hListed, hZero, hCap]

/-- Concrete case: cap fully spent, time lock one hour short, still approved. -/
theorem gate_approves_with_cap_spent_and_lock_unexpired :
    evalCustodyGate
      { allowlist := [7], windowCapWei := 100, spentInWindowWei := 100, timeLockMinSec := 86400,
        elapsedLockSec := 82800 }
      { decodedOk := true, op := TxOp.call, target := 7, valueWei := 0, writesImplSlot := false }
      { uiDisplayText := "", llmApproved := false, ownerOverride := false } = GateDecision.approve := by
  decide

#print axioms batch_live_restore_reuses_leaf
#print axioms part3_statement_holds_for_empty_chains
#print axioms sw_chain_always_verifies
#print axioms sw_rollback_reuses_leaf
#print axioms gate_approves_any_zero_value_call_to_listed_contract
#print axioms gate_approves_with_cap_spent_and_lock_unexpired

end OmniWalletFormal.Audit
