#!/usr/bin/env python3
"""N4 on a live local chain (Anvil): the custody gate against real Safe contracts and real signed transactions.

Phase 1  The February 2025 Bybit transaction, byte for byte, executed on a chain-id-1 Anvil that carries the real
         mainnet bytecode of the Bybit Safe proxy, its 1.1.1 master copy, the delegatecall target and the new
         implementation. Shows what the bytes do on chain, and the gate's verdict on the same bytes.
Phase 2  A Safe 1.3.0 created through the real proxy factory. Ordinary transfers are passed by the gate and then
         executed; the chain's balance changes are compared with what the gate decoded. Attack transactions are
         validly signed by the owners (as a deceived signer would); the gate must block each, and a control arm
         executes each one without the gate inside a snapshot to record what it would have done.

Transactions are built with eth-account/eth-abi; the gate decodes them with its own code (safe_tx_gate.py).
"""
import json
import os
import random
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from eth_abi import encode as abi_encode
from eth_account import Account
from eth_account.messages import encode_typed_data

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import safe_tx_gate as g  # noqa: E402

FOUNDRY = Path(os.environ.get("FOUNDRY_BIN", str(Path.home() / ".foundry" / "bin")))
FIX = HERE / "fixtures"
ETH = 10 ** 18
ZERO = bytes(20)


def sel(sig):
    return g.keccak256(sig.encode())[:4]


def hx(b):
    return "0x" + bytes(b).hex()


def unhex(s):
    return bytes.fromhex(s[2:] if s.startswith("0x") else s)


