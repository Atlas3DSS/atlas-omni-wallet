#!/usr/bin/env python3
"""Measure on-chain verification of LMS and SLH-DSA signatures on a local Anvil chain.

Compiles the three contracts with the vendored solc, starts Anvil, deploys them with signed transactions, then
for every case first asks the node with eth_call and then sends a signed transaction that verifies the signature
and records the result in storage and in a log. Gas figures are read from the transaction receipts.

Environment: FOUNDRY_BIN = directory holding `anvil`. Run with the venv's python (see run.sh).
Output: results/onchain_verify.json, results/raw_txs/*.hex, results/anvil.log.
"""
import hashlib
import json
import os
import socket
import statistics
import subprocess
import sys
import time
import urllib.request
from importlib.metadata import version
from pathlib import Path

from eth_abi import decode as abi_decode, encode as abi_encode
from eth_account import Account
from eth_utils import keccak, to_checksum_address

HERE = Path(__file__).resolve().parent
RES = HERE / "results"
RAW = RES / "raw_txs"
SOLC = HERE / "bin" / "solc"
SOLC_ARGS = ["--optimize", "--optimize-runs", "200", "--via-ir"]
# First account of Anvil's fixed development mnemonic ("test test ... junk"). Public test key, no value.
DEV_KEY = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"
SCHEMES = {0: "LMS", 1: "SLH-DSA", 2: "ECDSA", 3: "noop"}


