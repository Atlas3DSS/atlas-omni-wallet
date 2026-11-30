// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

interface ILmsVerifier {
    function verify(bytes calldata pk, bytes calldata message, bytes calldata sig) external view returns (bool);
}

interface ISlhDsaVerifier {
    function verifyPure(uint8 paramSet, bytes32 pk, bytes calldata ctx, bytes calldata message, bytes calldata sig)
        external
        view
        returns (bool);

    function verifyInternal(uint8 paramSet, bytes32 pk, bytes calldata mPrime, bytes calldata sig)
        external
        view
        returns (bool);
}

/// @notice Records each verification result in storage and in a log, so that a transaction receipt carries it.
///         `verifyGas` is the gas consumed by the external call to the verifier, measured with gasleft().
contract VerifyHarness {
    event Checked(bytes32 indexed tag, uint8 scheme, bool ok, uint256 verifyGas);

    ILmsVerifier public immutable lms;
    ISlhDsaVerifier public immutable slh;
    mapping(bytes32 => uint256) public result; // 0 = not run, 1 = false, 2 = true

    constructor(address lms_, address slh_) {
        lms = ILmsVerifier(lms_);
        slh = ISlhDsaVerifier(slh_);
    }

    function _record(bytes32 tag, uint8 scheme, bool ok, uint256 g) private {
        result[tag] = ok ? 2 : 1;
        emit Checked(tag, scheme, ok, g);
    }

    function checkLms(bytes32 tag, bytes calldata pk, bytes calldata message, bytes calldata sig)
        external
        returns (bool ok)
    {
        uint256 g = gasleft();
        ok = lms.verify(pk, message, sig);
        g -= gasleft();
        _record(tag, 0, ok, g);
    }

    function checkSlhPure(
        bytes32 tag,
        uint8 paramSet,
        bytes32 pk,
        bytes calldata ctx,
        bytes calldata message,
        bytes calldata sig
    ) external returns (bool ok) {
        uint256 g = gasleft();
        ok = slh.verifyPure(paramSet, pk, ctx, message, sig);
        g -= gasleft();
        _record(tag, 1, ok, g);
    }

    function checkSlhInternal(bytes32 tag, uint8 paramSet, bytes32 pk, bytes calldata mPrime, bytes calldata sig)
        external
        returns (bool ok)
    {
        uint256 g = gasleft();
        ok = slh.verifyInternal(paramSet, pk, mPrime, sig);
        g -= gasleft();
        _record(tag, 1, ok, g);
    }

    function checkEcdsa(bytes32 tag, bytes32 digest, uint8 v, bytes32 r, bytes32 s, address expected)
        external
        returns (bool ok)
    {
        uint256 g = gasleft();
        address rec = ecrecover(digest, v, r, s);
        ok = rec != address(0) && rec == expected;
        g -= gasleft();
        _record(tag, 2, ok, g);
    }

    /// @notice Same bookkeeping with no verification: the cost of carrying `blob` as calldata and recording.
    function noop(bytes32 tag, bytes calldata blob) external returns (bool ok) {
        ok = blob.length >= 0;
        _record(tag, 3, ok, 0);
    }
}
