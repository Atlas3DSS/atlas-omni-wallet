#!/usr/bin/env python3
"""N4 offline: the gate's decoder against real mainnet Safe transactions (fixtures/mainnet_safe_txs.jsonl).

For each transaction, from the raw signed bytes only:
  1. strict decode (RLP, execTransaction ABI)
  2. recompute the EIP-712 SafeTx hash and compare with the hash the Safe contract emitted in ExecutionSuccess
     (the Safe nonce is not in calldata, so it is searched; a match is a 256-bit agreement with the chain)
  3. recover the owner signatures over that hash
  4. classify under the most permissive honest policy: every address the transaction pays is treated as an
     allowlisted recipient, every contract it calls `transfer` on as a listed token, no caps, no time lock.
     What is still blocked is blocked by structure alone.

Step 4 is a description of live traffic, not a false-block rate: there is no ground truth for which of these
transactions their owners intended.
"""
import json
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

from Crypto.Hash import keccak

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import safe_tx_gate as g  # noqa: E402

MAX_NONCE = 400000


def k(b):
    return keccak.new(digest_bits=256, data=b).digest()


def find_nonce(stx, safe, chain_id, want):
    u = lambda n: n.to_bytes(32, "big")
    a = lambda x: bytes(12) + x
    pre = (g.SAFE_TX_TYPEHASH + a(stx.to) + u(stx.value) + k(stx.data) + u(stx.operation) + u(stx.safe_tx_gas)
           + u(stx.base_gas) + u(stx.gas_price) + a(stx.gas_token) + a(stx.refund_receiver))
    d_new = b"\x19\x01" + k(g.DOMAIN_TYPEHASH_CHAIN + u(chain_id) + a(safe))
    d_old = b"\x19\x01" + k(g.DOMAIN_TYPEHASH_LEGACY + a(safe))
    for n in range(MAX_NONCE):
        s = k(pre + u(n))
        if k(d_new + s) == want:
            return n, False
        if k(d_old + s) == want:
            return n, True
    return None, None


def one(line):
    rec = json.loads(line)
    raw = bytes.fromhex(rec["raw"][2:])
    out = {"tx_hash": rec["tx_hash"], "block": rec["block"]}
    try:
        outer = g.decode_raw_tx(raw)
        out["outer_ok"] = True
        out["tx_hash_ok"] = "0x" + g.keccak256(raw).hex() == rec["tx_hash"]
        stx = g.decode_exec_transaction(outer.data)
    except g.DecodeError as e:
        out["strict_decode_error"] = str(e)
        return out
    want = bytes.fromhex(rec["event_safe_tx_hash"][2:])
    nonce, legacy = find_nonce(stx, outer.to, outer.chain_id or 1, want)
    out["hash_match"] = nonce is not None
    if nonce is not None:
        out["nonce"], out["legacy_domain"] = nonce, legacy
        out["gate_hash_ok"] = g.safe_tx_hash(stx, outer.to, None if legacy else outer.chain_id, nonce) == want
        sigs = g.recover_owner_signatures(stx.signatures, want, outer.sender)
        out["sig_kinds"] = [kind for kind, _s in sigs]
        out["sig_recovered"] = sum(s is not None for _k, s in sigs)
        out["sig_blob_exact_slots"] = len(stx.signatures) % 65 == 0
        ecdsa = [s for kind, s in sigs if kind in ("ecdsa", "eth_sign")]
        out["ecdsa_all_recovered_and_sorted"] = all(ecdsa) and ecdsa == sorted(ecdsa)
    # permissive policy built from the transaction itself
    msco = [bytes.fromhex(x) for x in ("40a2accbd92bca938b02010e17a5b8929b49130d", "9641d764fc13c8b624c04430c7356c1c7c8102e2")]
    calls = [(stx.to, stx.value, stx.data)]
    if stx.operation == 1:
        out["delegatecall_target"] = stx.to.hex()
        if stx.to in msco:
            try:
                calls = [(to, v, d) for (op, to, v, d) in g.decode_multisend(stx.data)]
            except g.DecodeError:
                calls = []
        else:
            calls = []
    recipients, tokens = {}, {}
    for to, _v, d in calls:
        if not d:
            recipients[to] = 0
        elif d[:4] == g.SEL_ERC20_TRANSFER and len(d) == 68 and to != outer.to:
            tokens[to] = 1 << 255
            recipients[d[16:36]] = 0
    pol = g.Policy(chain_id=outer.chain_id or 1, safe=outer.to, owners=[], threshold=0, multisend_call_only=msco,
                   recipients=recipients, tokens=tokens, native_cap_wei=1 << 255, time_lock_s=0, safe_nonce=None,
                   require_signatures=False)
    v = g.CustodyGate(pol).evaluate(raw, now=10 ** 10, commit=False)
    pol.allow_value_field_on_delegatecall = True
    v2 = g.CustodyGate(pol).evaluate(raw, now=10 ** 10, commit=False)
    out["decision_relaxed"], out["reasons_relaxed"] = v2.decision, [r.split(":")[0] for r in v2.reasons]
    out["strict_only_reason"] = [r for r in v.reasons if r == "DELEGATECALL_WITH_VALUE"]
    out["decision"], out["reasons"], out["kind"] = v.decision, [r.split(":")[0] + (":" + r.split(":")[1] if r.startswith("CONTROL") else "") for r in v.reasons], v.kind
    out["n_transfers"] = len(v.transfers)
    return out


