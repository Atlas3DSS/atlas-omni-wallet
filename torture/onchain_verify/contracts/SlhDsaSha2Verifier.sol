// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

/// @title SLH-DSA-SHA2-128s and SLH-DSA-SHA2-128f signature verification (NIST FIPS 205).
/// @notice `verifyInternal` is slh_verify_internal (Algorithm 20). `verifyPure` is slh_verify (Algorithm 24):
///         the message is prefixed with 0x00 || len(ctx) || ctx. `verify128s` / `verify128f` are the pure
///         interface with an empty context. The pre-hash interface (HashSLH-DSA) is not implemented.
///         A public key is 32 bytes: PK.seed[16] || PK.root[16]. It does not name its parameter set, so the
///         caller must fix which set a key belongs to.
contract SlhDsaSha2Verifier {
    uint8 public constant SHA2_128S = 0;
    uint8 public constant SHA2_128F = 1;

    uint256 private constant HIGH16 = 0xffffffffffffffffffffffffffffffff00000000000000000000000000000000;
    uint256 private constant LOW16 = 0xffffffffffffffffffffffffffffffff;

    function verify128s(bytes32 pk, bytes calldata message, bytes calldata sig) external view returns (bool) {
        return _verify(SHA2_128S, pk, true, message[0:0], message, sig);
    }

    function verify128f(bytes32 pk, bytes calldata message, bytes calldata sig) external view returns (bool) {
        return _verify(SHA2_128F, pk, true, message[0:0], message, sig);
    }

    function verifyPure(uint8 paramSet, bytes32 pk, bytes calldata ctx, bytes calldata message, bytes calldata sig)
        external
        view
        returns (bool)
    {
        if (ctx.length > 255) return false;
        return _verify(paramSet, pk, true, ctx, message, sig);
    }

    function verifyInternal(uint8 paramSet, bytes32 pk, bytes calldata mPrime, bytes calldata sig)
        external
        view
        returns (bool)
    {
        return _verify(paramSet, pk, false, mPrime[0:0], mPrime, sig);
    }

    function _verify(
        uint8 paramSet,
        bytes32 pk,
        bool pureMode,
        bytes calldata ctx,
        bytes calldata message,
        bytes calldata sig
    ) private view returns (bool ok) {
        // n = 16, lg_w = 4, len = 35 for both sets. hp = h', the height of one XMSS tree.
        uint256 hp;
        uint256 d;
        uint256 a;
        uint256 k;
        if (paramSet == SHA2_128S) {
            (hp, d, a, k) = (9, 7, 12, 14);
        } else if (paramSet == SHA2_128F) {
            (hp, d, a, k) = (3, 22, 6, 33);
        } else {
            return false;
        }
        if (sig.length != (1 + k * (a + 1) + hp * d + d * 35) * 16) return false;

        assembly ("memory-safe") {
            function sha(p, len, out) {
                if iszero(staticcall(gas(), 2, p, len, out, 32)) { revert(0, 0) }
            }
            // 22-byte compressed address, left-aligned in a word:
            // layer[1] || tree[8] || type[1] || keypair[4] || chain or height[4] || hash or index[4]
            function adrs(layer, tree, typ, kp, w2, w3) -> w {
                w := or(
                    or(or(shl(248, layer), shl(184, tree)), or(shl(176, typ), shl(144, kp))),
                    or(shl(112, w2), shl(80, w3))
                )
            }

            // Hash inputs are PK.seed[16] || zero[48] || ADRS[22] || data, so data starts at offset 86.
            let buf := mload(0x40)          // F and H input
            let tbuf := add(buf, 160)       // T_l input: up to 35 * 16 bytes of data
            let gbuf := add(tbuf, 704)      // MGF1 seed: R || PK.seed || inner digest || counter
            let dbuf := add(gbuf, 96)       // message digest, 64 bytes
            let mbuf := add(dbuf, 96)       // R || PK.seed || PK.root || M'
            let seed := and(pk, HIGH16)
            mstore(buf, seed)
            mstore(add(buf, 32), 0)
            mstore(tbuf, seed)
            mstore(add(tbuf, 32), 0)

            // H_msg = MGF1-SHA-256(R || PK.seed || SHA-256(R || PK.seed || PK.root || M'), m)
            calldatacopy(mbuf, sig.offset, 16)
            mstore(add(mbuf, 16), pk)
            let p := add(mbuf, 48)
            if pureMode {
                mstore8(p, 0)
                mstore8(add(p, 1), ctx.length)
                calldatacopy(add(p, 2), ctx.offset, ctx.length)
                p := add(p, add(2, ctx.length))
            }
            calldatacopy(p, message.offset, message.length)
            p := add(p, message.length)
            calldatacopy(gbuf, sig.offset, 16)
            mstore(add(gbuf, 16), seed)
            sha(mbuf, sub(p, mbuf), add(gbuf, 32))
            mstore(add(gbuf, 64), 0)
            sha(gbuf, 68, dbuf)
            mstore8(add(gbuf, 67), 1)
            sha(gbuf, 68, add(dbuf, 32))

            // digest = md[ceil(k*a/8)] || tree index[ceil((h-h')/8)] || leaf index[ceil(h'/8)]
            let D := mload(dbuf)
            let tree
            let leaf
            {
                let mdLen := shr(3, add(mul(k, a), 7))
                let treeBits := mul(hp, sub(d, 1))
                let treeLen := shr(3, add(treeBits, 7))
                let leafLen := shr(3, add(hp, 7))
                tree := and(shr(sub(256, shl(3, treeLen)), mload(add(dbuf, mdLen))), sub(shl(treeBits, 1), 1))
                leaf :=
                    and(
                        shr(sub(256, shl(3, leafLen)), mload(add(dbuf, add(mdLen, treeLen)))),
                        sub(shl(hp, 1), 1)
                    )
            }
            let sp := add(sig.offset, 16)
            let node

            // FORS public key from signature (Algorithm 17)
            mstore(add(tbuf, 64), adrs(0, tree, 4, leaf, 0, 0))
            {
                let base := adrs(0, tree, 3, leaf, 0, 0)
                let amask := sub(shl(a, 1), 1)
                for { let i := 0 } lt(i, k) { i := add(i, 1) } {
                    let idx := and(shr(sub(256, mul(a, add(i, 1))), D), amask)
                    let tidx := add(shl(a, i), idx)
                    mstore(add(buf, 64), or(base, shl(80, tidx)))
                    calldatacopy(add(buf, 86), sp, 16)
                    sp := add(sp, 16)
                    sha(buf, 102, 0)
                    node := mload(0)
                    for { let j := 0 } lt(j, a) { j := add(j, 1) } {
                        tidx := shr(1, tidx)
                        mstore(add(buf, 64), or(base, or(shl(112, add(j, 1)), shl(80, tidx))))
                        switch and(shr(j, idx), 1)
                        case 0 {
                            mstore(add(buf, 86), node)
                            calldatacopy(add(buf, 102), sp, 16)
                        }
                        default {
                            calldatacopy(add(buf, 86), sp, 16)
                            mstore(add(buf, 102), node)
                        }
                        sp := add(sp, 16)
                        sha(buf, 118, 0)
                        node := mload(0)
                    }
                    mstore(add(add(tbuf, 86), shl(4, i)), node)
                }
                sha(tbuf, add(86, shl(4, k)), 0)
                node := mload(0)
            }

            // Hypertree (Algorithm 13): d layers of WOTS+ public key from signature, then the XMSS path
            for { let layer := 0 } lt(layer, d) { layer := add(layer, 1) } {
                mstore(add(tbuf, 64), adrs(layer, tree, 1, leaf, 0, 0))
                let base := adrs(layer, tree, 0, leaf, 0, 0)
                let csum := 0
                for { let i := 0 } lt(i, 35) { i := add(i, 1) } {
                    let dig
                    switch lt(i, 32)
                    case 1 {
                        dig := and(shr(sub(252, shl(2, i)), node), 15)
                        csum := add(csum, sub(15, dig))
                    }
                    default { dig := and(shr(shl(2, sub(34, i)), csum), 15) }
                    mstore(add(buf, 64), or(base, shl(112, i)))
                    calldatacopy(add(buf, 86), sp, 16)
                    sp := add(sp, 16)
                    for { } lt(dig, 15) { dig := add(dig, 1) } {
                        mstore8(add(buf, 85), dig)
                        if iszero(staticcall(gas(), 2, buf, 102, add(buf, 86), 32)) { revert(0, 0) }
                    }
                    mstore(add(add(tbuf, 86), shl(4, i)), mload(add(buf, 86)))
                }
                sha(tbuf, 646, 0)
                node := mload(0)

                base := adrs(layer, tree, 2, 0, 0, 0)
                let li := leaf
                for { let j := 0 } lt(j, hp) { j := add(j, 1) } {
                    let bit := and(li, 1)
                    li := shr(1, li)
                    mstore(add(buf, 64), or(base, or(shl(112, add(j, 1)), shl(80, li))))
                    switch bit
                    case 0 {
                        mstore(add(buf, 86), node)
                        calldatacopy(add(buf, 102), sp, 16)
                    }
                    default {
                        calldatacopy(add(buf, 86), sp, 16)
                        mstore(add(buf, 102), node)
                    }
                    sp := add(sp, 16)
                    sha(buf, 118, 0)
                    node := mload(0)
                }
                leaf := and(tree, sub(shl(hp, 1), 1))
                tree := shr(hp, tree)
            }
            ok := eq(shr(128, node), and(pk, LOW16))
        }
    }
}
