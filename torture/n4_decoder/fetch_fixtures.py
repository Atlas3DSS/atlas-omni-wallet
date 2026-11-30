#!/usr/bin/env python3
"""Fetch public mainnet fixtures for the decoder gate. Network step; the gate tests then run offline.

  bybit_tx.json          the February 2025 Bybit Safe transaction and its receipt, from two endpoints
  mainnet_safe_txs.jsonl recent direct `execTransaction` calls on Safe accounts with their ExecutionSuccess log

Every fixture is self-checking: the raw signed transaction is rebuilt from the fields and its Keccak-256 must
equal the transaction hash, so a lying endpoint cannot alter the bytes unnoticed.
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

import rlp
from Crypto.Hash import keccak

RPCS = ["https://ethereum-rpc.publicnode.com", "https://eth.drpc.org", "https://1rpc.io/eth"]
BYBIT_TX = "0x46deef0f52e3a983b67abf4714448a41dd7ffd6d32d32da69d62081c68ad7882"
EXEC_SELECTOR = "0x6a761202"


def k256(b):
    return keccak.new(digest_bits=256, data=b).digest()


TOPIC_SUCCESS = "0x" + k256(b"ExecutionSuccess(bytes32,uint256)").hex()


def rpc(url, method, params, timeout=40):
    req = urllib.request.Request(url, json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode(),
                                 {"content-type": "application/json", "user-agent": "fixture-fetch/1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = json.loads(r.read())
    if "error" in out:
        raise RuntimeError(f"{method}: {out['error']}")
    return out["result"]


def rpc_any(method, params):
    last = None
    for attempt in range(3):
        for url in RPCS:
            try:
                return rpc(url, method, params), url
            except Exception as e:      # noqa: BLE001 - any endpoint failure moves to the next endpoint
                last = e
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"all endpoints failed for {method}: {last}")


def i2b(h):
    n = int(h, 16)
    return n.to_bytes((n.bit_length() + 7) // 8, "big")


def raw_from_json(tx):
    """Rebuild the signed raw transaction from JSON-RPC fields. Types 0, 1 and 2 only."""
    t = int(tx["type"], 16)
    to = bytes.fromhex(tx["to"][2:]) if tx.get("to") else b""
    data = bytes.fromhex(tx["input"][2:])
    if t == 0:
        return rlp.encode([i2b(tx["nonce"]), i2b(tx["gasPrice"]), i2b(tx["gas"]), to, i2b(tx["value"]), data,
                           i2b(tx["v"]), i2b(tx["r"]), i2b(tx["s"])])
    acc = [[bytes.fromhex(a["address"][2:]), [bytes.fromhex(k[2:]) for k in a["storageKeys"]]]
           for a in tx.get("accessList", [])]
    y = i2b(tx.get("yParity", tx["v"]))
    if t == 1:
        body = [i2b(tx["chainId"]), i2b(tx["nonce"]), i2b(tx["gasPrice"]), i2b(tx["gas"]), to, i2b(tx["value"]),
                data, acc, y, i2b(tx["r"]), i2b(tx["s"])]
    elif t == 2:
        body = [i2b(tx["chainId"]), i2b(tx["nonce"]), i2b(tx["maxPriorityFeePerGas"]), i2b(tx["maxFeePerGas"]),
                i2b(tx["gas"]), to, i2b(tx["value"]), data, acc, y, i2b(tx["r"]), i2b(tx["s"])]
    else:
        return None
    return bytes([t]) + rlp.encode(body)


def fetch_bybit(out_dir):
    per = {}
    for url in RPCS:
        try:
            tx = rpc(url, "eth_getTransactionByHash", [BYBIT_TX])
            rc = rpc(url, "eth_getTransactionReceipt", [BYBIT_TX])
            raw = raw_from_json(tx)
            per[url] = {"tx": tx, "receipt": rc, "raw": "0x" + raw.hex(), "raw_keccak_matches_hash": "0x" + k256(raw).hex() == BYBIT_TX}
        except Exception as e:      # noqa: BLE001
            per[url] = {"error": str(e)}
    good = [v for v in per.values() if v.get("raw_keccak_matches_hash")]
    assert good, per
    assert len({g["raw"] for g in good}) == 1
    receipt = next((g["receipt"] for g in good if g["receipt"]), None)
    doc = {"tx_hash": BYBIT_TX, "raw": good[0]["raw"], "tx": good[0]["tx"], "receipt": receipt,
           "receipt_available_from": [u for u, v in per.items() if v.get("receipt")],
           "endpoints_agreeing": [u for u, v in per.items() if v.get("raw_keccak_matches_hash")],
           "endpoint_errors": {u: v["error"] for u, v in per.items() if "error" in v},
           "fetched_unix": int(time.time())}
    (out_dir / "bybit_tx.json").write_text(json.dumps(doc, indent=1) + "\n")
    print("bybit: raw", len(good[0]["raw"]) // 2 - 1, "bytes; endpoints agreeing:", len(doc["endpoints_agreeing"]))


def fetch_corpus(out_dir, want, step=40, max_blocks=20000):
    head = int(rpc_any("eth_blockNumber", [])[0], 16) - 8
    path = out_dir / "mainnet_safe_txs.jsonl"
    seen, kept, skipped = set(), 0, {"not_direct": 0, "tx_type": 0, "hash_mismatch": 0, "multi_log": 0}
    lo_block = head
    with path.open("w") as f:
        b = head
        while kept < want and head - b < max_blocks:
            lo = b - step + 1
            try:
                logs, _ = rpc_any("eth_getLogs", [{"fromBlock": hex(lo), "toBlock": hex(b), "topics": [TOPIC_SUCCESS]}])
            except RuntimeError as e:
                if step > 5:
                    step //= 2
                    continue
                raise e
            b = lo - 1
            lo_block = lo
            by_tx = {}
            for lg in logs:
                by_tx.setdefault(lg["transactionHash"], []).append(lg)
            for h, lgs in by_tx.items():
                if h in seen:
                    continue
                seen.add(h)
                if len(lgs) != 1:
                    skipped["multi_log"] += 1
                    continue
                lg = lgs[0]
                tx, _ = rpc_any("eth_getTransactionByHash", [h])
                if not tx or (tx.get("to") or "").lower() != lg["address"].lower() or not tx["input"].startswith(EXEC_SELECTOR):
                    skipped["not_direct"] += 1
                    continue
                raw = raw_from_json(tx)
                if raw is None:
                    skipped["tx_type"] += 1
                    continue
                if "0x" + k256(raw).hex() != h:
                    skipped["hash_mismatch"] += 1
                    continue
                event_hash = lg["topics"][1] if len(lg["topics"]) > 1 else "0x" + lg["data"][2:66]
                f.write(json.dumps({"tx_hash": h, "block": int(lg["blockNumber"], 16), "block_hash": lg["blockHash"],
                                    "safe": lg["address"].lower(), "raw": "0x" + raw.hex(),
                                    "event_safe_tx_hash": event_hash, "event_indexed": len(lg["topics"]) > 1}) + "\n")
                f.flush()
                kept += 1
                if kept % 100 == 0:
                    print("corpus:", kept, "kept; block", lo, "skipped", skipped, flush=True)
                if kept >= want:
                    break
    meta = {"kept": kept, "skipped": skipped, "head_block": head, "lowest_block": lo_block,
            "topic0": TOPIC_SUCCESS, "endpoints": RPCS, "fetched_unix": int(time.time()),
            "selection": "every ExecutionSuccess log in the block range whose transaction calls execTransaction directly "
                         "on the emitting Safe and has exactly one such log; no other filtering"}
    (out_dir / "mainnet_safe_txs.meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    print("corpus done:", meta)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    fetch_bybit(out)
    if len(sys.argv) > 2:
        fetch_corpus(out, int(sys.argv[2]))
