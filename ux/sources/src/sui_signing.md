# Signature Verification in Move

*[Documentation index](/llms.txt) · [Full index](/llms-full.txt)*

Move contracts in Sui support verifications for several signature schemes onchain. Not every signature scheme that Move supports for onchain verification works for user signature verification. See [Sui Signatures](/develop/transactions/transaction-auth/auth-overview) for valid signature schemes for transaction authorization.

:::caution

The examples use the [`fastcrypto`](https://github.com/MystenLabs/fastcrypto) CLI tool (`sigs-cli`) to create signatures of a given scheme. Use the CLI for testing and debugging only. **Do not** use it in production: it generates keys from fixed seeds, exposes secret keys on the command line and in shell history, and applies no domain separation. For production signing, sign with a vetted wallet, an SDK, or a signer backed by an HSM or TEE, keep private keys outside of CLIs and logs, and bind every signed message to a domain separator and a nonce (or request ID) to prevent cross-context reuse and replay. See [Frontend and transaction signing](/develop/security/best-practices#frontend-and-transaction-signing) and [User and operator key management](/develop/security/best-practices#user-and-operator-key-management) for details.

:::

## Which signature schemes can I verify in Move?

Each scheme maps to a `sigs-cli` scheme name, a Move module, and a Move function:

| **Scheme** | **Signature size** | **CLI scheme** | **Move module** | **Move function** |
|---|---|---|---|---|
| Ed25519 | 64 bytes | `ed25519` | `sui::ed25519` | `ed25519_verify` |
| Secp256k1 non-recoverable | 64 bytes | `secp256k1` | `sui::ecdsa_k1` | `secp256k1_verify` |
| Secp256k1 recoverable | 65 bytes | `secp256k1-rec` | `sui::ecdsa_k1` | `secp256k1_ecrecover` |
| Secp256r1 non-recoverable | 64 bytes | `secp256r1` | `sui::ecdsa_r1` | `secp256r1_verify` |
| Secp256r1 recoverable | 65 bytes | `secp256r1-rec` | `sui::ecdsa_r1` | `secp256r1_ecrecover` |
| BLS G1 (minSig setting) | 48 bytes | `bls12381-minsig` | `sui::bls12381` | `bls12381_min_sig_verify` |
| BLS G2 (minPk setting) | 96 bytes | `bls12381-minpk` | `sui::bls12381` | `bls12381_min_pk_verify` |

With a non-recoverable signature, you pass the public key to a verify method. With a recoverable signature, you pass the signature, the message, and the hash function identifier to an ecrecover method, without a public key. The method returns the signer's public key, and you compare it with the expected public key.

For BLS12-381, the minSig setting uses a 48-byte signature in G1, and the minPk setting uses a 96-byte signature in G2 with a public key in G1.

## How do I set up the `fastcrypto` CLI binary?

```sh
git clone git@github.com:MystenLabs/fastcrypto.git
cd fastcrypto/
cargo build --bin sigs-cli
```

## How do I sign with the CLI and verify the signature onchain?

Each scheme below follows the same two steps: generate a key and sign a message with `sigs-cli`, then pass the results to the matching Move method. In the Move snippets, replace `$MSG`, `$PK`, and `$SIG` with the hex values from Step 1; the `x"..."` literal represents those inputs as bytes in hex format. The verify methods return a `bool`, and the ecrecover methods return the recovered public key; in both cases the `assert!` aborts with error code `0` if the signature is not valid.

### Ed25519 signature (64 bytes)

Follow these steps to verify an Ed25519 signature in Move.

#### Step 1: Generate a key and sign a message

```sh
target/debug/sigs-cli keygen --scheme ed25519 --seed 0000000000000000000000000000000000000000000000000000000000000000
Private key in hex: $SK
Public key in hex: $PK

target/debug/sigs-cli sign --scheme ed25519 --msg $MSG --secret-key  $SK

Signature in hex: $SIG
Public key in hex: $PK
```

#### Step 2: Call the verify method in Move

All inputs are bytes in hex format:

```move
    use sui::ed25519;

    let msg = x"$MSG";
    let pk = x"$PK";
    let sig = x"$SIG";
    let verify = ed25519::ed25519_verify(&sig, &pk, &msg);
    assert!(verify == true, 0);
```

### Secp256k1 non-recoverable signature (64 bytes)

Follow these steps to verify a Secp256k1 non-recoverable signature in Move.

#### Step 1: Generate a key and sign a message

```sh
target/debug/sigs-cli keygen --scheme secp256k1 --seed 0000000000000000000000000000000000000000000000000000000000000000
Private key in hex: $SK
Public key in hex: $PK

target/debug/sigs-cli sign --scheme secp256k1 --msg $MSG --secret-key $SK

Signature in hex: $SIG
Public key in hex: $PK
```

#### Step 2: Call the verify method in Move

```move
    use sui::ecdsa_k1;

    let msg = x"$MSG";
    let pk = x"$PK";
    let sig = x"$SIG";
    // The last param 1 represents the hash function used is SHA256, the default hash function used when signing in CLI.
    let verify = ecdsa_k1::secp256k1_verify(&sig, &pk, &msg, 1);
    assert!(verify == true, 0);
```

### Secp256k1 recoverable signature (65 bytes)

Follow these steps to verify a Secp256k1 recoverable signature in Move.

#### Step 1: Generate a key and sign a message

```sh
target/debug/sigs-cli keygen --scheme secp256k1-rec --seed 0000000000000000000000000000000000000000000000000000000000000000
Private key in hex: $SK
Public key in hex: $PK

target/debug/sigs-cli sign --scheme secp256k1-rec --msg $MSG --secret-key $SK

Signature in hex: $SIG
Public key in hex: $PK
```

#### Step 2: Call the ecrecover method in Move and check equality
```move
    use sui::ecdsa_k1;

    let msg = x"$MSG";
    let pk = x"$PK";
    let sig = x"$SIG";
    // The last param 1 represents the hash function used is SHA256, the default hash function used when signing in CLI.
    let recovered = ecdsa_k1::secp256k1_ecrecover(&sig, &msg, 1);
    assert!(pk == recovered, 0);
```

### Secp256r1 non-recoverable signature (64 bytes)

Follow these steps to verify a Secp256r1 non-recoverable signature in Move.

#### Step 1: Generate a key and sign a message

```sh
target/debug/sigs-cli keygen --scheme secp256r1 --seed 0000000000000000000000000000000000000000000000000000000000000000
Private key in hex: $SK
Public key in hex: $PK

target/debug/sigs-cli sign --scheme secp256r1 --msg $MSG --secret-key $SK

Signature in hex: $SIG
Public key in hex: $PK
```

#### Step 2: Call the verify method in Move

```move
    use sui::ecdsa_r1;

    let msg = x"$MSG";
    let pk = x"$PK";
    let sig = x"$SIG";
    // The last param 1 represents the hash function used is SHA256, the default hash function used when signing in CLI.
    let verify = ecdsa_r1::secp256r1_verify(&sig, &pk, &msg, 1);
    assert!(verify == true, 0);
```

### Secp256r1 recoverable signature (65 bytes)

Follow these steps to verify a Secp256r1 recoverable signature in Move.

#### Step 1: Generate a key and sign a message

```sh
target/debug/sigs-cli keygen --scheme secp256r1-rec --seed 0000000000000000000000000000000000000000000000000000000000000000
Private key in hex: $SK
Public key in hex: $PK

target/debug/sigs-cli sign --scheme secp256r1-rec --msg $MSG --secret-key $SK

Signature in hex: $SIG
Public key in hex: $PK
```

#### Step 2: Call the ecrecover method in Move and check equality

```move
    use sui::ecdsa_r1;

    let msg = x"$MSG";
    let pk = x"$PK";
    let sig = x"$SIG";
    // The last param 1 represents the hash function used is SHA256, the default hash function used when signing in CLI.
    let recovered = ecdsa_r1::secp256r1_ecrecover(&sig, &msg, 1);
    assert!(pk == recovered, 0);
```

### BLS G1 signature (48 bytes, minSig setting)

Follow these steps to verify a BLS G1 signature with the minSig setting in Move.

#### Step 1: Generate a key and sign a message

```sh
target/debug/sigs-cli keygen --scheme bls12381-minsig --seed 0000000000000000000000000000000000000000000000000000000000000000
Private key in hex: $SK
Public key in hex: $PK

target/debug/sigs-cli sign --scheme bls12381-minsig --msg $MSG --secret-key $SK

Signature in hex: $SIG
Public key in hex: $PK
```

#### Step 2: Call the verify method in Move

```move
    use sui::bls12381;

    let msg = x"$MSG";
    let pk = x"$PK";
    let sig = x"$SIG";
    let verified = bls12381::bls12381_min_sig_verify(&sig, &pk, &msg);
    assert!(verified == true, 0);
```

### BLS G2 signature (96 bytes, minPk setting)

Follow these steps to verify a BLS G2 signature with the minPk setting in Move.

#### Step 1: Generate a key and sign a message

```sh
target/debug/sigs-cli keygen --scheme bls12381-minpk --seed 0000000000000000000000000000000000000000000000000000000000000000
Private key in hex: $SK
Public key in hex: $PK

target/debug/sigs-cli sign --scheme bls12381-minpk --msg $MSG --secret-key $SK

Signature in hex: $SIG
Public key in hex: $PK
```

#### Step 2: Call the verify method in Move

```move
    use sui::bls12381;

    let msg = x"$MSG";
    let pk = x"$PK";
    let sig = x"$SIG";
    let verified = bls12381::bls12381_min_pk_verify(&sig, &pk, &msg);
    assert!(verified == true, 0);
```

## Hash function identifiers for ECDSA signatures

The last argument of the Secp256k1 and Secp256r1 verify and ecrecover functions is a `u8` that identifies the hash function used to hash the message when signing. Pass the raw message, not a hash. The valid values are:

- `0`: Keccak256
- `1`: SHA256

Pass the value that matches how the signer hashed the message. For example, Ethereum signatures use the Keccak256 hash of the message, so you pass `0` when you recover an Ethereum signer.
