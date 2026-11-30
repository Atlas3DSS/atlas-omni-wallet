# Cryptography

*[Documentation index](/llms.txt) · [Full index](/llms-full.txt)*

Cryptographic agility, the ability to support multiple cryptography algorithms and primitives and switch between them rapidly, is core to Sui. This flexibility means applications can adopt new cryptographic standards without protocol-level changes.

## What cryptographic primitives does Sui provide?

Sui provides the following cryptographic capabilities for smart contracts and applications:

- **[Signing](/develop/cryptography/signing):** Sui supports multiple signature schemes. User transactions authenticate with Ed25519, ECDSA (secp256k1 and secp256r1), or [passkeys](/develop/cryptography/passkeys), and [multisig](/develop/transactions/transaction-auth/multisig) addresses can combine different schemes in a single address. BLS12-381 signatures are available for validator operations and onchain verification in Move, but you cannot use them to authenticate user transactions; use one of the schemes listed above for that.
- **[Hashing](/develop/cryptography/hashing):** Move modules can compute SHA2-256, SHA3-256, Keccak-256, and Blake2b-256 hashes onchain for data integrity verification, commitment schemes, and cross-chain interoperability.
- **[Groth16 verification](/develop/cryptography/groth16):** Verify zero-knowledge proofs onchain using the Groth16 proof system over BN254 and BLS12-381 curves. This enables privacy-preserving applications that verify computations without revealing inputs.
- **[ECVRF](/develop/cryptography/ecvrf):** Verify Elliptic Curve Verifiable Random Function outputs onchain for applications that need provably fair randomness from an external source.
- **[Passkeys](/develop/cryptography/passkeys):** Authenticate transactions using WebAuthn passkeys (FIDO2), enabling hardware-backed authentication through biometrics or security keys without managing private keys.
- **[zkLogin](/sui-stack/zklogin-integration):** Authenticate with zero-knowledge proofs over OAuth providers.

For transaction-level authentication including multisig and offline signing, see [Transaction Authentication](/develop/transactions/transaction-auth).

Sui's cryptographic capabilities extend beyond smart contract primitives. For Bitcoin integration through threshold cryptography, see [Hashi](/sui-stack/hashi) (the Sui native Bitcoin orchestrator). For passwordless authentication using device-native key pairs, see [Passkeys](/develop/cryptography/passkeys). For zero-knowledge authentication with OAuth providers, see [zkLogin](/sui-stack/zklogin-integration).

- [Elliptic Curve Verifiable Random Function](ecvrf) — Elliptic curve verifiable random function is a cryptographic algorithm that enables you to generate a random number and provide proof that the number used a secret key for generation.
- [Groth16](groth16) — Use the Sui Move API to verify Groth16 zk-SNARK proofs over BN254 or BLS12-381 curves, with examples using the Circom circuit language and Arkworks Rust library.
- [Hashing](hashing) — Sui supports SHA2-256, SHA3-256, Keccak256, and Blake2b-256 cryptographic hash functions.
- [Images](images/)
- [Passkey](passkeys) — Sui supports the passkey signature scheme built on the WebAuthn standard, enabling phishing-resistant transaction signing via hardware security keys, platform authenticators like Face ID, and multisig wallet setups without managing seed phrases.
- [Signature Verification in Move](signing) — Sui supports verification within Move smart contracts through several signature schemes. Signature schemes include Ed25519, Secp256k1 recoverable, Secp256k1 non-recoverable, Secp256r1 non-recoverable, Secp256r1 recoverable, BLS G1, and BLS G2.

## ECVRF verification inputs

The onchain ECVRF verifier checks proofs for a Ristretto ECVRF. You supply 4 byte vectors:

- The output hash that the ECVRF produced
- The input seed used to generate the output
- The public key that corresponds to the private key that generated the output
- The proof of validity of the output

The verifier returns true if the proof is valid and corresponds to the given output. It aborts if the hash length, the public key encoding, or the proof encoding is invalid.

For the full guide to verifying ECVRF outputs onchain, see [ECVRF](/develop/cryptography/ecvrf).
