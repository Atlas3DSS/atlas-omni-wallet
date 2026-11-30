#!/usr/bin/env python3
"""Cross-check the gate's own Keccak-256 and secp256k1 recovery against pycryptodome and libsecp256k1."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_tx_gate as g
from Crypto.Hash import keccak
from coincurve import PrivateKey


def main(n=200):
    for size in (0, 1, 55, 135, 136, 137, 272, 1000):
        d = os.urandom(size)
        assert g.keccak256(d) == keccak.new(digest_bits=256, data=d).digest(), size
    for _ in range(n):
        k = PrivateKey()
        h = os.urandom(32)
        sig = k.sign_recoverable(h, hasher=None)
        r, s, v = int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:64], "big"), sig[64]
        addr = keccak.new(digest_bits=256, data=k.public_key.format(False)[1:]).digest()[12:]
        assert g.ecrecover_address(h, v, r, s) == addr
    print(f"keccak256: 8 sizes match pycryptodome; ecrecover: {n}/{n} match libsecp256k1")


if __name__ == "__main__":
    main()