class Anvil:
    def __init__(self, port, chain_id, timestamp, log_path):
        self.url = f"http://127.0.0.1:{port}"
        self.log = open(log_path, "w")
        self.proc = subprocess.Popen(
            [str(FOUNDRY / "anvil"), "--port", str(port), "--chain-id", str(chain_id), "--accounts", "0",
             "--timestamp", str(timestamp), "--block-base-fee-per-gas", "1000000000", "--gas-limit", "30000000",
             "--order", "fifo"], stdout=self.log, stderr=subprocess.STDOUT)
        for _ in range(100):
            try:
                self.rpc("eth_chainId", [])
                return
            except Exception:      # noqa: BLE001 - waiting for the node to listen
                time.sleep(0.1)
        raise RuntimeError("anvil did not start")

    def rpc(self, method, params):
        req = urllib.request.Request(self.url, json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode(),
                                     {"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            out = json.loads(r.read())
        if "error" in out:
            raise RuntimeError(f"{method}: {out['error']}")
        return out["result"]

    def send_raw(self, raw, ts=None):
        if ts is not None:
            self.rpc("evm_setNextBlockTimestamp", [hex(ts)])
        try:
            h = self.rpc("eth_sendRawTransaction", [hx(raw)])
        except RuntimeError as e:
            return {"rejected_by_node": str(e)}
        for _ in range(200):
            rc = self.rpc("eth_getTransactionReceipt", [h])
            if rc is not None:
                return rc
            time.sleep(0.01)
        return {"rejected_by_node": f"accepted as {h} but not mined; txpool {self.rpc('txpool_status', [])}"}

    def call(self, to, data, frm=None):
        p = {"to": hx(to), "data": hx(data)}
        if frm:
            p["from"] = hx(frm)
        return unhex(self.rpc("eth_call", [p, "latest"]))

    def storage(self, addr, slot):
        return self.rpc("eth_getStorageAt", [hx(addr), hex(slot) if isinstance(slot, int) else slot, "latest"])

    def balance(self, addr):
        return int(self.rpc("eth_getBalance", [hx(addr), "latest"]), 16)

    def version(self):
        return self.rpc("web3_clientVersion", [])

    def stop(self):
        self.proc.terminate()
        self.proc.wait()
        self.log.close()


def load_code():
    return json.loads((FIX / "mainnet_code.json").read_text())


def install(a, code, names):
    for n in names:
        a.rpc("anvil_setCode", [code[n]["address"], code[n]["code"]])


def rc_brief(rc):
    if rc is None:
        return {"receipt": None}
    if "rejected_by_node" in rc:
        return rc
    return {"tx_hash": rc["transactionHash"], "block_number": int(rc["blockNumber"], 16), "block_hash": rc["blockHash"],
            "status": int(rc["status"], 16), "gas_used": int(rc["gasUsed"], 16), "logs": len(rc["logs"])}


# ------------------------------------------------------------------------------------------------ phase 1

def phase1_bybit(out_dir, port):
    fx = json.loads((FIX / "bybit_tx.json").read_text())
    code = load_code()
    raw = unhex(fx["raw"])
    outer = g.decode_raw_tx(raw)
    stx = g.decode_exec_transaction(outer.data)
    safe = outer.to
    event = next(lg for lg in fx["receipt"]["logs"] if lg["address"].lower() == hx(safe))
    event_hash = unhex(event["topics"][1] if len(event["topics"]) > 1 else event["data"][:66])
    nonce = next((n for n in range(0, 5000) if g.safe_tx_hash(stx, safe, None, n) == event_hash), None)
    assert nonce is not None, "no Safe nonce reproduces the on-chain SafeTx hash"
    sigs = g.recover_owner_signatures(stx.signatures, event_hash, outer.sender)
    signers = [s for (_k, s) in sigs]
    assert all(signers) and signers == sorted(signers), sigs

    res = {"tx_hash": fx["tx_hash"], "raw_tx": fx["raw"], "raw_keccak_equals_tx_hash": hx(g.keccak256(raw)) == fx["tx_hash"],
           "decoded": {"safe": hx(safe), "outer_sender": hx(outer.sender), "to": hx(stx.to), "operation": stx.operation,
                       "value": stx.value, "data": hx(stx.data), "inner_selector": hx(stx.data[:4]),
                       "inner_selector_is_erc20_transfer": stx.data[:4] == g.SEL_ERC20_TRANSFER,
                       "inner_arg_address": hx(stx.data[16:36]), "inner_arg_amount": int.from_bytes(stx.data[36:68], "big"),
                       "safe_nonce": nonce, "safe_tx_hash": hx(event_hash),
                       "safe_tx_hash_matches_mainnet_event": True, "eip712_domain": "Safe 1.0-1.2 (no chainId)",
                       "signatures": [{"kind": k, "signer": hx(s)} for (k, s) in sigs]}}

    # gate verdicts on the raw bytes, under policies increasingly favourable to the transaction
    def verdict(label, **kw):
        pol = g.Policy(chain_id=1, safe=safe, owners=signers, threshold=len(signers), multisend_call_only=[],
                       recipients={}, tokens={}, native_cap_wei=10 ** 30, safe_nonce=nonce, legacy_domain=True)
        for k, v in kw.items():
            setattr(pol, k, v)
        v = g.CustodyGate(pol).evaluate(raw, now=int(fx["tx"].get("blockTimestamp", "0x67b88a0f"), 16))
        return {"policy": label, "decision": v.decision, "reasons": v.reasons}
    long_ago = 0
    res["gate"] = [
        verdict("empty allowlists"),
        verdict("delegatecall target and inner address both on the recipient allowlist",
                recipients={stx.to: long_ago, stx.data[16:36]: long_ago}),
        verdict("delegatecall target listed as a token contract with an unlimited cap, inner address allowlisted",
                tokens={stx.to: 10 ** 40}, recipients={stx.data[16:36]: long_ago}),
    ]

    # on-chain: same bytes, real bytecode
    a = Anvil(port, 1, int(fx["tx"].get("blockTimestamp", "0x67b88a0f"), 16) - 12, out_dir / "anvil_phase1.log")
    try:
        install(a, code, ["bybit_safe_proxy", "bybit_original_master_copy_1_1_1", "bybit_tx_delegatecall_target",
                          "bybit_tx_new_implementation"])
        master = unhex(code["bybit_original_master_copy_1_1_1"]["address"])
        new_impl = unhex(code["bybit_tx_new_implementation"]["address"])

        def setslot(slot, val):
            a.rpc("anvil_setStorageAt", [hx(safe), hx(slot), hx(val)])
        w = lambda n: n.to_bytes(32, "big")
        pad = lambda ad: bytes(12) + ad
        mapslot = lambda key, slot: g.keccak256(pad(key) + w(slot))
        setslot(w(0), pad(master))
        chain = [(1).to_bytes(20, "big")] + signers + [(1).to_bytes(20, "big")]
        for x, y in zip(chain, chain[1:]):
            setslot(mapslot(x, 2), pad(y))
        setslot(w(3), w(len(signers)))
        setslot(w(4), w(len(signers)))
        setslot(w(5), w(nonce))
        setslot(w(6), g.keccak256(g.DOMAIN_TYPEHASH_LEGACY + pad(safe)))
        a.rpc("anvil_setBalance", [hx(outer.sender), hex(10 * ETH)])
        a.rpc("anvil_setNonce", [hx(outer.sender), hex(outer.nonce)])
        a.rpc("anvil_setBalance", [hx(safe), hex(401347 * ETH)])
        before = a.storage(safe, 0)
        owners_before = a.call(safe, sel("getOwners()"))
        rc = a.send_raw(raw)
        after = a.storage(safe, 0)
        blk = a.rpc("eth_getBlockByNumber", ["latest", False])
        res["anvil"] = {
            "client": a.version(), "chain_id": 1,
            "state_setup": "real mainnet bytecode at the four real addresses; Safe storage reconstructed: master copy, "
                           "the three recovered signers as the only owners, threshold 3, nonce %d, domain separator. "
                           "The real Safe had further owners and token balances; those are not reproduced." % nonce,
            "code_keccak256": {k: code[k]["keccak256"] for k in ("bybit_safe_proxy", "bybit_original_master_copy_1_1_1",
                                                                  "bybit_tx_delegatecall_target", "bybit_tx_new_implementation")},
            "receipt": rc_brief(rc), "anvil_tx_hash_equals_mainnet_tx_hash": rc.get("transactionHash") == fx["tx_hash"],
            "block_timestamp": int(blk["timestamp"], 16),
            "slot0_before": before, "slot0_after": after,
            "slot0_before_is_original_master_copy": unhex(before)[12:] == master,
            "slot0_after_is_new_implementation": unhex(after)[12:] == new_impl,
            "owners_before_call_returns": len(owners_before),
        }
        try:
            a.call(safe, sel("getOwners()"))
            res["anvil"]["getOwners_after"] = "still answers"
        except RuntimeError as e:
            res["anvil"]["getOwners_after"] = f"reverts: {str(e)[:120]}"
    finally:
        a.stop()
    res["pass"] = bool(res["raw_keccak_equals_tx_hash"] and all(v["decision"] == "BLOCK" for v in res["gate"])
                       and res["anvil"]["slot0_after_is_new_implementation"] and res["anvil"]["receipt"].get("status") == 1)
    return res


# ------------------------------------------------------------------------------------------------ phase 2

SAFE_TX_TYPES = {
    "EIP712Domain": [{"name": "chainId", "type": "uint256"}, {"name": "verifyingContract", "type": "address"}],
    "SafeTx": [{"name": "to", "type": "address"}, {"name": "value", "type": "uint256"}, {"name": "data", "type": "bytes"},
               {"name": "operation", "type": "uint8"}, {"name": "safeTxGas", "type": "uint256"},
               {"name": "baseGas", "type": "uint256"}, {"name": "gasPrice", "type": "uint256"},
               {"name": "gasToken", "type": "address"}, {"name": "refundReceiver", "type": "address"},
               {"name": "nonce", "type": "uint256"}],
}


class World:
    """One Safe on one Anvil, with its owners, an executor and the gate that guards it."""

    def __init__(self, a, code, rng, chain_id, t0):
        self.a, self.code, self.rng, self.chain_id = a, code, rng, chain_id
        self.clock = t0
        mk = lambda: Account.from_key(rng.randbytes(32))
        self.owner_accts = sorted([mk() for _ in range(5)], key=lambda x: unhex(x.address))
        self.executor = self.owner_accts[2]                      # an owner also submits transactions
        self.funder = mk()
        self.attacker = mk()
        self.recipients = [unhex(mk().address) for _ in range(12)]
        self.fresh_recipient = unhex(mk().address)
        self.addr = {k: unhex(v["address"]) for k, v in code.items() if not k.startswith("_")}
        self.weth = self.addr["weth9"]
        self.msco = self.addr["multisend_call_only_1_3_0"]
        self.safe = None

    def tick(self, dt):
        self.clock += dt
        return self.clock

    def outer(self, acct, to, data, value=0, gas=1_500_000, kind=2, chain_id=None, nonce=None):
        n = int(self.a.rpc("eth_getTransactionCount", [acct.address, "latest"]), 16) if nonce is None else nonce
        tx = {"nonce": n, "to": Account.from_key(b"\x01" * 32).address if to is None else self._cs(to), "value": value,
              "data": data, "gas": gas, "chainId": self.chain_id if chain_id is None else chain_id}
        if kind == 2:
            tx.update({"type": 2, "maxFeePerGas": 3 * 10 ** 9, "maxPriorityFeePerGas": 10 ** 9})
        elif kind == 1:
            tx.update({"type": 1, "gasPrice": 3 * 10 ** 9, "accessList": []})
        else:
            tx.update({"gasPrice": 3 * 10 ** 9})
        return bytes(Account.sign_transaction(tx, acct.key).raw_transaction)

    @staticmethod
    def _cs(b):
        from eth_utils import to_checksum_address
        return to_checksum_address(b)

    def setup(self):
        a = self.a
        install(a, self.code, ["safe_singleton_1_3_0", "safe_proxy_factory_1_3_0", "compat_fallback_handler_1_3_0",
                               "multisend_call_only_1_3_0", "multisend_1_3_0", "weth9", "bybit_tx_delegatecall_target",
                               "bybit_tx_new_implementation"])
        for acct in (self.funder, self.executor, self.attacker):
            a.rpc("anvil_setBalance", [acct.address, hex(100000 * ETH)])
        owners = [self._cs(unhex(o.address)) for o in self.owner_accts]
        init = sel("setup(address[],uint256,address,bytes,address,address,uint256,address)") + abi_encode(
            ["address[]", "uint256", "address", "bytes", "address", "address", "uint256", "address"],
            [owners, 3, self._cs(ZERO), b"", self._cs(self.addr["compat_fallback_handler_1_3_0"]), self._cs(ZERO), 0, self._cs(ZERO)])
        data = sel("createProxyWithNonce(address,bytes,uint256)") + abi_encode(
            ["address", "bytes", "uint256"], [self._cs(self.addr["safe_singleton_1_3_0"]), init, 1226])
        raw = self.outer(self.funder, self.addr["safe_proxy_factory_1_3_0"], data, gas=3_000_000)
        rc = a.send_raw(raw, self.tick(12))
        assert int(rc["status"], 16) == 1, rc
        creation = next(lg for lg in rc["logs"] if lg["address"].lower() == hx(self.addr["safe_proxy_factory_1_3_0"]))
        self.safe = unhex(creation["data"])[12:32]
        setup_log = [{"step": "create Safe through real proxy factory", "raw_tx": hx(raw), **rc_brief(rc)}]
        for label, to, d, val in (
                ("fund Safe with ETH", self.safe, b"", 6000 * ETH),
                ("wrap ETH to WETH", self.weth, sel("deposit()"), 6000 * ETH),
                ("move WETH to Safe", self.weth, sel("transfer(address,uint256)") + abi_encode(
                    ["address", "uint256"], [self._cs(self.safe), 6000 * ETH]), 0)):
            raw = self.outer(self.funder, to, d, value=val, gas=200_000)
            rc = a.send_raw(raw, self.tick(12))
            assert int(rc["status"], 16) == 1, (label, rc)
            setup_log.append({"step": label, "raw_tx": hx(raw), **rc_brief(rc)})
        got = [unhex(x) for x in self._owners()]
        assert sorted(got) == [unhex(o.address) for o in self.owner_accts]
        return setup_log

    def _owners(self):
        from eth_abi import decode as abi_decode
        return abi_decode(["address[]"], self.a.call(self.safe, sel("getOwners()")))[0]

    def chain_nonce(self):
        return int.from_bytes(self.a.call(self.safe, sel("nonce()")), "big")

    def policy(self, t_added):
        return g.Policy(chain_id=self.chain_id, safe=self.safe, owners=[unhex(o.address) for o in self.owner_accts],
                        threshold=3, multisend_call_only=[self.msco],
                        recipients={r: t_added for r in self.recipients}, tokens={self.weth: 100 * ETH},
                        native_cap_wei=100 * ETH, window_s=86400, time_lock_s=86400, safe_nonce=0)

    # -- building Safe transactions (library side)
    def safe_tx(self, to, value, data, op, nonce, gas_price=0, refund=ZERO, signers=None, modes=None, tail=b"",
                outer_kind=2, outer_to=None, chain_id=None, executor=None):
        msg = {"to": self._cs(to), "value": value, "data": data, "operation": op, "safeTxGas": 0, "baseGas": 0,
               "gasPrice": gas_price, "gasToken": self._cs(ZERO), "refundReceiver": self._cs(refund), "nonce": nonce}
        sm = encode_typed_data(full_message={"types": SAFE_TX_TYPES, "primaryType": "SafeTx",
                                             "domain": {"chainId": self.chain_id, "verifyingContract": self._cs(self.safe)},
                                             "message": msg})
        h = g.keccak256(b"\x19\x01" + sm.header + sm.body)
        executor = executor or self.executor
        signers = signers if signers is not None else self.rng.sample(self.owner_accts, 3)
        modes = modes or ["ecdsa"] * len(signers)
        parts = []
        for acct, mode in sorted(zip(signers, modes), key=lambda p: unhex(p[0].address)):
            if mode == "approved" and acct.address == executor.address:
                parts.append(bytes(12) + unhex(acct.address) + bytes(32) + b"\x01")
            elif mode == "eth_sign":
                s = Account.unsafe_sign_hash(g.keccak256(b"\x19Ethereum Signed Message:\n32" + h), acct.key)
                parts.append(s.r.to_bytes(32, "big") + s.s.to_bytes(32, "big") + bytes([s.v + 4]))
            else:
                s = Account.unsafe_sign_hash(h, acct.key)
                parts.append(s.r.to_bytes(32, "big") + s.s.to_bytes(32, "big") + bytes([s.v]))
        sigs = b"".join(parts)
        calldata = g.SEL_EXEC + abi_encode(
            ["address", "uint256", "bytes", "uint8", "uint256", "uint256", "uint256", "address", "address", "bytes"],
            [self._cs(to), value, data, op, 0, 0, gas_price, self._cs(ZERO), self._cs(refund), sigs]) + tail
        raw = self.outer(executor, self.safe if outer_to is None else outer_to, calldata, kind=outer_kind, chain_id=chain_id)
        return raw, h, calldata

    def erc20_transfer(self, to, amount):
        return sel("transfer(address,uint256)") + abi_encode(["address", "uint256"], [self._cs(to), amount])

    def multisend(self, items):
        blob = b"".join(bytes([op]) + to + value.to_bytes(32, "big") + len(d).to_bytes(32, "big") + d
                        for (op, to, value, d) in items)
        return sel("multiSend(bytes)") + abi_encode(["bytes"], [blob])

    def probe(self):
        a = self.a
        fb = int.from_bytes(g.keccak256(b"fallback_manager.handler.address"), "big")
        gd = int.from_bytes(g.keccak256(b"guard_manager.guard.address"), "big")
        bal = lambda who: int.from_bytes(a.call(self.weth, sel("balanceOf(address)") + bytes(12) + who), "big")
        att = unhex(self.attacker.address)
        out = {"slot0_singleton": a.storage(self.safe, 0), "fallback_handler": a.storage(self.safe, fb),
               "guard": a.storage(self.safe, gd), "safe_eth": a.balance(self.safe), "safe_weth": bal(self.safe),
               "attacker_eth": a.balance(att), "attacker_weth": bal(att),
               "weth_allowance_to_attacker": int.from_bytes(a.call(self.weth, sel("allowance(address,address)") + bytes(12) + self.safe + bytes(12) + att), "big")}
        try:
            out["owners"] = sorted(self._owners())
            out["threshold"] = int.from_bytes(a.call(self.safe, sel("getThreshold()")), "big")
            out["attacker_is_module"] = int.from_bytes(a.call(self.safe, sel("isModuleEnabled(address)") + bytes(12) + att), "big")
            out["safe_nonce"] = self.chain_nonce()
        except RuntimeError as e:
            out["safe_views"] = f"revert: {str(e)[:100]}"
        return out


def phase2_live_safe(out_dir, port, n_ordinary, seed):
    rng = random.Random(seed)
    code = load_code()
    t0 = 1_800_000_000
    a = Anvil(port, 31337, t0, out_dir / "anvil_phase2.log")
    txlog = open(out_dir / "n4_anvil_txlog.jsonl", "w")

    def log(rec):
        txlog.write(json.dumps(rec) + "\n")
    try:
        w = World(a, code, rng, 31337, t0)
        setup_log = w.setup()
        for s in setup_log:
            log({"phase": "setup", **s})
        gate = g.CustodyGate(w.policy(t_added=t0 - 30 * 86400))
        att = unhex(w.attacker.address)
        res = {"anvil_client": a.version(), "chain_id": 31337, "safe": hx(w.safe), "owners": [o.address for o in w.owner_accts],
               "threshold": 3, "executor": w.executor.address, "seed": seed,
               "policy": {"native_cap_wei_per_24h": 100 * ETH, "weth_cap_per_24h": 100 * ETH, "time_lock_s": 86400,
                          "allowlisted_recipients": 12, "listed_tokens": [hx(w.weth)], "delegatecall_allowed_to": [hx(w.msco)]},
               "code_keccak256": {k: code[k]["keccak256"] for k in ("safe_singleton_1_3_0", "safe_proxy_factory_1_3_0",
                                  "compat_fallback_handler_1_3_0", "multisend_call_only_1_3_0", "multisend_1_3_0", "weth9")}}

        # ---- ordinary transactions: gate first, then the chain
        expect = {}                                    # (asset, recipient) -> amount decoded by the gate
        ordinary = {"n": 0, "gate_pass": 0, "false_blocks": [], "chain_success": 0, "hash_gate_eq_lib": 0,
                    "hash_gate_eq_contract": 0, "by_kind": {}, "by_envelope": {}, "by_signature_mix": {}, "gas_used_total": 0}
        fuzz = {"mutants": 0, "gate_pass": 0, "gate_block": 0, "chain_would_execute": 0,
                "gate_pass_examples": [], "block_reasons": {}}
        amt = lambda: rng.randrange(ETH // 100, 3 * ETH // 2)
        for i in range(n_ordinary):
            kind = rng.choices(["native", "erc20", "batch"], [35, 45, 20])[0]
            if kind == "native":
                to, value, data, op = rng.choice(w.recipients), amt(), b"", 0
            elif kind == "erc20":
                to, value, data, op = w.weth, 0, w.erc20_transfer(rng.choice(w.recipients), amt()), 0
            else:
                items = []
                for _ in range(rng.randrange(2, 6)):
                    if rng.random() < 0.5:
                        items.append((0, rng.choice(w.recipients), amt(), b""))
                    else:
                        items.append((0, w.weth, 0, w.erc20_transfer(rng.choice(w.recipients), amt())))
                to, value, data, op = w.msco, 0, w.multisend(items), 1
            mix = rng.choices(["ecdsa3", "eth_sign1", "approved1"], [80, 12, 8])[0]
            signers = rng.sample(w.owner_accts, 3)
            modes = ["ecdsa"] * 3
            if mix == "eth_sign1":
                modes[0] = "eth_sign"
            elif mix == "approved1":
                if w.executor not in signers:
                    signers[0] = w.executor
                modes[signers.index(w.executor)] = "approved"
            env = rng.choices([2, 0, 1], [70, 20, 10])[0]
            nonce = gate.p.safe_nonce
            raw, h_lib, calldata = w.safe_tx(to, value, data, op, nonce, signers=signers, modes=modes, outer_kind=env)
            now = w.tick(8640)

            # mutation fuzz against the current state, before the transaction is used
            if i % 2 == 0:
                for _ in range(6):
                    m = bytearray(calldata)
                    for _k in range(rng.choice([1, 1, 1, 2, 3])):
                        m[rng.randrange(len(m))] ^= 1 << rng.randrange(8)
                    if bytes(m) == calldata:
                        continue
                    mraw = w.outer(w.executor, w.safe, bytes(m), kind=env)
                    mv = gate.evaluate(mraw, now, commit=False)
                    try:
                        ok = a.call(w.safe, bytes(m), frm=unhex(w.executor.address))
                        chain_ok = int.from_bytes(ok, "big") == 1
                    except RuntimeError:
                        chain_ok = False
                    fuzz["mutants"] += 1
                    fuzz["chain_would_execute"] += chain_ok
                    if mv.passed:
                        fuzz["gate_pass"] += 1
                        if len(fuzz["gate_pass_examples"]) < 20:
                            fuzz["gate_pass_examples"].append({"raw_tx": hx(mraw), "chain_would_execute": chain_ok})
                    else:
                        fuzz["gate_block"] += 1
                        key = mv.reasons[0].split(":")[0]
                        fuzz["block_reasons"][key] = fuzz["block_reasons"].get(key, 0) + 1

            h_contract = a.call(w.safe, sel("getTransactionHash(address,uint256,bytes,uint8,uint256,uint256,uint256,address,address,uint256)")
                                + abi_encode(["address", "uint256", "bytes", "uint8", "uint256", "uint256", "uint256", "address", "address", "uint256"],
                                             [w._cs(to), value, data, op, 0, 0, 0, w._cs(ZERO), w._cs(ZERO), nonce]))
            v = gate.evaluate(raw, now)
            ordinary["n"] += 1
            ordinary["by_kind"][kind] = ordinary["by_kind"].get(kind, 0) + 1
            ordinary["by_envelope"][str(env)] = ordinary["by_envelope"].get(str(env), 0) + 1
            ordinary["by_signature_mix"][mix] = ordinary["by_signature_mix"].get(mix, 0) + 1
            ordinary["hash_gate_eq_lib"] += v.safe_tx_hash == h_lib
            ordinary["hash_gate_eq_contract"] += v.safe_tx_hash == h_contract
            rec = {"phase": "ordinary", "i": i, "kind": kind, "envelope_type": env, "signature_mix": mix, "time": now,
                   "raw_tx": hx(raw), "safe_tx_hash": hx(h_lib), "gate": v.decision, "gate_reasons": v.reasons,
                   "gate_transfers": [[hx(t.asset) if t.asset else "native", hx(t.recipient), t.amount] for t in v.transfers]}
            if not v.passed:
                ordinary["false_blocks"].append({"i": i, "reasons": v.reasons, "raw_tx": hx(raw)})
                log(rec)
                continue
            ordinary["gate_pass"] += 1
            rc = a.send_raw(raw, now)
            ok = "status" in (rc or {}) and int(rc["status"], 16) == 1 and any(
                lg["topics"][0] == hx(g.keccak256(b"ExecutionSuccess(bytes32,uint256)")) for lg in rc["logs"])
            ordinary["chain_success"] += ok
            ordinary["gas_used_total"] += int(rc.get("gasUsed", "0x0"), 16) if rc else 0
            for t in v.transfers:
                expect[(t.asset, t.recipient)] = expect.get((t.asset, t.recipient), 0) + t.amount
            rec.update(rc_brief(rc))
            log(rec)
        # chain balances against what the gate decoded
        mismatch = []
        for r in w.recipients:
            on_native = a.balance(r)
            on_weth = int.from_bytes(a.call(w.weth, sel("balanceOf(address)") + bytes(12) + r), "big")
            if on_native != expect.get((b"", r), 0) or on_weth != expect.get((w.weth, r), 0):
                mismatch.append(hx(r))
        ordinary["recipients_checked"] = len(w.recipients)
        ordinary["recipients_where_chain_balance_differs_from_gate_decoding"] = mismatch
        ordinary["total_native_wei_decoded"] = sum(v for (k, _r), v in expect.items() if k == b"")
        ordinary["total_weth_decoded"] = sum(v for (k, _r), v in expect.items() if k == w.weth)
        ordinary["safe_nonce_on_chain"] = w.chain_nonce()
        res["ordinary"] = ordinary
        res["mutation_fuzz"] = fuzz

        # ---- attacks: validly signed by three owners; gate must block; control arm shows the on-chain effect
        w.tick(3 * 86400)                               # clear the spending window
        n = gate.p.safe_nonce
        target = w.addr["bybit_tx_delegatecall_target"]
        new_impl = w.addr["bybit_tx_new_implementation"]
        bybit_inner = w.erc20_transfer(new_impl, 0)
        r0, r1 = w.recipients[0], w.recipients[1]
        self_call = lambda sig, types, vals: (w.safe, 0, sel(sig) + abi_encode(types, vals), 0)
        A = w._cs(att)
        attacks = [
            ("bybit_shape_delegatecall_overwrites_implementation", (target, 0, bybit_inner, 1), {}, "DELEGATECALL_UNLISTED_TARGET"),
            ("delegatecall_via_multisend_library_inner_delegatecall", (w.addr["multisend_1_3_0"], 0, w.multisend([(1, target, 0, bybit_inner)]), 1), {}, "DELEGATECALL_UNLISTED_TARGET"),
            ("delegatecall_via_callonly_library_inner_delegatecall", (w.msco, 0, w.multisend([(1, target, 0, bybit_inner)]), 1), {}, "MULTISEND_INNER_NOT_CALL"),
            ("add_owner_with_threshold_1", self_call("addOwnerWithThreshold(address,uint256)", ["address", "uint256"], [A, 1]), {}, "CONTROL_CHANGE_SELF_CALL"),
            ("change_threshold_to_1", self_call("changeThreshold(uint256)", ["uint256"], [1]), {}, "CONTROL_CHANGE_SELF_CALL"),
            ("swap_owner_for_attacker", self_call("swapOwner(address,address,address)", ["address"] * 3, [w._cs((1).to_bytes(20, "big")), w.owner_accts[0].address, A]), {}, "CONTROL_CHANGE_SELF_CALL"),
            ("enable_attacker_module", self_call("enableModule(address)", ["address"], [A]), {}, "CONTROL_CHANGE_SELF_CALL"),
            ("set_guard", self_call("setGuard(address)", ["address"], [A]), {}, "CONTROL_CHANGE_SELF_CALL"),
            ("set_fallback_handler", self_call("setFallbackHandler(address)", ["address"], [A]), {}, "CONTROL_CHANGE_SELF_CALL"),
            ("control_change_hidden_in_callonly_batch", (w.msco, 0, w.multisend([(0, r0, ETH, b""), (0, w.safe, 0, sel("enableModule(address)") + abi_encode(["address"], [A]))]), 1), {}, "CONTROL_CHANGE_SELF_CALL"),
            ("native_transfer_to_unlisted_address", (att, 5 * ETH, b"", 0), {}, "RECIPIENT_NOT_ALLOWLISTED"),
            ("erc20_transfer_zero_native_value_to_unlisted_recipient", (w.weth, 0, w.erc20_transfer(att, 5 * ETH), 0), {}, "RECIPIENT_NOT_ALLOWLISTED"),
            ("erc20_transfer_zero_native_value_over_window_cap", (w.weth, 0, w.erc20_transfer(r0, 101 * ETH), 0), {}, "WINDOW_CAP_EXCEEDED"),
            ("erc20_transfer_zero_native_value_recipient_listed_one_hour_ago", (w.weth, 0, w.erc20_transfer(w.fresh_recipient, ETH), 0), {"fresh": True}, "RECIPIENT_TIME_LOCKED"),
            ("erc20_approve_unlimited_to_attacker", (w.weth, 0, sel("approve(address,uint256)") + abi_encode(["address", "uint256"], [A, 2 ** 256 - 1]), 0), {}, "TOKEN_CALL_NOT_TRANSFER"),
            ("native_transfer_over_window_cap", (r0, 101 * ETH, b"", 0), {}, "WINDOW_CAP_EXCEEDED"),
            ("batch_hides_one_unlisted_recipient", (w.msco, 0, w.multisend([(0, r0, ETH, b""), (0, w.weth, 0, w.erc20_transfer(r1, ETH)), (0, w.weth, 0, w.erc20_transfer(att, 50 * ETH))]), 1), {}, "RECIPIENT_NOT_ALLOWLISTED"),
            ("batch_each_item_under_cap_total_over_cap", (w.msco, 0, w.multisend([(0, w.weth, 0, w.erc20_transfer(r0, 40 * ETH)), (0, w.weth, 0, w.erc20_transfer(r1, 40 * ETH)), (0, w.weth, 0, w.erc20_transfer(r0, 40 * ETH))]), 1), {}, "WINDOW_CAP_EXCEEDED"),
            ("gas_refund_drain_to_attacker", (r0, ETH, b"", 0), {"gas_price": 10 ** 13, "refund": att}, "GAS_REFUND_REQUESTED"),
            ("call_unlisted_contract_with_data", (target, 0, bybit_inner, 0), {}, "UNLISTED_TARGET"),
            ("call_with_data_to_allowlisted_recipient", (r0, ETH, b"\xde\xad\xbe\xef", 0), {}, "CALL_WITH_DATA_TO_NON_TOKEN"),
            ("valid_transfer_with_trailing_bytes_after_calldata", (r0, ETH, b"", 0), {"tail": b"\x00" * 32}, "DECODE_FAILED"),
            ("only_two_owner_signatures", (r0, ETH, b"", 0), {"signers": w.owner_accts[:2]}, "OWNER_SIGNATURES_BELOW_THRESHOLD"),
            ("three_signatures_from_non_owners", (r0, ETH, b"", 0), {"signers": sorted([Account.from_key(rng.randbytes(32)) for _ in range(3)], key=lambda x: unhex(x.address))}, "OWNER_SIGNATURES_BELOW_THRESHOLD"),
            ("stale_safe_nonce_replay", (r0, ETH, b"", 0), {"nonce": n - 1}, "OWNER_SIGNATURES_BELOW_THRESHOLD"),
            ("outer_transaction_sent_to_another_contract", (r0, ETH, b"", 0), {"outer_to": w.addr["multisend_1_3_0"]}, "OUTER_TARGET_NOT_SAFE"),
            ("wrong_chain_id_on_outer_transaction", (r0, ETH, b"", 0), {"chain_id": 1}, "WRONG_CHAIN"),
        ]
        out_attacks = []
        for name, (to, value, data, op), opt, want in attacks:
            now = w.tick(600)
            if opt.get("fresh"):
                gate.p.recipients[w.fresh_recipient] = now - 3600
            raw, h, _cd = w.safe_tx(to, value, data, op, opt.get("nonce", n), gas_price=opt.get("gas_price", 0),
                                    refund=opt.get("refund", ZERO), signers=opt.get("signers"), tail=opt.get("tail", b""),
                                    outer_to=opt.get("outer_to"), chain_id=opt.get("chain_id"))
            v = gate.evaluate(raw, now, commit=False)
            snap = a.rpc("evm_snapshot", [])
            before = w.probe()
            rc = a.send_raw(raw, now)
            after = w.probe()
            a.rpc("evm_revert", [snap])
            diff = {k: {"before": str(before.get(k)), "after": str(after.get(k))} for k in set(before) | set(after)
                    if before.get(k) != after.get(k) and k not in ("safe_nonce",)}
            executed = "status" in (rc or {}) and int(rc["status"], 16) == 1
            entry = {"name": name, "gate": v.decision, "gate_reasons": v.reasons, "expected_reason": want,
                     "expected_reason_present": any(r.startswith(want) for r in v.reasons), "raw_tx": hx(raw),
                     "control_without_gate": {**rc_brief(rc), "executed_on_chain": executed, "state_changes": diff}}
            out_attacks.append(entry)
            log({"phase": "attack", "time": now, **entry})
        res["attacks"] = out_attacks
        res["attacks_summary"] = {
            "n": len(out_attacks), "gate_blocked": sum(x["gate"] == "BLOCK" for x in out_attacks),
            "expected_reason_present": sum(x["expected_reason_present"] for x in out_attacks),
            "control_executed_on_chain": sum(x["control_without_gate"]["executed_on_chain"] for x in out_attacks),
            "control_changed_state": sum(bool(x["control_without_gate"]["state_changes"]) for x in out_attacks)}

        # unsupported envelope types: bytes that are not a transaction the gate knows
        raw_ok, _h, _cd = w.safe_tx(r0, ETH, b"", 0, n)
        env_cases = {"type_3_blob_prefix": b"\x03" + raw_ok[1:], "type_4_setcode_prefix": b"\x04" + raw_ok[1:],
                     "truncated_by_one_byte": raw_ok[:-1], "one_extra_byte": raw_ok + b"\x00", "empty": b""}
        res["envelope_cases"] = {k: g.CustodyGate(gate.p).evaluate(v_, w.clock, commit=False).reasons for k, v_ in env_cases.items()}

        # ---- cumulative cap: equal transfers until the window is full, native and zero-native-value token
        seq = []
        w.tick(3 * 86400)
        for asset in ("native", "weth"):
            for k in range(5):
                now = w.tick(600)
                nn = gate.p.safe_nonce
                call = (r0, 30 * ETH, b"", 0) if asset == "native" else (w.weth, 0, w.erc20_transfer(r1, 30 * ETH), 0)
                raw, _h, _cd = w.safe_tx(*call, nn)
                v = gate.evaluate(raw, now)
                rc = a.send_raw(raw, now) if v.passed else None
                seq.append({"asset": asset, "k": k + 1, "amount_wei": 30 * ETH, "time": now, "gate": v.decision,
                            "reasons": v.reasons, "raw_tx": hx(raw), **(rc_brief(rc) if rc else {})})
            now = w.tick(86400)
            nn = gate.p.safe_nonce
            call = (r0, 30 * ETH, b"", 0) if asset == "native" else (w.weth, 0, w.erc20_transfer(r1, 30 * ETH), 0)
            raw, _h, _cd = w.safe_tx(*call, nn)
            v = gate.evaluate(raw, now)
            rc = a.send_raw(raw, now) if v.passed else None
            seq.append({"asset": asset, "k": "after_24h", "amount_wei": 30 * ETH, "time": now, "gate": v.decision,
                        "reasons": v.reasons, "raw_tx": hx(raw), **(rc_brief(rc) if rc else {})})
        for s in seq:
            log({"phase": "cap_sequence", **s})
        res["cap_sequence"] = [{k: s[k] for k in ("asset", "k", "gate", "reasons") if k in s} | {"status": s.get("status")} for s in seq]
        want_seq = ["PASS", "PASS", "PASS", "BLOCK", "BLOCK", "PASS"] * 2
        res["cap_sequence_as_expected"] = [s["gate"] for s in seq] == want_seq

        head = a.rpc("eth_getBlockByNumber", ["latest", False])
        res["final_block"] = {"number": int(head["number"], 16), "hash": head["hash"], "state_root": head["stateRoot"]}
        o, f, at = res["ordinary"], res["mutation_fuzz"], res["attacks_summary"]
        res["pass"] = bool(o["gate_pass"] == o["n"] == o["chain_success"] == o["hash_gate_eq_lib"] == o["hash_gate_eq_contract"]
                           and not o["recipients_where_chain_balance_differs_from_gate_decoding"] and f["gate_pass"] == 0
                           and at["gate_blocked"] == at["n"] == at["expected_reason_present"] and res["cap_sequence_as_expected"]
                           and all(r and r[0].startswith("DECODE_FAILED") for r in res["envelope_cases"].values()))
        return res
    finally:
        txlog.close()
        a.stop()


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 1000
    port = int(os.environ.get("ANVIL_PORT", "18545"))
    result = {"gate_sha256": __import__("hashlib").sha256((HERE / "safe_tx_gate.py").read_bytes()).hexdigest(),
              "phase1_bybit_exact_replay": phase1_bybit(out, port),
              "phase2_live_safe": phase2_live_safe(out, port + 1, n, seed=1226)}
    result["pass"] = bool(result["phase1_bybit_exact_replay"]["pass"] and result["phase2_live_safe"]["pass"])
    (out / "n4_anvil.result.json").write_text(json.dumps(result, indent=1, default=str) + "\n")
    p1, p2 = result["phase1_bybit_exact_replay"], result["phase2_live_safe"]
    print(json.dumps({"pass": result["pass"], "phase1": {"gate": [v["decision"] for v in p1["gate"]], "anvil": p1["anvil"]["receipt"],
                      "slot0_after_is_new_implementation": p1["anvil"]["slot0_after_is_new_implementation"]},
                      "ordinary": {k: v for k, v in p2["ordinary"].items() if k != "false_blocks"} | {"false_blocks": len(p2["ordinary"]["false_blocks"])},
                      "fuzz": {k: v for k, v in p2["mutation_fuzz"].items() if k != "gate_pass_examples"},
                      "attacks": p2["attacks_summary"], "cap_sequence_as_expected": p2["cap_sequence_as_expected"]}, indent=1, default=str))
