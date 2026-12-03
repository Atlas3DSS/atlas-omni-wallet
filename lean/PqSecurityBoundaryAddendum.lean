/-
  Atlas Omni Wallet — Post-Quantum Security Boundary Addendum (ePrint 2026/2665)
  Standalone Lean 4 file (no external dependencies, no Mathlib).

  Companion addendum to `OmniWalletFormal_v2.lean` and `ConcurrentCounterAddendum.lean`.
  `OmniWalletFormal_v2.lean` is frozen in `BUNDLE.sha256`; this file sits alongside
  `ConcurrentCounterAddendum.lean` outside that manifest so frozen hashes remain unchanged.

  Scope: every theorem in this file is a statement about the formal cryptographic-assumption
  and authorization-boundary model defined below, not a proof about concrete SHA-256,
  Keccak-256, Solidity bytecode, or physical quantum hardware.

  Resource thresholds are anchored to Pappalardo et al. (Alice & Bob et al.),
  "Shor's algorithm compiled on cat qubits: 22 593 qubits for RSA-2048 in 3.14 days",
  IACR ePrint 2026/2665 (19 Nov 2026), Tables 1, 2, 7, and 32:
    - FFDLP-512:  5,251 cat qubits (58.5 min, space-efficient) / 6,656 (21.2 min, balanced)
    - RSA-2048:  21,188 cat qubits (8.08 days, space-efficient) / 22,593 (3.14 days, balanced)
    - ECDLP-256 (secp256k1): 28,183 cat qubits (146 min, space-efficient) /
                             29,588 (61.8 min, balanced; generic 254-bit prime curve BN254
                             sits in the same ~30k cat-qubit / ~1-2 hr regime via Table 7)
    - RSA-2048 with distance-3 Elevator outer code (1.3 hr bit-flip time, Table 32):
                             44,850 cat qubits (~45,000; >= 3.14 days)

  Design note:
    - Positive theorems establish that pure hash primitives (SHA-256 LMS/HSS, SHA-256 SLH-DSA,
      SHA-256 Verified Ledger receipt chains, Keccak-256 deterministic raw-byte binding, and
      target pure-hash FRI-STARK bridges) carry no Abelian Hidden Subgroup Problem (HSP)
      assumption and remain invariant under any Shor adversary budget, leaving the 2^128
      Grover preimage floor on 256-bit hashes.
    - Negative theorems establish that any OR-bypass path in an account policy (legacy
      secp256k1 EOA envelope, Tier 3 off-chain co-signing over an EOA, EIP-7702 delegation,
      or ECDSA upgrade/fallback key) or any Abelian-HSP bridge soundness dependency
      (BN254 Groth16 or ICAO RSA-2048 passport root) breaks security at the ePrint 2026/2665
      thresholds even when LMS/HSS, SLH-DSA, and the Verified Ledger remain unbroken.
-/

namespace OmniWalletPqBoundary

/-! ### Part 1: Hardness Assumptions and Abelian HSP Classification -/

