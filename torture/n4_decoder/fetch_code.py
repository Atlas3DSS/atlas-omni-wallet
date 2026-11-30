#!/usr/bin/env python3
"""Fetch deployed mainnet bytecode for the contracts the live Anvil test installs at the same addresses.

The code hash of each entry can be checked by anyone against mainnet (EXTCODEHASH / eth_getCode).
"""
import json
import sys
import time
from pathlib import Path

from fetch_fixtures import RPCS, k256, rpc

CONTRACTS = {
    "safe_singleton_1_3_0": "0xd9Db270c1B5E3Bd161E8c8503c55cEABeE709552",
    "safe_proxy_factory_1_3_0": "0xa6B71E26C5e0845f74c812102Ca7114b6a896AB2",
    "compat_fallback_handler_1_3_0": "0xf48f2B2d2a534e402487b3ee7C18c33Aec0Fe5e4",
    "multisend_call_only_1_3_0": "0x40A2aCCbd92BCA938b02010E17A5b8929b49130D",
    "multisend_1_3_0": "0xA238CBeb142c10Ef7Ad8442C6D1f9E89e07e7761",
    "weth9": "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2",
    "bybit_safe_proxy": "0x1Db92e2EeBC8E0c075a02BeA49a2935BcD2dFCF4",
    "bybit_original_master_copy_1_1_1": "0x34CfAC646f301356fAa8B21e94227e3583Fe3F5F",
    "bybit_tx_delegatecall_target": "0x96221423681A6d52E184D440a8eFCEbB105C7242",
    "bybit_tx_new_implementation": "0xbDd077f651EBe7f7b3cE16fe5F2b025BE2969516",
}

if __name__ == "__main__":
    out = {}
    for name, addr in CONTRACTS.items():
        codes = {}
        for url in RPCS:
            try:
                codes[url] = rpc(url, "eth_getCode", [addr, "latest"])
            except Exception as e:      # noqa: BLE001
                codes[url] = f"error: {e}"
        good = [c for c in codes.values() if c.startswith("0x")]
        agree = len(set(good)) == 1 and len(good) >= 2
        code = good[0] if good else "0x"
        out[name] = {"address": addr, "code": code, "bytes": len(code) // 2 - 1,
                     "keccak256": "0x" + k256(bytes.fromhex(code[2:])).hex(),
                     "endpoints_returning_code": len(good), "endpoints_agree": agree}
        print(name, addr, out[name]["bytes"], "bytes", "agree" if agree else "NOT CONFIRMED BY TWO ENDPOINTS")
    out["_meta"] = {"endpoints": RPCS, "block_tag": "latest", "fetched_unix": int(time.time())}
    Path(sys.argv[1]).write_text(json.dumps(out, indent=1) + "\n")
