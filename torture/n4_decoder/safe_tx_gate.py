#!/usr/bin/env python3
"""Standalone raw-transaction custody gate for a Safe (Gnosis Safe) account. Standard library only.

Input is the signed raw Ethereum transaction bytes. Nothing a wallet interface displays is read to reach the
verdict. The gate decodes RLP, the Safe `execTransaction` ABI and MultiSend batches itself, recomputes the
EIP-712 SafeTx hash, recovers the owner signatures, and applies a fixed policy:

  - the outer transaction must call `execTransaction` on the configured Safe, on the configured chain
  - DELEGATECALL is refused, except to a listed MultiSendCallOnly library whose every inner item is a CALL
  - calls to the Safe itself (owner, threshold, module, guard, fallback, implementation changes) are refused
  - native transfers and ERC-20 `transfer` must go to a recipient that has been on the allowlist for at least
    the time lock, and fit a per-asset cap summed over a sliding window
  - every other call (approvals, unknown selectors, unlisted targets) is refused
  - gas refunds to a receiver are refused
  - anything that does not decode exactly (length, offsets, padding, unknown transaction type) is refused

The verdict is PASS or BLOCK with reason codes. A PASS commits the amounts to the window state.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# ---------------------------------------------------------------- Keccak-256 (original padding, as Ethereum uses)

_RC = [0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000, 0x000000000000808B,
       0x0000000080000001, 0x8000000080008081, 0x8000000000008009, 0x000000000000008A, 0x0000000000000088,
       0x0000000080008009, 0x000000008000000A, 0x000000008000808B, 0x800000000000008B, 0x8000000000008089,
       0x8000000000008003, 0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
       0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008]
_ROT = [[0, 36, 3, 41, 18], [1, 44, 10, 45, 2], [62, 6, 43, 15, 61], [28, 55, 25, 21, 56], [27, 20, 39, 8, 14]]
_M64 = (1 << 64) - 1


def _keccak_f(a):
    for rc in _RC:
        c = [a[x][0] ^ a[x][1] ^ a[x][2] ^ a[x][3] ^ a[x][4] for x in range(5)]
        d = [c[(x - 1) % 5] ^ (((c[(x + 1) % 5] << 1) | (c[(x + 1) % 5] >> 63)) & _M64) for x in range(5)]
        a = [[a[x][y] ^ d[x] for y in range(5)] for x in range(5)]
        b = [[0] * 5 for _ in range(5)]
        for x in range(5):
            for y in range(5):
                r = _ROT[x][y]
                v = a[x][y]
                b[y][(2 * x + 3 * y) % 5] = ((v << r) | (v >> (64 - r))) & _M64 if r else v
        a = [[b[x][y] ^ ((~b[(x + 1) % 5][y]) & b[(x + 2) % 5][y]) for y in range(5)] for x in range(5)]
        a[0][0] ^= rc
    return a


def keccak256(data: bytes) -> bytes:
    rate = 136
    p = bytearray(data)
    p.append(0x01)
    while len(p) % rate:
        p.append(0)
    p[-1] |= 0x80
    a = [[0] * 5 for _ in range(5)]
    for off in range(0, len(p), rate):
        for i in range(rate // 8):
            a[i % 5][i // 5] ^= int.from_bytes(p[off + 8 * i: off + 8 * i + 8], "little")
        a = _keccak_f(a)
    return b"".join(a[i % 5][i // 5].to_bytes(8, "little") for i in range(4))


# ---------------------------------------------------------------- secp256k1 public-key recovery

_P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_G = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
      0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)


def _add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2:
        if (y1 + y2) % _P == 0:
            return None
        lam = 3 * x1 * x1 * pow(2 * y1, -1, _P) % _P
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, _P) % _P
    x3 = (lam * lam - x1 - x2) % _P
    return x3, (lam * (x1 - x3) - y1) % _P


def _mul(k, pt):
    r = None
    while k:
        if k & 1:
            r = _add(r, pt)
        pt = _add(pt, pt)
        k >>= 1
    return r


def ecrecover_address(msg_hash: bytes, v: int, r: int, s: int) -> Optional[bytes]:
    """Address that signed msg_hash, or None. v is the recovery id 0 or 1. High-s is rejected."""
    if v not in (0, 1) or not (0 < r < _N) or not (0 < s <= _N // 2):
        return None
    y2 = (pow(r, 3, _P) + 7) % _P
    y = pow(y2, (_P + 1) // 4, _P)
    if y * y % _P != y2:
        return None
    if y & 1 != v:
        y = _P - y
    z = int.from_bytes(msg_hash, "big")
    rinv = pow(r, -1, _N)
    q = _add(_mul(s * rinv % _N, (r, y)), _mul((-z * rinv) % _N, _G))
    if q is None:
        return None
    return keccak256(q[0].to_bytes(32, "big") + q[1].to_bytes(32, "big"))[12:]


# ---------------------------------------------------------------- RLP

class DecodeError(Exception):
    pass


def _rlp_item(b: bytes, pos: int):
    if pos >= len(b):
        raise DecodeError("rlp: out of bounds")
    p = b[pos]
    if p < 0x80:
        return b[pos:pos + 1], pos + 1
    if p < 0xB8:
        n = p - 0x80
        s = b[pos + 1:pos + 1 + n]
        if len(s) != n or (n == 1 and s[0] < 0x80):
            raise DecodeError("rlp: bad short string")
        return s, pos + 1 + n
    if p < 0xC0:
        ll = p - 0xB7
        lb = b[pos + 1:pos + 1 + ll]
        if len(lb) != ll or lb[0] == 0:
            raise DecodeError("rlp: bad long string length")
        n = int.from_bytes(lb, "big")
        if n < 56:
            raise DecodeError("rlp: non-canonical long string")
        s = b[pos + 1 + ll:pos + 1 + ll + n]
        if len(s) != n:
            raise DecodeError("rlp: truncated string")
        return s, pos + 1 + ll + n
    if p < 0xF8:
        n = p - 0xC0
        start = pos + 1
    else:
        ll = p - 0xF7
        lb = b[pos + 1:pos + 1 + ll]
        if len(lb) != ll or lb[0] == 0:
            raise DecodeError("rlp: bad list length")
        n = int.from_bytes(lb, "big")
        if n < 56:
            raise DecodeError("rlp: non-canonical long list")
        start = pos + 1 + ll
    end = start + n
    if end > len(b):
        raise DecodeError("rlp: truncated list")
    out, q = [], start
    while q < end:
        it, q = _rlp_item(b, q)
        out.append(it)
    if q != end:
        raise DecodeError("rlp: list overrun")
    return out, end


def rlp_decode(b: bytes):
    it, end = _rlp_item(b, 0)
    if end != len(b):
        raise DecodeError("rlp: trailing bytes")
    return it


def _rlp_enc_len(n: int, base: int) -> bytes:
    if n < 56:
        return bytes([base + n])
    lb = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([base + 55 + len(lb)]) + lb


def rlp_encode(x) -> bytes:
    if isinstance(x, (bytes, bytearray)):
        x = bytes(x)
        if len(x) == 1 and x[0] < 0x80:
            return x
        return _rlp_enc_len(len(x), 0x80) + x
    body = b"".join(rlp_encode(i) for i in x)
    return _rlp_enc_len(len(body), 0xC0) + body


def _uint(b, what: str) -> int:
    if not isinstance(b, bytes) or (len(b) > 0 and b[0] == 0) or len(b) > 32:
        raise DecodeError(f"rlp: bad integer {what}")
    return int.from_bytes(b, "big")


# ---------------------------------------------------------------- transaction envelope

@dataclass
class OuterTx:
    tx_type: int
    chain_id: Optional[int]
    nonce: int
    gas_limit: int
    to: Optional[bytes]
    value: int
    data: bytes
    sender: bytes
    tx_hash: bytes


def decode_raw_tx(raw: bytes) -> OuterTx:
    """Legacy, EIP-2930 and EIP-1559 transactions. Every other type raises DecodeError."""
    if not raw:
        raise DecodeError("empty transaction")
    if raw[0] >= 0xC0:
        f = rlp_decode(raw)
        if not isinstance(f, list) or len(f) != 9 or any(isinstance(i, list) for i in f):
            raise DecodeError("legacy: expected 9 fields")
        nonce, _gp, gas = _uint(f[0], "nonce"), _uint(f[1], "gasPrice"), _uint(f[2], "gas")
        to, value, data = f[3], _uint(f[4], "value"), f[5]
        v, r, s = _uint(f[6], "v"), _uint(f[7], "r"), _uint(f[8], "s")
        if v in (27, 28):
            chain_id, rec = None, v - 27
            sighash = keccak256(rlp_encode(f[:6]))
        elif v >= 35:
            chain_id, rec = (v - 35) // 2, (v - 35) % 2
            cid = chain_id.to_bytes((chain_id.bit_length() + 7) // 8, "big")
            sighash = keccak256(rlp_encode(f[:6] + [cid, b"", b""]))
        else:
            raise DecodeError("legacy: bad v")
        tx_type = 0
    elif raw[0] in (1, 2):
        tx_type = raw[0]
        f = rlp_decode(raw[1:])
        want = 11 if tx_type == 1 else 12
        if not isinstance(f, list) or len(f) != want:
            raise DecodeError("typed: wrong field count")
        k = 0 if tx_type == 1 else 1
        if any(isinstance(f[i], list) for i in range(want) if i != 7 + k):
            raise DecodeError("typed: unexpected list")
        chain_id, nonce = _uint(f[0], "chainId"), _uint(f[1], "nonce")
        gas = _uint(f[3 + k], "gas")
        to, value, data, access = f[4 + k], _uint(f[5 + k], "value"), f[6 + k], f[7 + k]
        if not isinstance(access, list):
            raise DecodeError("typed: access list")
        rec, r, s = _uint(f[8 + k], "yParity"), _uint(f[9 + k], "r"), _uint(f[10 + k], "s")
        sighash = keccak256(bytes([tx_type]) + rlp_encode(f[:8 + k]))
    else:
        raise DecodeError(f"unsupported transaction type 0x{raw[0]:02x}")
    if len(to) not in (0, 20):
        raise DecodeError("bad to length")
    sender = ecrecover_address(sighash, rec, r, s)
    if sender is None:
        raise DecodeError("outer signature does not recover")
    return OuterTx(tx_type, chain_id, nonce, gas, to or None, value, data, sender, keccak256(raw))


# ---------------------------------------------------------------- Safe execTransaction ABI

SEL_EXEC = bytes.fromhex("6a761202")        # execTransaction(address,uint256,bytes,uint8,uint256,uint256,uint256,address,address,bytes)
SEL_MULTISEND = bytes.fromhex("8d80ff0a")   # multiSend(bytes)
SEL_ERC20_TRANSFER = bytes.fromhex("a9059cbb")

SAFE_TX_TYPEHASH = keccak256(b"SafeTx(address to,uint256 value,bytes data,uint8 operation,uint256 safeTxGas,"
                             b"uint256 baseGas,uint256 gasPrice,address gasToken,address refundReceiver,uint256 nonce)")
DOMAIN_TYPEHASH_CHAIN = keccak256(b"EIP712Domain(uint256 chainId,address verifyingContract)")   # Safe 1.3.0 and later
DOMAIN_TYPEHASH_LEGACY = keccak256(b"EIP712Domain(address verifyingContract)")                  # Safe 1.0.0 to 1.2.0


@dataclass
class SafeTx:
    to: bytes
    value: int
    data: bytes
    operation: int
    safe_tx_gas: int
    base_gas: int
    gas_price: int
    gas_token: bytes
    refund_receiver: bytes
    signatures: bytes


def _word(b: bytes, i: int) -> bytes:
    w = b[32 * i:32 * i + 32]
    if len(w) != 32:
        raise DecodeError("abi: truncated head")
    return w


def _addr(w: bytes) -> bytes:
    if w[:12] != bytes(12):
        raise DecodeError("abi: dirty address word")
    return w[12:]


def _dyn(body: bytes, off_word: bytes, expect_off: int) -> Tuple[bytes, int]:
    off = int.from_bytes(off_word, "big")
    if off != expect_off:
        raise DecodeError("abi: non-canonical offset")
    if off + 32 > len(body):
        raise DecodeError("abi: offset out of bounds")
    n = int.from_bytes(body[off:off + 32], "big")
    padded = (n + 31) // 32 * 32
    end = off + 32 + padded
    if end > len(body):
        raise DecodeError("abi: dynamic field truncated")
    if body[off + 32 + n:end] != bytes(padded - n):
        raise DecodeError("abi: non-zero padding")
    return body[off + 32:off + 32 + n], end


def decode_exec_transaction(calldata: bytes) -> SafeTx:
    """Strict: canonical offsets, zero padding, exact length. Anything else raises DecodeError."""
    if calldata[:4] != SEL_EXEC:
        raise DecodeError("not execTransaction")
    body = calldata[4:]
    w = [_word(body, i) for i in range(10)]
    data, end1 = _dyn(body, w[2], 320)
    sigs, end2 = _dyn(body, w[9], end1)
    if end2 != len(body):
        raise DecodeError("abi: trailing bytes")
    op = int.from_bytes(w[3], "big")
    if op not in (0, 1):
        raise DecodeError("abi: operation not 0 or 1")
    return SafeTx(_addr(w[0]), int.from_bytes(w[1], "big"), data, op, int.from_bytes(w[4], "big"),
                  int.from_bytes(w[5], "big"), int.from_bytes(w[6], "big"), _addr(w[7]), _addr(w[8]), sigs)


def safe_tx_hash(stx: SafeTx, safe: bytes, chain_id: Optional[int], nonce: int) -> bytes:
    """EIP-712 hash the Safe owners sign. chain_id=None gives the Safe 1.0-1.2 domain."""
    u = lambda n: n.to_bytes(32, "big")
    a = lambda x: bytes(12) + x
    struct = keccak256(SAFE_TX_TYPEHASH + a(stx.to) + u(stx.value) + keccak256(stx.data) + u(stx.operation)
                       + u(stx.safe_tx_gas) + u(stx.base_gas) + u(stx.gas_price) + a(stx.gas_token)
                       + a(stx.refund_receiver) + u(nonce))
    if chain_id is None:
        domain = keccak256(DOMAIN_TYPEHASH_LEGACY + a(safe))
    else:
        domain = keccak256(DOMAIN_TYPEHASH_CHAIN + u(chain_id) + a(safe))
    return keccak256(b"\x19\x01" + domain + struct)


def decode_multisend(data: bytes) -> List[Tuple[int, bytes, int, bytes]]:
    """multiSend(bytes) payload -> [(operation, to, value, data)]. Strict."""
    if data[:4] != SEL_MULTISEND:
        raise DecodeError("multisend: wrong selector")
    body = data[4:]
    blob, end = _dyn(body, _word(body, 0), 32)
    if end != len(body):
        raise DecodeError("multisend: trailing bytes")
    out, p = [], 0
    while p < len(blob):
        if p + 85 > len(blob):
            raise DecodeError("multisend: truncated item")
        op = blob[p]
        to = blob[p + 1:p + 21]
        value = int.from_bytes(blob[p + 21:p + 53], "big")
        n = int.from_bytes(blob[p + 53:p + 85], "big")
        d = blob[p + 85:p + 85 + n]
        if len(d) != n:
            raise DecodeError("multisend: truncated data")
        out.append((op, to, value, d))
        p += 85 + n
    if not out:
        raise DecodeError("multisend: empty batch")
    return out


def recover_owner_signatures(sigs: bytes, h: bytes, executor: bytes) -> List[Tuple[str, Optional[bytes]]]:
    """Each 65-byte slot -> (kind, signer). signer is None when the slot does not prove an owner approval.

    Only canonical forms count: an approved-hash slot (v=1) must be the 20-byte owner left-padded with zeros, a
    zero s, and the owner must be the transaction sender; the Safe contract ignores those spare bytes, so a
    non-canonical slot would be the same approval under different bytes. Contract signatures (v=0) cannot be
    checked offline and never count.
    """
    out = []
    for i in range(len(sigs) // 65):
        r = int.from_bytes(sigs[65 * i:65 * i + 32], "big")
        s = int.from_bytes(sigs[65 * i + 32:65 * i + 64], "big")
        v = sigs[65 * i + 64]
        if v in (27, 28):
            out.append(("ecdsa", ecrecover_address(h, v - 27, r, s)))
        elif v in (31, 32):
            hh = keccak256(b"\x19Ethereum Signed Message:\n32" + h)
            out.append(("eth_sign", ecrecover_address(hh, v - 31, r, s)))
        elif v == 1:
            owner = r.to_bytes(32, "big")[12:]
            canonical = r >> 160 == 0 and s == 0
            out.append(("approved_hash" if canonical else "approved_hash_noncanonical",
                        owner if canonical and owner == executor else None))
        elif v == 0:
            out.append(("contract", None))
            break                                   # what follows may be dynamic signature data
        else:
            out.append(("unknown", None))
    return out


def owner_approvals_ok(sigs: bytes, h: bytes, executor: bytes, owners: List[bytes], threshold: int) -> bool:
    """The Safe's own rule, without its slack: exactly `threshold` slots and nothing after them, every slot a
    distinct owner, in strictly ascending address order."""
    if threshold < 1 or len(sigs) != 65 * threshold:
        return False
    signers = [a for (_k, a) in recover_owner_signatures(sigs, h, executor)]
    if len(signers) != threshold or any(a is None or a not in owners for a in signers):
        return False
    return all(x < y for x, y in zip(signers, signers[1:]))


# ---------------------------------------------------------------- policy and verdict

# Selectors on the Safe itself that change who controls it. A call from the Safe to itself is refused whatever
# the selector; this table only names the reason.
CONTROL_SELECTORS = {
    "0d582f13": "addOwnerWithThreshold", "f8dc5dd9": "removeOwner", "e318b52b": "swapOwner",
    "694e80c3": "changeThreshold", "610b5925": "enableModule", "e009cfde": "disableModule",
    "e19a9dd9": "setGuard", "f08a0323": "setFallbackHandler", "7de7edef": "changeMasterCopy",
    "e068df37": "setModuleGuard",
}


@dataclass
class Policy:
    chain_id: int
    safe: bytes
    owners: List[bytes]
    threshold: int
    multisend_call_only: List[bytes]              # libraries a DELEGATECALL may target
    recipients: Dict[bytes, int]                  # allowlisted recipient -> unix time it was added
    tokens: Dict[bytes, int]                      # ERC-20 contract -> window cap in token base units
    native_cap_wei: int
    window_s: int = 86400
    time_lock_s: int = 86400
    safe_nonce: Optional[int] = None              # expected Safe nonce; None skips the signature check
    legacy_domain: bool = False                   # Safe 1.0-1.2: EIP-712 domain without chainId
    allow_value_field_on_delegatecall: bool = False   # the field has no effect in a DELEGATECALL; refused unless set
    require_signatures: bool = True


@dataclass
class Transfer:
    asset: bytes          # b"" for the native coin, else the token contract
    recipient: bytes
    amount: int


@dataclass
class Verdict:
    decision: str                                  # "PASS" or "BLOCK"
    reasons: List[str] = field(default_factory=list)
    transfers: List[Transfer] = field(default_factory=list)
    safe_tx_hash: Optional[bytes] = None
    operation: Optional[int] = None
    target: Optional[bytes] = None
    kind: str = ""

    @property
    def passed(self) -> bool:
        return self.decision == "PASS"


class CustodyGate:
    def __init__(self, policy: Policy):
        self.p = policy
        self.spent: List[Tuple[int, bytes, int]] = []          # (time, asset, amount) of passed transfers

    def _window_sum(self, asset: bytes, now: int) -> int:
        return sum(a for (t, s, a) in self.spent if s == asset and t > now - self.p.window_s)

    def _classify_call(self, to: bytes, value: int, data: bytes, reasons: List[str], transfers: List[Transfer]):
        p = self.p
        if to == p.safe:
            name = CONTROL_SELECTORS.get(data[:4].hex(), "unknown")
            reasons.append(f"CONTROL_CHANGE_SELF_CALL:{name}")
            return
        if to in p.tokens:
            if value != 0:
                reasons.append("TOKEN_CALL_WITH_NATIVE_VALUE")
            if data[:4] != SEL_ERC20_TRANSFER:
                reasons.append(f"TOKEN_CALL_NOT_TRANSFER:{data[:4].hex()}")
                return
            if len(data) != 68 or data[4:16] != bytes(12):
                reasons.append("TOKEN_TRANSFER_MALFORMED")
                return
            transfers.append(Transfer(to, data[16:36], int.from_bytes(data[36:68], "big")))
            return
        if data:
            reasons.append("CALL_WITH_DATA_TO_NON_TOKEN" if to in p.recipients else "UNLISTED_TARGET")
            return
        transfers.append(Transfer(b"", to, value))

    def evaluate(self, raw_tx: bytes, now: int, commit: bool = True) -> Verdict:
        p = self.p
        try:
            outer = decode_raw_tx(raw_tx)
            if outer.chain_id != p.chain_id:
                return Verdict("BLOCK", ["WRONG_CHAIN"])
            if outer.to != p.safe:
                return Verdict("BLOCK", ["OUTER_TARGET_NOT_SAFE"])
            if outer.value != 0:
                return Verdict("BLOCK", ["OUTER_VALUE_NONZERO"])
            stx = decode_exec_transaction(outer.data)
        except DecodeError as e:
            return Verdict("BLOCK", [f"DECODE_FAILED:{e}"])
        reasons: List[str] = []
        transfers: List[Transfer] = []
        v = Verdict("BLOCK", reasons, transfers, None, stx.operation, stx.to)

        if stx.gas_price != 0 or stx.gas_token != bytes(20) or stx.refund_receiver != bytes(20):
            reasons.append("GAS_REFUND_REQUESTED")

        if stx.operation == 1:
            if stx.to not in p.multisend_call_only:
                reasons.append("DELEGATECALL_UNLISTED_TARGET")
                v.kind = "delegatecall"
            elif stx.value != 0 and not p.allow_value_field_on_delegatecall:
                reasons.append("DELEGATECALL_WITH_VALUE")
            else:
                v.kind = "multisend"
                try:
                    items = decode_multisend(stx.data)
                except DecodeError as e:
                    reasons.append(f"DECODE_FAILED:{e}")
                    items = []
                for (op, to, value, data) in items:
                    if op != 0:
                        reasons.append("MULTISEND_INNER_NOT_CALL")
                    else:
                        self._classify_call(to, value, data, reasons, transfers)
        else:
            v.kind = "call"
            self._classify_call(stx.to, stx.value, stx.data, reasons, transfers)

        if not reasons and not transfers:
            reasons.append("NO_EFFECT_RECOGNISED")

        totals: Dict[bytes, int] = {}
        for t in transfers:
            added = p.recipients.get(t.recipient)
            if added is None:
                reasons.append("RECIPIENT_NOT_ALLOWLISTED")
            elif now - added < p.time_lock_s:
                reasons.append("RECIPIENT_TIME_LOCKED")
            totals[t.asset] = totals.get(t.asset, 0) + t.amount
        for asset, amount in totals.items():
            cap = p.native_cap_wei if asset == b"" else p.tokens[asset]
            if self._window_sum(asset, now) + amount > cap:
                reasons.append("WINDOW_CAP_EXCEEDED:" + ("native" if asset == b"" else asset.hex()))

        if p.safe_nonce is not None:
            h = safe_tx_hash(stx, p.safe, None if p.legacy_domain else p.chain_id, p.safe_nonce)
            v.safe_tx_hash = h
            if p.require_signatures:
                if not owner_approvals_ok(stx.signatures, h, outer.sender, p.owners, p.threshold):
                    reasons.append("OWNER_SIGNATURES_BELOW_THRESHOLD")

        if reasons:
            return v
        v.decision = "PASS"
        if commit:
            for t in transfers:
                self.spent.append((now, t.asset, t.amount))
            if p.safe_nonce is not None:
                p.safe_nonce += 1
        return v