if __name__ == "__main__":
    fix, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = (fix / "mainnet_safe_txs.jsonl").read_text().splitlines()
    with Pool(int(sys.argv[3]) if len(sys.argv) > 3 else 8) as p:
        rows = p.map(one, lines, chunksize=8)
    (out_dir / "n4_mainnet_rows.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    dec = [r for r in rows if "strict_decode_error" not in r]
    matched = [r for r in dec if r.get("hash_match")]
    reasons = Counter(x for r in dec for x in set(r["reasons"]))
    summary = {
        "source": json.loads((fix / "mainnet_safe_txs.meta.json").read_text()),
        "n": len(rows),
        "outer_tx_hash_recomputed_ok": sum(r.get("tx_hash_ok", False) for r in rows),
        "strict_decode_ok": len(dec),
        "strict_decode_errors": dict(Counter(r["strict_decode_error"] for r in rows if "strict_decode_error" in r)),
        "safe_tx_hash_matches_chain_event": len(matched),
        "safe_tx_hash_unmatched": len(dec) - len(matched),
        "unmatched_note": f"no nonce below {MAX_NONCE} reproduced the emitted hash with either Safe domain form",
        "gate_pure_python_hash_agrees_on_matched": sum(r["gate_hash_ok"] for r in matched),
        "legacy_domain_safes": sum(r["legacy_domain"] for r in matched),
        "signature_kinds": dict(Counter(x for r in matched for x in r["sig_kinds"])),
        "txs_whose_signature_blob_is_a_whole_number_of_65_byte_slots": sum(r["sig_blob_exact_slots"] for r in matched),
        "txs_where_every_ecdsa_signature_recovers_and_is_sorted": sum(r["ecdsa_all_recovered_and_sorted"] for r in matched),
        "permissive_policy_decision": dict(Counter(r["decision"] for r in dec)),
        "permissive_policy_block_reasons": dict(reasons.most_common()),
        "kind": dict(Counter(r["kind"] for r in dec)),
        "delegatecall_to_callonly_library_with_nonzero_value_field": sum(bool(r["strict_only_reason"]) for r in dec),
        "permissive_policy_decision_if_that_field_is_tolerated": dict(Counter(r["decision_relaxed"] for r in dec)),
        "permissive_policy_block_reasons_if_that_field_is_tolerated": dict(Counter(x for r in dec for x in set(r["reasons_relaxed"])).most_common()),
        "delegatecall_targets": dict(Counter(r["delegatecall_target"] for r in dec if "delegatecall_target" in r).most_common(12)),
        "delegatecall_target_labels_recalled_not_verified": {
            "40a2accbd92bca938b02010e17a5b8929b49130d": "MultiSendCallOnly 1.3.0 (bytecode fixture fetched from this address)",
            "9641d764fc13c8b624c04430c7356c1c7c8102e2": "MultiSendCallOnly 1.4.1"},
    }
    summary["pass"] = bool(summary["outer_tx_hash_recomputed_ok"] == len(rows)
                           and summary["gate_pure_python_hash_agrees_on_matched"] == len(matched)
                           and len(matched) >= 0.98 * len(dec))
    (out_dir / "n4_mainnet.result.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps({k_: v for k_, v in summary.items() if k_ != "source"}, indent=1))
