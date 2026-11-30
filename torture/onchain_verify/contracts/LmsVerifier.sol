// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

/// @title LMS signature verification (RFC 8554, NIST SP 800-208), SHA-256 / M32 with LM-OTS W8.
/// @notice Supports LMS_SHA256_M32_H5, H10, H15, H20 and H25 with LMOTS_SHA256_N32_W8. The tree height is read
///         from the type code in the public key and must match the one in the signature.
///         Stateless: it checks one signature against one public key. It does not track which leaf indices
///         have been used; preventing leaf reuse is the signer's job.
contract LmsVerifier {
    uint256 private constant LMOTS_SHA256_N32_W8 = 4;
    uint256 private constant HIGH16 = 0xffffffffffffffffffffffffffffffff00000000000000000000000000000000;

    /// @param pk  56 bytes: u32 lmsType || u32 otsType || I[16] || T1[32]
    /// @param sig u32 q || u32 otsType || C[32] || y[34][32] || u32 lmsType || path[h][32]  (1132 + 32h bytes)
    function verify(bytes calldata pk, bytes calldata message, bytes calldata sig) public view returns (bool ok) {
        if (pk.length != 56 || sig.length < 1132) return false;
        uint256 lmsType = uint32(bytes4(pk[0:4]));
        if (uint32(bytes4(pk[4:8])) != LMOTS_SHA256_N32_W8) return false;
        if (lmsType < 5 || lmsType > 9) return false;
        uint256 h = (lmsType - 4) * 5;
        if (sig.length != 1132 + 32 * h) return false;
        uint256 q = uint32(bytes4(sig[0:4]));
        if (uint32(bytes4(sig[4:8])) != LMOTS_SHA256_N32_W8) return false;
        if (uint32(bytes4(sig[1128:1132])) != lmsType) return false;
        if (q >> h != 0) return false;

        assembly ("memory-safe") {
            function sha(p, len, out) {
                if iszero(staticcall(gas(), 2, p, len, out, 32)) { revert(0, 0) }
            }
            let buf := mload(0x40)          // chain / tree-node input, at most 86 bytes
            let kbuf := add(buf, 96)        // I || q || D_PBLC || z[0..33], 1110 bytes
            let mbuf := add(kbuf, 1152)     // I || q || D_MESG || C || message
            let id := and(calldataload(add(pk.offset, 8)), HIGH16)
            let prefix := or(id, shl(96, q))

            // Q = H(I || u32(q) || 0x8181 || C || message)
            mstore(mbuf, or(prefix, shl(80, 0x8181)))
            calldatacopy(add(mbuf, 22), add(sig.offset, 8), 32)
            calldatacopy(add(mbuf, 54), message.offset, message.length)
            sha(mbuf, add(54, message.length), 0)
            let Q := mload(0)

            let cks := 0
            for { let i := 0 } lt(i, 32) { i := add(i, 1) } { cks := add(cks, sub(255, byte(i, Q))) }

            // LM-OTS public key candidate: finish each of the 34 chains
            mstore(kbuf, or(prefix, shl(80, 0x8080)))
            let yp := add(sig.offset, 40)
            for { let i := 0 } lt(i, 34) { i := add(i, 1) } {
                let a
                switch lt(i, 32)
                case 1 { a := byte(i, Q) }
                default { a := and(shr(shl(3, sub(33, i)), cks), 0xff) }
                mstore(buf, or(prefix, shl(80, i)))
                calldatacopy(add(buf, 23), yp, 32)
                yp := add(yp, 32)
                for { } lt(a, 255) { a := add(a, 1) } {
                    mstore8(add(buf, 22), a)
                    if iszero(staticcall(gas(), 2, buf, 55, add(buf, 23), 32)) { revert(0, 0) }
                }
                mstore(add(add(kbuf, 22), shl(5, i)), mload(add(buf, 23)))
            }
            sha(kbuf, 1110, 0)              // Kc

            // leaf, then up the authentication path
            let nodeNum := add(shl(h, 1), q)
            mstore(buf, or(id, or(shl(96, nodeNum), shl(80, 0x8282))))
            mstore(add(buf, 22), mload(0))
            sha(buf, 54, 0)
            let tmp := mload(0)
            let pp := add(sig.offset, 1132)
            for { } gt(nodeNum, 1) { } {
                let odd := and(nodeNum, 1)
                nodeNum := shr(1, nodeNum)
                mstore(buf, or(id, or(shl(96, nodeNum), shl(80, 0x8383))))
                switch odd
                case 1 {
                    calldatacopy(add(buf, 22), pp, 32)
                    mstore(add(buf, 54), tmp)
                }
                default {
                    mstore(add(buf, 22), tmp)
                    calldatacopy(add(buf, 54), pp, 32)
                }
                pp := add(pp, 32)
                sha(buf, 86, 0)
                tmp := mload(0)
            }
            ok := eq(tmp, calldataload(add(pk.offset, 24)))
        }
    }

    /// @notice Single-level HSS wrapper: hssPk = u32(1) || pk, hssSig = u32(0) || sig.
    function verifyHss(bytes calldata hssPk, bytes calldata message, bytes calldata hssSig)
        external
        view
        returns (bool)
    {
        if (hssPk.length != 60 || hssSig.length < 4) return false;
        if (uint32(bytes4(hssPk[0:4])) != 1 || uint32(bytes4(hssSig[0:4])) != 0) return false;
        return verify(hssPk[4:], message, hssSig[4:]);
    }
}