inductive HardnessAssumption where
  | sha256Hash    -- Unstructured 256-bit SHA-256 preimage/collision (no Abelian HSP)
  | keccak256Hash -- Unstructured 256-bit Keccak-256 EIP-712 / raw-byte digest (no Abelian HSP)
  | ffdlp512      -- 512-bit finite-field discrete logarithm (Abelian HSP)
  | rsa2048       -- 2048-bit RSA integer factorization (Abelian HSP)
  | ecdlp256      -- 254..256-bit prime-curve ECDLP: secp256k1 and BN254 (Abelian HSP)
  | lweLattice    -- Module-LWE / ternary-error LWE (non-Abelian; outside Shor's algorithm)
  deriving DecidableEq, Repr

/-- Whether an assumption reduces to the Abelian Hidden Subgroup Problem (Shor target). -/
def isAbelianHSP : HardnessAssumption → Bool
  | .sha256Hash    => false
  | .keccak256Hash => false
  | .ffdlp512      => true
  | .rsa2048       => true
  | .ecdlp256      => true
  | .lweLattice    => false

/-- Generic unstructured quantum search (Grover) preimage exponent for an `n`-bit hash. -/
def groverPreimageBits (digestBits : Nat) : Nat :=
  digestBits / 2

theorem hash_primitives_not_abelian_hsp :
    isAbelianHSP .sha256Hash = false ∧ isAbelianHSP .keccak256Hash = false :=
  ⟨rfl, rfl⟩

theorem hash256_grover_preimage_floor :
    groverPreimageBits 256 = 128 := rfl

/-! ### Part 2: ePrint 2026/2665 LDPC-Cat Resource Thresholds -/

/-- Space-efficient LDPC-cat threshold for FFDLP-512 (58.5 min; ePrint 2026/2665 Table 2). -/
def qFfdlp512Space : Nat := 5251

/-- Balanced LDPC-cat threshold for FFDLP-512 (21.2 min; ePrint 2026/2665 Table 1). -/
def qFfdlp512Balanced : Nat := 6656

/-- Space-efficient LDPC-cat threshold for RSA-2048 (8.08 days; ePrint 2026/2665 Table 2). -/
def qRsa2048Space : Nat := 21188

/-- Balanced LDPC-cat threshold for RSA-2048 (3.14 days; ePrint 2026/2665 Table 1). -/
def qRsa2048Balanced : Nat := 22593

/-- Space-efficient LDPC-cat threshold for secp256k1 ECDLP-256 (146 min; ePrint 2026/2665 Table 2). -/
def qEcdlp256Space : Nat := 28183

/-- Balanced LDPC-cat threshold for secp256k1 ECDLP-256 (61.8 min; ePrint 2026/2665 Table 1).
    Generic 254..256-bit prime curves (including BN254) fall in the same ~30k cat-qubit regime. -/
def qEcdlp256Balanced : Nat := 29588

/-- LDPC-cat + distance-3 Elevator outer code threshold for RSA-2048 at 1.3 hr bit-flip time
    (ePrint 2026/2665 Section C.9.4, Table 32: 44,850 ~ 45,000 cat qubits). -/
def qRsa2048Elevator1hr : Nat := 44850

/-- Minimum LDPC-cat qubit threshold per assumption from ePrint 2026/2665 Table 2
    (`none` when Shor's algorithm does not apply). -/
def shorQubitThreshold : HardnessAssumption → Option Nat
  | .sha256Hash    => none
  | .keccak256Hash => none
  | .ffdlp512      => some qFfdlp512Space
  | .rsa2048       => some qRsa2048Space
  | .ecdlp256      => some qEcdlp256Space
  | .lweLattice    => none

/-- True iff a fault-tolerant cat-qubit Shor adversary with `qubits` physical cat qubits
    meets or exceeds the ePrint 2026/2665 minimum LDPC-cat threshold for assumption `a`. -/
def brokenByShor (qubits : Nat) (a : HardnessAssumption) : Bool :=
  match shorQubitThreshold a with
  | none   => false
  | some t => decide (t ≤ qubits)

theorem eprint_2026_2665_collapse_order :
    qFfdlp512Space < qFfdlp512Balanced ∧
    qFfdlp512Balanced < qRsa2048Space ∧
    qRsa2048Space < qRsa2048Balanced ∧
    qRsa2048Balanced < qEcdlp256Space ∧
    qEcdlp256Space < qEcdlp256Balanced ∧
    qEcdlp256Balanced < qRsa2048Elevator1hr := by
  decide

theorem shor_breaks_only_abelian_hsp (q : Nat) (a : HardnessAssumption) :
    brokenByShor q a = true → isAbelianHSP a = true := by
  cases a <;> simp [brokenByShor, shorQubitThreshold, isAbelianHSP]

theorem hash256_shor_immune_all_budgets (q : Nat) :
    brokenByShor q .sha256Hash = false ∧ brokenByShor q .keccak256Hash = false :=
  ⟨rfl, rfl⟩

theorem shor_monotone_in_qubits (q1 q2 : Nat) (a : HardnessAssumption)
    (hle : q1 ≤ q2) (hb : brokenByShor q1 a = true) :
    brokenByShor q2 a = true := by
  cases a <;> simp [brokenByShor, shorQubitThreshold] at hb ⊢
  · exact Nat.le_trans hb hle
  · exact Nat.le_trans hb hle
  · exact Nat.le_trans hb hle

theorem eprint_2026_2665_breaks_ffdlp512 :
    brokenByShor qFfdlp512Space .ffdlp512 = true ∧
    brokenByShor qFfdlp512Balanced .ffdlp512 = true := by
  decide

theorem eprint_2026_2665_breaks_rsa2048 :
    brokenByShor qRsa2048Space .rsa2048 = true ∧
    brokenByShor qRsa2048Balanced .rsa2048 = true ∧
    brokenByShor qRsa2048Elevator1hr .rsa2048 = true := by
  decide

theorem eprint_2026_2665_breaks_ecdlp256 :
    brokenByShor qEcdlp256Space .ecdlp256 = true ∧
    brokenByShor qEcdlp256Balanced .ecdlp256 = true := by
  decide

/-! ### Part 3: Repository Components and Explicit Assumption Boundary -/

inductive WalletComponent where
  | lmsHssSha256              -- cisco/hash-sigs LMS/HSS (RFC 8554 / NIST SP 800-208, SHA-256)
  | slhDsaSha2                -- FIPS 205 SLH-DSA-SHA2-128s/128f stateless hash signatures
  | sha256ReceiptChain        -- Verified Ledger SQLite CAS + SHA-256 hash-chained receipts
  | rawByteAuthGate           -- safe_tx_gate.py deterministic raw-byte decoder & Keccak-256 binding
                              -- (excludes ecrecover_address, which sits in secp256k1EoaEnvelope)
  | friStarkSha256Bridge      -- Target pure-hash FRI-STARK proof bridge (not yet implemented)
  | secp256k1EoaEnvelope      -- Legacy Ethereum secp256k1 EOA / ECDSA owner / EIP-7702 key
  | ecdsaUpgradeOrFallbackKey -- Native-scheme ECDSA admin, upgrade, or fallback bypass key
  | bn254Groth16Bridge        -- External classical BN254 Groth16 bridge (not implemented here)
  | icaoRsa2048PassportBridge -- External classical ICAO RSA-2048 passport root (not implemented)
  deriving DecidableEq, Repr

/-- Cryptographic hardness assumptions relied on by each component. -/
def componentAssumptions : WalletComponent → List HardnessAssumption
  | .lmsHssSha256              => [.sha256Hash]
  | .slhDsaSha2                => [.sha256Hash]
  | .sha256ReceiptChain        => [.sha256Hash]
  | .rawByteAuthGate           => [.keccak256Hash]
  | .friStarkSha256Bridge      => [.sha256Hash]
  | .secp256k1EoaEnvelope      => [.ecdlp256]
  | .ecdsaUpgradeOrFallbackKey => [.ecdlp256]
  | .bn254Groth16Bridge        => [.ecdlp256]
  | .icaoRsa2048PassportBridge => [.rsa2048]

/-- A component is broken by a Shor adversary of `q` cat qubits iff any of its
    hardness assumptions is broken by Shor at budget `q`. -/
def componentBroken (q : Nat) (c : WalletComponent) : Bool :=
  (componentAssumptions c).any (brokenByShor q)

/-- True iff every cryptographic assumption of `c` is outside the Abelian HSP class. -/
def isNonAbelianComponent (c : WalletComponent) : Bool :=
  (componentAssumptions c).all (fun a => !isAbelianHSP a)

theorem non_abelian_component_shor_immune (q : Nat) (c : WalletComponent)
    (h : isNonAbelianComponent c = true) :
    componentBroken q c = false := by
  cases c <;> simp [isNonAbelianComponent, componentAssumptions, isAbelianHSP,
    componentBroken, brokenByShor, shorQubitThreshold] at h ⊢

theorem shipped_hash_core_shor_immune (q : Nat) :
    componentBroken q .lmsHssSha256 = false ∧
    componentBroken q .slhDsaSha2 = false ∧
    componentBroken q .sha256ReceiptChain = false ∧
    componentBroken q .rawByteAuthGate = false :=
  ⟨rfl, rfl, rfl, rfl⟩

theorem fri_stark_bridge_shor_immune (q : Nat) :
    componentBroken q .friStarkSha256Bridge = false := rfl

theorem secp256k1_eoa_broken_at_29588 :
    componentBroken qEcdlp256Balanced .secp256k1EoaEnvelope = true := by
  decide

theorem ecdsa_upgrade_key_broken_at_29588 :
    componentBroken qEcdlp256Balanced .ecdsaUpgradeOrFallbackKey = true := by
  decide

theorem bn254_groth16_broken_at_29588 :
    componentBroken qEcdlp256Balanced .bn254Groth16Bridge = true := by
  decide

theorem icao_rsa2048_broken_at_22593 :
    componentBroken qRsa2048Balanced .icaoRsa2048PassportBridge = true := by
  decide

/-! ### Part 4: On-Chain Authorization Routes (AND within route, OR across routes) -/

/-- A single on-chain spend authorization route. Execution along this route succeeds only if
    every check in `enforcedChecks` passes on-chain (AND composition). -/
structure SpendRoute where
  enforcedChecks : List WalletComponent
  deriving Repr

/-- An account's complete on-chain authorization surface: any route in `routes` suffices
    to move funds or take control of the account (OR composition). -/
structure AccountPolicy where
  routes : List SpendRoute
  deriving Repr

/-- A route is Shor-forgeable at budget `q` iff it is non-empty and every on-chain check
    enforced along that route is broken by Shor at budget `q`. -/
def routeForgeable (q : Nat) (r : SpendRoute) : Bool :=
  !r.enforcedChecks.isEmpty && r.enforcedChecks.all (componentBroken q)

/-- An account is Shor-forgeable at budget `q` iff at least one valid on-chain route
    is Shor-forgeable (an attacker takes the weakest OR-bypass path). -/
def accountForgeable (q : Nat) (p : AccountPolicy) : Bool :=
  p.routes.any (routeForgeable q)

/-- Positive boundary theorem (general): if every valid on-chain authorization route
    enforces at least one non-Abelian (hash-only) verifier, then no Shor adversary of any
    cat-qubit budget can forge authorization for the account. -/
theorem contract_enforced_hash_account_shor_immune (p : AccountPolicy)
    (hRoutes : ∀ r ∈ p.routes, ∃ c ∈ r.enforcedChecks, isNonAbelianComponent c = true) :
    ∀ q : Nat, accountForgeable q p = false := by
  intro q
  unfold accountForgeable
  have allFalseOfMem : ∀ {α : Type} {f : α → Bool} {xs : List α} {x : α},
      x ∈ xs → f x = false → xs.all f = false := by
    intro α f xs x hmem hf
    induction xs with
    | nil => cases hmem
    | cons y ys ih =>
      simp only [List.all_cons]
      cases hmem with
      | head => simp [hf]
      | tail _ htail =>
        have hys := ih htail
        simp [hys]
  have anyFalseOfAll : ∀ {α : Type} {f : α → Bool} {xs : List α},
      (∀ x ∈ xs, f x = false) → xs.any f = false := by
    intro α f xs hall
    induction xs with
    | nil => rfl
    | cons y ys ih =>
      simp only [List.any_cons]
      have hy : f y = false := hall y (List.Mem.head ys)
      have hys : ys.any f = false := ih (fun x hx => hall x (List.Mem.tail y hx))
      simp [hy, hys]
  apply anyFalseOfAll
  intro r hr
  rcases hRoutes r hr with ⟨c, hcMem, hcNonAb⟩
  have hBrokenFalse : componentBroken q c = false :=
    non_abelian_component_shor_immune q c hcNonAb
  have hAllFalse : r.enforcedChecks.all (componentBroken q) = false :=
    allFalseOfMem hcMem hBrokenFalse
  simp [routeForgeable, hAllFalse]

/-- Negative boundary theorem (general): if an account policy exposes a route guarded solely
    by a legacy secp256k1 EOA key, then any Shor adversary meeting the ePrint 2026/2665
    ECDLP-256 threshold (28,183 space-efficient / 29,588 balanced cat qubits) can forge
    authorization regardless of any unbroken LMS/HSS routes present alongside it. -/
theorem legacy_eoa_bypass_breaks_shor_immunity (p : AccountPolicy)
    (hBypass : SpendRoute.mk [.secp256k1EoaEnvelope] ∈ p.routes) :
    ∀ q : Nat, qEcdlp256Space ≤ q → accountForgeable q p = true := by
  intro q hq
  unfold accountForgeable
  have anyTrueOfMem : ∀ {α : Type} {f : α → Bool} {xs : List α} {x : α},
      x ∈ xs → f x = true → xs.any f = true := by
    intro α f xs x hmem ht
    induction xs with
    | nil => cases hmem
    | cons y ys ih =>
      simp only [List.any_cons]
      cases hmem with
      | head => simp [ht]
      | tail _ htail =>
        have hys := ih htail
        simp [hys]
  apply anyTrueOfMem hBypass
  have hEc : brokenByShor q .ecdlp256 = true :=
    shor_monotone_in_qubits qEcdlp256Space q .ecdlp256 hq eprint_2026_2665_breaks_ecdlp256.1
  simp [routeForgeable, componentBroken, componentAssumptions, hEc]

/-- Negative boundary theorem (general): an ECDSA admin, fallback, or upgrade bypass route
    breaks Shor-immunity at the ePrint 2026/2665 ECDLP-256 threshold even when the primary
    route enforces LMS/HSS. -/
theorem ecdsa_upgrade_bypass_breaks_shor_immunity (p : AccountPolicy)
    (hBypass : SpendRoute.mk [.ecdsaUpgradeOrFallbackKey] ∈ p.routes) :
    ∀ q : Nat, qEcdlp256Space ≤ q → accountForgeable q p = true := by
  intro q hq
  unfold accountForgeable
  have anyTrueOfMem : ∀ {α : Type} {f : α → Bool} {xs : List α} {x : α},
      x ∈ xs → f x = true → xs.any f = true := by
    intro α f xs x hmem ht
    induction xs with
    | nil => cases hmem
    | cons y ys ih =>
      simp only [List.any_cons]
      cases hmem with
      | head => simp [ht]
      | tail _ htail =>
        have hys := ih htail
        simp [hys]
  apply anyTrueOfMem hBypass
  have hEc : brokenByShor q .ecdlp256 = true :=
    shor_monotone_in_qubits qEcdlp256Space q .ecdlp256 hq eprint_2026_2665_breaks_ecdlp256.1
  simp [routeForgeable, componentBroken, componentAssumptions, hEc]

/-! ### Part 5: Concrete Account Architectures (Tier 3 EOA vs Tier 2 Smart Account) -/

/-- Tier 3 off-chain LMS/HSS + raw-byte gate in front of a legacy Ethereum secp256k1 EOA:
    on-chain consensus enforces only the EOA secp256k1 signature. -/
def tier3LmsOverEoa : AccountPolicy :=
  { routes := [⟨[.secp256k1EoaEnvelope]⟩] }

/-- Tier 2 smart account verifying LMS/HSS on its main route, but retaining an ECDSA
    owner, EIP-7702 delegation, or ECDSA contract-upgrade key as an alternate route. -/
def tier2AaWithEcdsaBypass : AccountPolicy :=
  { routes := [⟨[.lmsHssSha256]⟩, ⟨[.ecdsaUpgradeOrFallbackKey]⟩] }

/-- Tier 2 smart account enforcing LMS/HSS directly on-chain with zero ECDSA fallback. -/
def tier2ContractOnlyLms : AccountPolicy :=
  { routes := [⟨[.lmsHssSha256]⟩] }

/-- Tier 2 smart account enforcing SLH-DSA directly on-chain with zero ECDSA fallback. -/
def tier2ContractOnlySlhDsa : AccountPolicy :=
  { routes := [⟨[.slhDsaSha2]⟩] }

/-- Tier 2 smart account enforcing a hybrid AND check (secp256k1 ECDSA AND LMS/HSS) on its
    only route, with zero ECDSA-only bypass route. -/
def tier2HybridAndNoBypass : AccountPolicy :=
  { routes := [⟨[.secp256k1EoaEnvelope, .lmsHssSha256]⟩] }

theorem tier3_lms_over_eoa_forgeable_at_29588 :
    accountForgeable qEcdlp256Balanced tier3LmsOverEoa = true :=
  legacy_eoa_bypass_breaks_shor_immunity tier3LmsOverEoa (List.Mem.head _)
    qEcdlp256Balanced (by decide)

theorem tier2_aa_with_ecdsa_bypass_forgeable_at_29588 :
    accountForgeable qEcdlp256Balanced tier2AaWithEcdsaBypass = true :=
  ecdsa_upgrade_bypass_breaks_shor_immunity tier2AaWithEcdsaBypass
    (List.Mem.tail _ (List.Mem.head _)) qEcdlp256Balanced (by decide)

theorem tier2_contract_only_lms_shor_immune (q : Nat) :
    accountForgeable q tier2ContractOnlyLms = false := by
  apply contract_enforced_hash_account_shor_immune
  intro r hr
  cases hr with
  | head => exact ⟨.lmsHssSha256, List.Mem.head _, rfl⟩
  | tail _ hnil => cases hnil

theorem tier2_contract_only_slhdsa_shor_immune (q : Nat) :
    accountForgeable q tier2ContractOnlySlhDsa = false := by
  apply contract_enforced_hash_account_shor_immune
  intro r hr
  cases hr with
  | head => exact ⟨.slhDsaSha2, List.Mem.head _, rfl⟩
  | tail _ hnil => cases hnil

theorem tier2_hybrid_and_no_bypass_shor_immune (q : Nat) :
    accountForgeable q tier2HybridAndNoBypass = false := by
  apply contract_enforced_hash_account_shor_immune
  intro r hr
  cases hr with
  | head => exact ⟨.lmsHssSha256, List.Mem.tail _ (List.Mem.head _), rfl⟩
  | tail _ hnil => cases hnil

/-! ### Part 6: External Bridge Soundness Boundary (BN254 Groth16 / ICAO RSA-2048 vs FRI-STARK) -/

/-- A custody or identity-recovery pipeline whose end-to-end soundness requires every listed
    component to resist forgery (soundness fails if any dependency is broken by Shor). -/
structure CustodyPipeline where
  soundnessDeps : List WalletComponent
  deriving Repr

def pipelineSoundnessBroken (q : Nat) (p : CustodyPipeline) : Bool :=
  p.soundnessDeps.any (componentBroken q)

/-- Positive bridge theorem (general): a pipeline whose soundness depends exclusively on
    non-Abelian (hash-only) components has zero Shor soundness breaks at any budget. -/
theorem hash_only_pipeline_sound_all_budgets (p : CustodyPipeline)
    (hAll : ∀ c ∈ p.soundnessDeps, isNonAbelianComponent c = true) :
    ∀ q : Nat, pipelineSoundnessBroken q p = false := by
  intro q
  unfold pipelineSoundnessBroken
  have anyFalseOfAll : ∀ {α : Type} {f : α → Bool} {xs : List α},
      (∀ x ∈ xs, f x = false) → xs.any f = false := by
    intro α f xs hall
    induction xs with
    | nil => rfl
    | cons y ys ih =>
      simp only [List.any_cons]
      have hy : f y = false := hall y (List.Mem.head ys)
      have hys : ys.any f = false := ih (fun x hx => hall x (List.Mem.tail y hx))
      simp [hy, hys]
  apply anyFalseOfAll
  intro c hc
  exact non_abelian_component_shor_immune q c (hAll c hc)

/-- Shipped hash-only custody core plus a classical BN254 Groth16 external bridge. -/
def pipelineWithBn254Bridge : CustodyPipeline :=
  { soundnessDeps := [.lmsHssSha256, .sha256ReceiptChain, .rawByteAuthGate, .bn254Groth16Bridge] }

/-- Shipped hash-only custody core plus a classical ICAO RSA-2048 passport identity bridge. -/
def pipelineWithIcaoRsa2048Bridge : CustodyPipeline :=
  { soundnessDeps := [.lmsHssSha256, .sha256ReceiptChain, .rawByteAuthGate, .icaoRsa2048PassportBridge] }

/-- Target pure-hash pipeline replacing classical bridges with a SHA-256 FRI-STARK bridge. -/
def pipelineWithFriStarkBridge : CustodyPipeline :=
  { soundnessDeps := [.lmsHssSha256, .slhDsaSha2, .sha256ReceiptChain, .rawByteAuthGate, .friStarkSha256Bridge] }

theorem bn254_groth16_bridge_breaks_pipeline_at_29588 :
    pipelineSoundnessBroken qEcdlp256Balanced pipelineWithBn254Bridge = true := by
  decide

theorem icao_rsa2048_bridge_breaks_pipeline_at_22593 :
    pipelineSoundnessBroken qRsa2048Balanced pipelineWithIcaoRsa2048Bridge = true := by
  decide

theorem fri_stark_upgrade_restores_shor_soundness (q : Nat) :
    pipelineSoundnessBroken q pipelineWithFriStarkBridge = false ∧
    groverPreimageBits 256 = 128 := by
  constructor
  · apply hash_only_pipeline_sound_all_budgets
    intro c hc
    cases hc with
    | head => rfl
    | tail _ hc =>
      cases hc with
      | head => rfl
      | tail _ hc =>
        cases hc with
        | head => rfl
        | tail _ hc =>
          cases hc with
          | head => rfl
          | tail _ hc =>
            cases hc with
            | head => rfl
            | tail _ hnil => cases hnil
  · exact hash256_grover_preimage_floor

/-! ### Axiom Audit (1-to-1 with every theorem in this file; target: propext / none only) -/

#print axioms hash_primitives_not_abelian_hsp
#print axioms hash256_grover_preimage_floor
#print axioms eprint_2026_2665_collapse_order
#print axioms shor_breaks_only_abelian_hsp
#print axioms hash256_shor_immune_all_budgets
#print axioms shor_monotone_in_qubits
#print axioms eprint_2026_2665_breaks_ffdlp512
#print axioms eprint_2026_2665_breaks_rsa2048
#print axioms eprint_2026_2665_breaks_ecdlp256
#print axioms non_abelian_component_shor_immune
#print axioms shipped_hash_core_shor_immune
#print axioms fri_stark_bridge_shor_immune
#print axioms secp256k1_eoa_broken_at_29588
#print axioms ecdsa_upgrade_key_broken_at_29588
#print axioms bn254_groth16_broken_at_29588
#print axioms icao_rsa2048_broken_at_22593
#print axioms contract_enforced_hash_account_shor_immune
#print axioms legacy_eoa_bypass_breaks_shor_immunity
#print axioms ecdsa_upgrade_bypass_breaks_shor_immunity
#print axioms tier3_lms_over_eoa_forgeable_at_29588
#print axioms tier2_aa_with_ecdsa_bypass_forgeable_at_29588
#print axioms tier2_contract_only_lms_shor_immune
#print axioms tier2_contract_only_slhdsa_shor_immune
#print axioms tier2_hybrid_and_no_bypass_shor_immune
#print axioms hash_only_pipeline_sound_all_budgets
#print axioms bn254_groth16_bridge_breaks_pipeline_at_29588
#print axioms icao_rsa2048_bridge_breaks_pipeline_at_22593
#print axioms fri_stark_upgrade_restores_shor_soundness

end OmniWalletPqBoundary