def sha256_hex(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def selector(sig: str) -> bytes:
    return keccak(text=sig)[:4]


class Rpc:
    def __init__(self, url):
        self.url, self.n = url, 0

    def call(self, method, params=None, allow_error=False):
        self.n += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or []}).encode()
        req = urllib.request.Request(self.url, body, {"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            out = json.loads(r.read())
        if "error" in out:
            if allow_error:
                return {"__error__": out["error"]}
            raise RuntimeError(f"{method}: {out['error']}")
        return out["result"]


class Chain:
    def __init__(self, rpc):
        self.rpc = rpc
        self.acct = Account.from_key(DEV_KEY)
        self.chain_id = int(rpc.call("eth_chainId"), 16)
        self.nonce = int(rpc.call("eth_getTransactionCount", [self.acct.address, "latest"]), 16)
        blk = rpc.call("eth_getBlockByNumber", ["latest", False])
        self.block_gas_limit = int(blk["gasLimit"], 16)

    def send(self, to, data: bytes, gas=None):
        """Sign and send one EIP-1559 transaction. Returns (raw, receipt, block)."""
        rpc = self.rpc
        call = {"from": self.acct.address, "data": "0x" + data.hex()}
        if to:
            call["to"] = to
        est = rpc.call("eth_estimateGas", [call], allow_error=True)
        if isinstance(est, dict):
            est_gas, est_err = None, est["__error__"]
            gas = gas or min(self.block_gas_limit, 16_000_000)
        else:
            est_gas, est_err = int(est, 16), None
            gas = gas or min(self.block_gas_limit, int(est_gas * 1.25) + 50_000)
        base = int(rpc.call("eth_getBlockByNumber", ["latest", False])["baseFeePerGas"], 16)
        tx = {"type": 2, "chainId": self.chain_id, "nonce": self.nonce, "to": to or "", "value": 0, "data": data,
              "gas": gas, "maxFeePerGas": 2 * base + 2_000_000_000, "maxPriorityFeePerGas": 1_000_000_000}
        if not to:
            tx.pop("to")
        signed = self.acct.sign_transaction(tx)
        raw = bytes(signed.raw_transaction)
        h = rpc.call("eth_sendRawTransaction", ["0x" + raw.hex()])
        assert h == "0x" + keccak(raw).hex(), "node returned a different transaction hash"
        self.nonce += 1
        for _ in range(600):
            rc = rpc.call("eth_getTransactionReceipt", [h])
            if rc:
                break
            time.sleep(0.05)
        else:
            raise RuntimeError("no receipt")
        blk = rpc.call("eth_getBlockByHash", [rc["blockHash"], False])
        return raw, rc, blk, est_gas, est_err

    def eth_call(self, to, data: bytes):
        r = self.rpc.call("eth_call", [{"from": self.acct.address, "to": to, "data": "0x" + data.hex()}, "latest"],
                          allow_error=True)
        if isinstance(r, dict):
            return None, r["__error__"]
        return bytes.fromhex(r[2:]), None


def calldata_stats(data: bytes) -> dict:
    z = data.count(0)
    nz = len(data) - z
    return {"calldata_bytes": len(data), "calldata_zero_bytes": z, "calldata_nonzero_bytes": nz,
            "intrinsic_gas": 21000 + 4 * z + 16 * nz,                 # 21000 + 4 per zero byte + 16 per non-zero
            "eip7623_floor_gas": 21000 + 10 * (z + 4 * nz),            # 21000 + 10 per token, 40 per non-zero byte
            "calldata_gas_if_16_per_byte": 16 * len(data), "calldata_gas_if_40_per_byte": 40 * len(data)}


def flip(b: bytes, off: int, mask: int = 0x01) -> bytes:
    off %= len(b)
    return b[:off] + bytes([b[off] ^ mask]) + b[off + 1:]


def build_cases(lms, slh, acvp):
    """Each case: name, scheme, fn (harness function), args builder, expected bool, plus what to log."""
    cases = []

    def lms_case(name, v, pk, msg, sig, expected, tamper=None):
        cases.append({"name": name, "scheme": "LMS", "param": v["param"], "signer": v["signer"], "expected": expected,
                      "tamper": tamper, "kind": "lms", "pk": pk, "msg": msg, "sig": sig})

    for v in lms:
        pk, msg, sig = bytes.fromhex(v["pk"]), bytes.fromhex(v["msg"]), bytes.fromhex(v["sig"])
        lms_case(v["name"] + "_valid", v, pk, msg, sig, True)
        if v["name"].endswith("_q0"):
            q = int.from_bytes(sig[:4], "big")
            h = v["h"]
            t = [("sig_flip_C", pk, msg, flip(sig, 10)), ("sig_flip_y0", pk, msg, flip(sig, 45)),
                 ("sig_flip_y33", pk, msg, flip(sig, 40 + 33 * 32 + 5)), ("sig_flip_path_last", pk, msg, flip(sig, -1)),
                 ("msg_flip", pk, flip(msg, 0), sig), ("pk_flip_root", flip(pk, -1), msg, sig),
                 ("pk_flip_I", flip(pk, 10), msg, sig),
                 ("wrong_leaf_index_q_xor_1", pk, msg, (q ^ 1).to_bytes(4, "big") + sig[4:]),
                 ("leaf_index_out_of_range", pk, msg, (1 << h).to_bytes(4, "big") + sig[4:]),
                 ("sig_truncated_32", pk, msg, sig[:-32]),
                 ("sig_lms_type_changed", pk, msg, sig[:1128] + b"\x00\x00\x00\x05" + sig[1132:])]
            for (tn, tpk, tmsg, tsig) in t:
                lms_case(f"{v['name']}_{tn}", v, tpk, tmsg, tsig, False, tn)

    def slh_case(name, param, ps, iface, signer, pk, ctx, msg, sig, expected, tamper=None, extra=None):
        c = {"name": name, "scheme": "SLH-DSA", "param": param, "signer": signer, "expected": expected,
             "tamper": tamper, "kind": "slh_" + iface, "param_set": ps, "pk": pk, "ctx": ctx, "msg": msg, "sig": sig}
        c.update(extra or {})
        cases.append(c)

    for v in slh:
        pk, msg, sig, ctx = (bytes.fromhex(v[k]) for k in ("pk", "msg", "sig", "ctx"))
        ps = v["param_set"]
        ex = {"randomness": v["randomness"]}
        slh_case(v["name"] + "_valid", v["param"], ps, "pure", v["signer"], pk, ctx, msg, sig, True, None, ex)
        if "deterministic_ctx0" in v["name"]:
            ht = len(sig) - (35 + (9 if ps == 0 else 3)) * 16 * (7 if ps == 0 else 22)
            t = [("sig_flip_R", ps, pk, ctx, msg, flip(sig, 0)), ("sig_flip_fors", ps, pk, ctx, msg, flip(sig, 21)),
                 ("sig_flip_ht_first_wots", ps, pk, ctx, msg, flip(sig, ht + 3)),
                 ("sig_flip_last_byte", ps, pk, ctx, msg, flip(sig, -1)),
                 ("msg_flip", ps, pk, ctx, flip(msg, 0), sig), ("pk_flip_seed", ps, flip(pk, 0), ctx, msg, sig),
                 ("pk_flip_root", ps, flip(pk, -1), ctx, msg, sig), ("wrong_context", ps, pk, b"x", msg, sig),
                 ("wrong_param_set", 1 - ps, pk, ctx, msg, sig), ("sig_truncated_16", ps, pk, ctx, msg, sig[:-16])]
            for (tn, tps, tpk, tctx, tmsg, tsig) in t:
                slh_case(f"{v['name']}_{tn}", v["param"], tps, "pure", v["signer"], tpk, tctx, tmsg, tsig, False, tn, ex)

    for c in acvp["cases"]:
        slh_case(f"acvp_tg{c['tgId']}_tc{c['tcId']}", c["param"], c["param_set"], c["interface"],
                 "NIST ACVP sigVer sample vector", bytes.fromhex(c["pk"]), bytes.fromhex(c["ctx"]),
                 bytes.fromhex(c["msg"]), bytes.fromhex(c["sig"]), c["expected"], None,
                 {"acvp_reason": c["reason"], "acvp_tcId": c["tcId"]})

    k = Account.from_key(keccak(text="omni-wallet-1226 ecdsa baseline key"))
    digest = keccak(text="omni-wallet-1226 ecdsa baseline message")
    s = k.unsafe_sign_hash(digest)
    for name, dg, exp in (("ecdsa_secp256k1_valid", digest, True), ("ecdsa_secp256k1_digest_flip", flip(digest, 0), False)):
        cases.append({"name": name, "scheme": "ECDSA", "param": "secp256k1 ecrecover precompile", "signer": "eth-account",
                      "expected": exp, "tamper": None if exp else "digest_flip", "kind": "ecdsa", "digest": dg,
                      "v": s.v, "r": s.r.to_bytes(32, "big"), "s": s.s.to_bytes(32, "big"), "address": k.address})
    for n in (1452, 7856, 17088):
        blob = hashlib.shake_256(f"noop-{n}".encode()).digest(n)
        cases.append({"name": f"noop_blob_{n}", "scheme": "noop", "param": f"{n} bytes of calldata, no verification",
                      "signer": "", "expected": True, "tamper": None, "kind": "noop", "blob": blob})
    return cases


def encode_case(c):
    tag = keccak(text=c["name"])
    k = c["kind"]
    if k == "lms":
        d = selector("checkLms(bytes32,bytes,bytes,bytes)") + abi_encode(
            ["bytes32", "bytes", "bytes", "bytes"], [tag, c["pk"], c["msg"], c["sig"]])
    elif k == "slh_pure":
        pk = c["pk"] if len(c["pk"]) == 32 else c["pk"].ljust(32, b"\0")[:32]
        d = selector("checkSlhPure(bytes32,uint8,bytes32,bytes,bytes,bytes)") + abi_encode(
            ["bytes32", "uint8", "bytes32", "bytes", "bytes", "bytes"], [tag, c["param_set"], pk, c["ctx"], c["msg"], c["sig"]])
    elif k == "slh_internal":
        d = selector("checkSlhInternal(bytes32,uint8,bytes32,bytes,bytes)") + abi_encode(
            ["bytes32", "uint8", "bytes32", "bytes", "bytes"], [tag, c["param_set"], c["pk"], c["msg"], c["sig"]])
    elif k == "ecdsa":
        d = selector("checkEcdsa(bytes32,bytes32,uint8,bytes32,bytes32,address)") + abi_encode(
            ["bytes32", "bytes32", "uint8", "bytes32", "bytes32", "address"],
            [tag, c["digest"], c["v"], c["r"], c["s"], c["address"]])
    else:
        d = selector("noop(bytes32,bytes)") + abi_encode(["bytes32", "bytes"], [tag, c["blob"]])
    return tag, d


def main():
    fb = os.environ.get("FOUNDRY_BIN")
    if not fb or not Path(fb, "anvil").exists():
        sys.exit("set FOUNDRY_BIN to the directory that holds anvil")
    anvil = str(Path(fb, "anvil"))
    RES.mkdir(exist_ok=True)
    RAW.mkdir(exist_ok=True)
    for f in RAW.glob("*.hex"):
        f.unlink()

    # compile
    srcs = sorted((HERE / "contracts").glob("*.sol"))
    cj = subprocess.run([str(SOLC), *SOLC_ARGS, "--combined-json", "abi,bin,bin-runtime"] + [f"contracts/{s.name}" for s in srcs],
                        cwd=HERE, capture_output=True, text=True)
    if cj.returncode:
        sys.exit(cj.stderr)
    comp = json.loads(cj.stdout)["contracts"]
    code = {k.split(":")[1]: v for k, v in comp.items()}
    solc_version = subprocess.run([str(SOLC), "--version"], capture_output=True, text=True).stdout.strip().splitlines()[-1]

    # vectors
    vec = {}
    for name in ("lms", "slhdsa", "acvp_slhdsa_sha2_128"):
        p = HERE / "vectors" / f"{name}.json"
        if not p.exists():
            sys.exit(f"missing {p}; run gen_vectors.py first")
        vec[name] = (json.loads(p.read_text()), sha256_hex(p.read_bytes()))
    cases = build_cases(vec["lms"][0], vec["slhdsa"][0], vec["acvp_slhdsa_sha2_128"][0])

    # chain
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    anvil_args = [anvil, "--port", str(port), "--host", "127.0.0.1"]
    log = open(RES / "anvil.log", "w")
    proc = subprocess.Popen(anvil_args, stdout=log, stderr=subprocess.STDOUT)
    try:
        rpc = Rpc(f"http://127.0.0.1:{port}")
        for _ in range(200):
            try:
                rpc.call("eth_chainId")
                break
            except Exception:
                time.sleep(0.05)
        else:
            sys.exit("anvil did not start")
        ch = Chain(rpc)
        node_info = rpc.call("anvil_nodeInfo", allow_error=True)
        genesis = rpc.call("eth_getBlockByNumber", ["0x0", False])

        def save_raw(raw: bytes) -> dict:
            h = keccak(raw).hex()
            (RAW / f"{h}.hex").write_text(raw.hex() + "\n")
            out = {"raw_tx_file": f"raw_txs/{h}.hex", "raw_tx_bytes": len(raw), "raw_tx_sha256": sha256_hex(raw)}
            if len(raw) <= 4096:
                out["raw_tx_hex"] = raw.hex()
            return out

        def receipt_fields(rc, blk):
            return {"tx_hash": rc["transactionHash"], "block_number": int(rc["blockNumber"], 16),
                    "block_hash": rc["blockHash"], "block_timestamp": int(blk["timestamp"], 16),
                    "block_gas_limit": int(blk["gasLimit"], 16), "receipt_status": int(rc["status"], 16),
                    "gas_used": int(rc["gasUsed"], 16), "effective_gas_price": int(rc["effectiveGasPrice"], 16)}

        deploys = {}

        def deploy(name, ctor=b""):
            data = bytes.fromhex(code[name]["bin"]) + ctor
            raw, rc, blk, est, err = ch.send(None, data)
            assert int(rc["status"], 16) == 1, f"deploy {name} failed"
            addr = to_checksum_address(rc["contractAddress"])
            onchain = bytes.fromhex(rpc.call("eth_getCode", [addr, "latest"])[2:])
            deploys[name] = {"address": addr, "runtime_bytes": len(onchain), "runtime_sha256": sha256_hex(onchain),
                             "raw_tx_hex": raw.hex(), **receipt_fields(rc, blk), **calldata_stats(data)}
            return addr

        lms_addr = deploy("LmsVerifier")
        slh_addr = deploy("SlhDsaSha2Verifier")
        har_addr = deploy("VerifyHarness", abi_encode(["address", "address"], [lms_addr, slh_addr]))
        topic = "0x" + keccak(text="Checked(bytes32,uint8,bool,uint256)").hex()

        out_cases = []
        for c in cases:
            tag, data = encode_case(c)
            ret, err = ch.eth_call(har_addr, data)
            call_result = "revert" if err else bool(abi_decode(["bool"], ret)[0])
            raw, rc, blk, est, est_err = ch.send(har_addr, data)
            status = int(rc["status"], 16)
            ev = [l for l in rc["logs"] if l["topics"][0] == topic and l["topics"][1] == "0x" + tag.hex()]
            ev_ok = ev_gas = None
            if ev:
                sch, ev_ok, ev_gas = abi_decode(["uint8", "bool", "uint256"], bytes.fromhex(ev[0]["data"][2:]))
            stored, _ = ch.eth_call(har_addr, selector("result(bytes32)") + tag)
            stored = int.from_bytes(stored, "big") if stored else None
            tx_result = "revert" if status == 0 else ev_ok
            accepted = (tx_result is True)
            consistent = (call_result == tx_result) and (status == 0 or stored == (2 if ev_ok else 1))
            verdict = "PASS" if (accepted == c["expected"] and consistent) else "FAIL"
            cs = calldata_stats(data)
            rf = receipt_fields(rc, blk)
            rec = {"name": c["name"], "scheme": c["scheme"], "parameter_set": c["param"], "vector_source": c["signer"],
                   "tamper": c["tamper"], "expected_accept": c["expected"], "eth_call_result": call_result,
                   "tx_result": tx_result, "stored_result": stored, "verdict": verdict, "tag": "0x" + tag.hex(),
                   **rf, **cs, "execution_gas": rf["gas_used"] - cs["intrinsic_gas"],
                   "verify_gas_event": ev_gas, "eth_estimate_gas": est, **save_raw(raw)}
            if c["kind"] == "lms":
                rec.update({"public_key_hex": c["pk"].hex(), "message_hex": c["msg"].hex(), "signature_hex": c["sig"].hex(),
                            "signature_bytes": len(c["sig"])})
            elif c["kind"].startswith("slh"):
                rec.update({"interface": c["kind"][4:], "public_key_hex": c["pk"].hex(), "context_hex": c["ctx"].hex(),
                            "message_bytes": len(c["msg"]), "message_sha256": sha256_hex(c["msg"]),
                            "signature_bytes": len(c["sig"]), "signature_sha256": sha256_hex(c["sig"]),
                            "signature_location": "inside the raw transaction file; untampered originals in vectors/"})
                if len(c["msg"]) <= 64:
                    rec["message_hex"] = c["msg"].hex()
                for k in ("randomness", "acvp_reason", "acvp_tcId"):
                    if k in c:
                        rec[k] = c[k]
            elif c["kind"] == "ecdsa":
                rec.update({"digest_hex": c["digest"].hex(), "v": c["v"], "r": c["r"].hex(), "s": c["s"].hex(),
                            "expected_address": c["address"], "signature_bytes": 65})
            if "signature_bytes" in rec:
                n = rec["signature_bytes"]
                rec["signature_calldata_gas_if_16_per_byte"] = 16 * n
                rec["signature_calldata_gas_if_40_per_byte"] = 40 * n
            out_cases.append(rec)
            print(f"{verdict} {c['name']:<58} accept={tx_result!s:<6} gasUsed={rf['gas_used']:>9,} verify={ev_gas}")

        last = rpc.call("eth_getBlockByNumber", ["latest", False])
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        log.close()

    def summarize(pred):
        xs = [c for c in out_cases if c["expected_accept"] and c["verdict"] == "PASS" and pred(c)]
        if not xs:
            return None
        g = lambda k: [c[k] for c in xs]
        return {"valid_cases": len(xs), "signature_bytes": xs[0].get("signature_bytes"),
                "verify_gas_min": min(g("verify_gas_event")), "verify_gas_median": int(statistics.median(g("verify_gas_event"))),
                "verify_gas_max": max(g("verify_gas_event")),
                "tx_gas_used_min": min(g("gas_used")), "tx_gas_used_median": int(statistics.median(g("gas_used"))),
                "tx_gas_used_max": max(g("gas_used")),
                "intrinsic_plus_calldata_gas_median": int(statistics.median(g("intrinsic_gas"))),
                "eip7623_floor_gas_median": int(statistics.median(g("eip7623_floor_gas"))),
                "message_bytes_note": "32-byte messages" if all(c.get("message_bytes", 32) == 32 for c in xs) else "mixed message sizes"}

    short = lambda c: c.get("message_bytes", 32) == 32
    summary = {
        "LMS_SHA256_M32_H10_W8": summarize(lambda c: c["scheme"] == "LMS" and "_h10_" in c["name"]),
        "LMS_SHA256_M32_H15_W8": summarize(lambda c: c["scheme"] == "LMS" and "_h15_" in c["name"]),
        "LMS_SHA256_M32_H20_W8": summarize(lambda c: c["scheme"] == "LMS" and "_h20_" in c["name"]),
        "SLH-DSA-SHA2-128s_32B_msg": summarize(lambda c: c["parameter_set"] == "SLH-DSA-SHA2-128s" and short(c) and "_py_" in c["name"]),
        "SLH-DSA-SHA2-128f_32B_msg": summarize(lambda c: c["parameter_set"] == "SLH-DSA-SHA2-128f" and short(c) and "_py_" in c["name"]),
        "SLH-DSA-SHA2-128s_acvp": summarize(lambda c: c["parameter_set"] == "SLH-DSA-SHA2-128s" and c["name"].startswith("acvp")),
        "SLH-DSA-SHA2-128f_acvp": summarize(lambda c: c["parameter_set"] == "SLH-DSA-SHA2-128f" and c["name"].startswith("acvp")),
        "ECDSA_secp256k1_ecrecover": summarize(lambda c: c["scheme"] == "ECDSA"),
        "noop_1452B": summarize(lambda c: c["name"] == "noop_blob_1452"),
        "noop_7856B": summarize(lambda c: c["name"] == "noop_blob_7856"),
        "noop_17088B": summarize(lambda c: c["name"] == "noop_blob_17088"),
    }
    n_pass = sum(c["verdict"] == "PASS" for c in out_cases)
    result = {
        "what": "On-chain verification of LMS (RFC 8554 / SP 800-208) and SLH-DSA-SHA2-128s/128f (FIPS 205) "
                "signatures, measured from transaction receipts on a local Anvil chain.",
        "gas_fields": {
            "gas_used": "gasUsed in the transaction receipt",
            "intrinsic_gas": "21000 + 4 per zero calldata byte + 16 per non-zero calldata byte, over the whole calldata",
            "execution_gas": "gas_used - intrinsic_gas: the verifier plus the harness (ABI decoding, one storage write, one log)",
            "verify_gas_event": "gasleft() difference around the external call to the verifier, read from the Checked log",
            "eip7623_floor_gas": "21000 + 10 per zero byte + 40 per non-zero byte; the transaction pays the larger of this and intrinsic + execution",
            "noop_*": "same harness bookkeeping and the same number of calldata bytes with no verification",
        },
        "environment": {
            "anvil_version": subprocess.run([anvil, "--version"], capture_output=True, text=True).stdout.strip(),
            "anvil_args": anvil_args[1:], "anvil_node_info": node_info, "chain_id": ch.chain_id,
            "genesis_block_hash": genesis["hash"], "block_gas_limit": ch.block_gas_limit,
            "last_block_number": int(last["number"], 16), "last_block_hash": last["hash"],
            "anvil_sha256": sha256_hex(Path(anvil).read_bytes()),
            "solc_version": solc_version, "solc_args": SOLC_ARGS, "solc_sha256": sha256_hex(SOLC.read_bytes()),
            "python": sys.version.split()[0],
            "packages": {p: version(p) for p in ("eth-account", "eth-abi", "eth-utils")},
            "sender": ch.acct.address, "sender_key_note": "Anvil's fixed development account 0",
        },
        "sources_sha256": {s.name: sha256_hex(s.read_bytes()) for s in srcs},
        "vectors_sha256": {k + ".json": v[1] for k, v in vec.items()},
        "acvp_source": {k: vec["acvp_slhdsa_sha2_128"][0][k] for k in ("source_url", "source_sha256", "vsId", "revision", "isSample")},
        "deployments": deploys,
        "totals": {"cases": len(out_cases), "pass": n_pass, "fail": len(out_cases) - n_pass,
                   "valid_accepted": sum(c["expected_accept"] and c["tx_result"] is True for c in out_cases),
                   "valid_expected": sum(c["expected_accept"] for c in out_cases),
                   "invalid_rejected": sum((not c["expected_accept"]) and c["tx_result"] is not True for c in out_cases),
                   "invalid_expected": sum(not c["expected_accept"] for c in out_cases),
                   "reverted_transactions": sum(c["receipt_status"] == 0 for c in out_cases)},
        "summary": summary,
        "cases": out_cases,
    }
    (RES / "onchain_verify.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({"totals": result["totals"], "summary": summary}, indent=1))
    return 0 if n_pass == len(out_cases) else 1


if __name__ == "__main__":
    sys.exit(main())
