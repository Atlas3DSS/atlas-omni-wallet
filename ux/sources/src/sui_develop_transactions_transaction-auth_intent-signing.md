# Intent Signing

*[Documentation index](/llms.txt) · [Full index](/llms-full.txt)*

An intent is a compact struct that serves as the domain separator for a message that a signature commits to. The data that the signature commits to is an intent message. All user signatures in Sui must commit to an intent message rather than the message itself.

The intent signing standard provides a compact domain separator to the data being signed for both user signatures and authority signatures. It has several benefits:

- A `u8` representation replaces the Rust struct tag name string for the intent scope.

- In addition to the intent scope, you can commit other important domain separators as well (such as intent version and app ID).

- The data itself no longer needs to implement the `Signable` trait, it just needs to implement `Serialize`.

- All signatures can adopt the same intent message structure, including both user signatures (only to commit to `TransactionData`) and authority signature (commits to all internal intent scopes such as `TransactionEffects`, `ProofOfPossession`, and `SenderSignedTransaction`).

## Structs

The `IntentMessage` struct consists of the intent and the serialized data value.

```rust
pub struct IntentMessage<T> {
  pub intent: Intent,
  pub value: T,
}
```

To create an intent struct, include the `IntentScope` (type of message), `IntentVersion` (version the network supports), and `AppId` (application the signature refers to).

```rust
pub struct Intent {
  scope: IntentScope,
  version: IntentVersion,
  app_id: AppId,
}
```

For detailed field definitions, see the enum definitions in the source code:

```rust
// Copyright (c) Mysten Labs, Inc.
// SPDX-License-Identifier: Apache-2.0

use eyre::eyre;
use fastcrypto::encoding::decode_bytes_hex;
use serde::{Deserialize, Serialize};
use serde_repr::Deserialize_repr;
use serde_repr::Serialize_repr;
use std::str::FromStr;

pub const INTENT_PREFIX_LENGTH: usize = 3;

/// The version here is to distinguish between signing different versions of the struct
/// or enum. Serialized output between two different versions of the same struct/enum
/// might accidentally (or maliciously on purpose) match.
#[derive(Serialize_repr, Deserialize_repr, Copy, Clone, PartialEq, Eq, Debug, Hash)]
#[repr(u8)]
pub enum IntentVersion {
    V0 = 0,
}

impl TryFrom<u8> for IntentVersion {
    type Error = eyre::Report;
    fn try_from(value: u8) -> Result<Self, Self::Error> {
        bcs::from_bytes(&[value]).map_err(|_| eyre!("Invalid IntentVersion"))
    }
}

/// This enums specifies the application ID. Two intents in two different applications
/// (i.e., Narwhal, Sui, Ethereum etc) should never collide, so that even when a signing
/// key is reused, nobody can take a signature designated for app_1 and present it as a
/// valid signature for an (any) intent in app_2.
#[derive(Serialize_repr, Deserialize_repr, Copy, Clone, Default, PartialEq, Eq, Debug, Hash)]
#[repr(u8)]
pub enum AppId {
    #[default]
    Sui = 0,
    Narwhal = 1,
    Consensus = 2,
}

// TODO(joyqvq): Use num_derive
impl TryFrom<u8> for AppId {
    type Error = eyre::Report;
    fn try_from(value: u8) -> Result<Self, Self::Error> {
        bcs::from_bytes(&[value]).map_err(|_| eyre!("Invalid AppId"))
    }
}

/// This enums specifies the intent scope. Two intents for different scope should
/// never collide, so no signature provided for one intent scope can be used for
/// another, even when the serialized data itself may be the same.
#[derive(Serialize_repr, Deserialize_repr, Copy, Clone, PartialEq, Eq, Debug, Hash)]
#[repr(u8)]
pub enum IntentScope {
    TransactionData = 0,         // Used for a user signature on a transaction data.
    TransactionEffects = 1,      // Used for an authority signature on transaction effects.
    CheckpointSummary = 2,       // Used for an authority signature on a checkpoint summary.
    PersonalMessage = 3,         // Used for a user signature on a personal message.
    SenderSignedTransaction = 4, // Used for an authority signature on a user signed transaction.
    ProofOfPossession = 5, // Used as a signature representing an authority's proof of possession of its authority protocol key.
    HeaderDigest = 6,      // Used for narwhal authority signature on header digest.
    BridgeEventUnused = 7, // for bridge purposes but it's currently not included in messages.
    ConsensusBlock = 8,    // Used for consensus authority signature on block's digest.
    DiscoveryPeers = 9,    // Used for reporting peer addresses in discovery.
}

impl TryFrom<u8> for IntentScope {
    type Error = eyre::Report;
    fn try_from(value: u8) -> Result<Self, Self::Error> {
        bcs::from_bytes(&[value]).map_err(|_| eyre!("Invalid IntentScope"))
    }
}

/// An intent is a compact struct serves as the domain separator for a message that a signature commits to.
/// It consists of three parts: [enum IntentScope] (what the type of the message is), [enum IntentVersion], [enum AppId] (what application that the signature refers to).
/// It is used to construct [struct IntentMessage] that what a signature commits to.
///
/// The serialization of an Intent is a 3-byte array where each field is represented by a byte.
#[derive(Debug, PartialEq, Eq, Serialize, Deserialize, Clone, Hash)]
pub struct Intent {
    pub scope: IntentScope,
    pub version: IntentVersion,
    pub app_id: AppId,
}

impl Intent {
    pub fn to_bytes(&self) -> [u8; INTENT_PREFIX_LENGTH] {
        [self.scope as u8, self.version as u8, self.app_id as u8]
    }

    pub fn from_bytes(bytes: &[u8]) -> Result<Self, eyre::Report> {
        if bytes.len() != INTENT_PREFIX_LENGTH {
            return Err(eyre!("Invalid Intent"));
        }
        Ok(Self {
            scope: bytes[0].try_into()?,
            version: bytes[1].try_into()?,
            app_id: bytes[2].try_into()?,
        })
    }
}

impl FromStr for Intent {
    type Err = eyre::Report;
    fn from_str(s: &str) -> Result<Self, Self::Err> {
        let bytes: Vec<u8> = decode_bytes_hex(s).map_err(|_| eyre!("Invalid Intent"))?;
        Self::from_bytes(bytes.as_slice())
    }
}

impl Intent {
    pub fn sui_app(scope: IntentScope) -> Self {
        Self {
            version: IntentVersion::V0,
            scope,
            app_id: AppId::Sui,
        }
    }

    pub fn sui_transaction() -> Self {
        Self {
            scope: IntentScope::TransactionData,
            version: IntentVersion::V0,
            app_id: AppId::Sui,
        }
    }

    pub fn personal_message() -> Self {
        Self {
            scope: IntentScope::PersonalMessage,
            version: IntentVersion::V0,
            app_id: AppId::Sui,
        }
    }

    pub fn narwhal_app(scope: IntentScope) -> Self {
        Self {
            scope,
            version: IntentVersion::V0,
            app_id: AppId::Narwhal,
        }
    }

    pub fn consensus_app(scope: IntentScope) -> Self {
        Self {
            scope,
            version: IntentVersion::V0,
            app_id: AppId::Consensus,
        }
    }
}

/// Intent Message is a wrapper around a message with its intent. The message can
/// be any type that implements [trait Serialize]. *ALL* signatures in Sui must commits
/// to the intent message, not the message itself. This guarantees any intent
/// message signed in the system cannot collide with another since they are domain
/// separated by intent.
///
/// The serialization of an IntentMessage is compact: it only appends three bytes
/// to the message itself.
#[derive(Debug, PartialEq, Eq, Serialize, Clone, Hash, Deserialize)]
pub struct IntentMessage<T> {
    pub intent: Intent,
    pub value: T,
}

impl<T> IntentMessage<T> {
    pub fn new(intent: Intent, value: T) -> Self {
        Self { intent, value }
    }
}

/// A person message that wraps around a byte array.
#[derive(Debug, PartialEq, Eq, Clone, Serialize, Deserialize)]
pub struct PersonalMessage {
    pub message: Vec<u8>,
}

pub trait SecureIntent: Serialize + private::SealedIntent {}

pub(crate) mod private {
    use super::IntentMessage;

    pub trait SealedIntent {}
    impl<T> SealedIntent for IntentMessage<T> {}
}

/// A 1-byte domain separator for hashing Object ID in Sui. It is starting from 0xf0
/// to ensure no hashing collision for any ObjectID vs SuiAddress which is derived
/// as the hash of `flag || pubkey`. See `sui_types::crypto::SignatureScheme::flag()`.
#[derive(Serialize_repr, Deserialize_repr, Copy, Clone, PartialEq, Eq, Debug, Hash)]
#[repr(u8)]
pub enum HashingIntentScope {
    ChildObjectId = 0xf0,
    RegularObjectId = 0xf1,
}
```

If the definitions above do not render, see the enums directly in [`crates/shared-crypto/src/intent.rs`](https://github.com/MystenLabs/sui/blob/main/crates/shared-crypto/src/intent.rs). Serialized intents that appear on this page include `[3, 0, 0]` for a `PersonalMessage` intent and `[5, 0, 0]` for a `ProofOfPossession` intent, both with version `V0` and app ID `Sui`.

The serialization of an `Intent` is a 3-byte array where 1 byte represents each field.

The serialization of an `IntentMessage<T>` is the 3 bytes of the intent concatenated with the message serialized in Binary Canonical Serialization (BCS). BCS is the binary format that Sui uses to serialize the transaction data and other values that signatures commit to.

## How are user signatures created?

To create a user signature, construct an intent message first, then sign the 32-byte Blake2b-256 hash of its BCS serialization (`hash(intent || message)`). The signer does not sign the raw transaction bytes. It signs the hash of the structured `IntentMessage`, whose BCS serialization is the 3-byte intent followed by the BCS bytes of the transaction data. The signed digest therefore commits to both the intent and the message.

The following examples demonstrate this:

## Rust

```rust
let intent = Intent::default();
let intent_msg = IntentMessage::new(intent, data);
let signature = Signature::new_secure(&intent_msg, signer);
```

## TypeScript

```typescript
const intentMessage = messageWithIntent('TransactionData', transactionBytes);
const digest = blake2b(intentMessage, { dkLen: 32 });
const signature = await this.sign(digest);
```

The TypeScript example is an excerpt from the `signWithIntent` method of the `Signer` class, so `this` refers to the signer instance.

Internally, the `new_secure` method in Rust and the `signWithIntent` method in TypeScript do the following:

1.  Serialize the intent message as the 3-byte intent concatenated with the BCS serialized bytes of the transaction data.

1.  Apply Blake2b hash to get the 32-byte digest.

1.  Pass the digest to the signing API for each corresponding scheme of the signer. The supported signature schemes are pure Ed25519, ECDSA Secp256k1, and ECDSA Secp256r1. See [Sui Signatures](/develop/transactions/transaction-auth/auth-overview) for requirements of each scheme.

## How are authority signatures created?

The authority signature uses the protocol key. Unlike a user signature, it does not use the external Blake2b-256 prehash that user signatures use. Instead, `AuthoritySignature::new_secure` does the following:

1.  BCS-serialize the `IntentMessage`.

1.  Append the 8-byte epoch.

1.  Pass the resulting `BCS(IntentMessage) || epoch` bytes directly to the BLS signer.

In other words, the authority signs `intent || message || epoch`. Verification reconstructs the same bytes from the `IntentMessage` and the epoch, then checks them against the authority protocol public key, so every authority signature binds the epoch.

Authority signatures use the internal intent scopes, such as `TransactionEffects`, `ProofOfPossession`, and `SenderSignedTransaction`. For all available intent scopes, see the `IntentScope` enum in [`crates/shared-crypto/src/intent.rs`](https://github.com/MystenLabs/sui/blob/main/crates/shared-crypto/src/intent.rs).

### How do I generate a proof of possession for an authority?

When an authority requests to join the network, it must provide the protocol public key and its proof of possession (PoP). The network requires PoP to prevent [rogue key attack](https://crypto.stanford.edu/~dabo/pubs/papers/BLSmultisig).

The proof of possession is a BLS signature created using the authority protocol private key, committed over the following message: `intent || pubkey || address || epoch`. The values are as follows:

- `intent`: Serialized to `[5, 0, 0]` representing an intent with scope as `Proof of Possession`, `version` as `V0`, and `app_id` as `Sui`.

- `pubkey`: The serialized public key bytes of the authority BLS protocol key.

- `address`: The account address associated with the authority account key.

- `epoch`: Serialized to `[0, 0, 0, 0, 0, 0, 0, 0]`.

To generate a proof of possession in Rust, see [`generate_proof_of_possession`](https://github.com/MystenLabs/sui/blob/main/crates/sui-types/src/crypto.rs) in `crates/sui-types/src/crypto.rs`. That function builds the intent message with `Intent::sui_app(IntentScope::ProofOfPossession)`, sets the message to the protocol public key bytes concatenated with the authority account address, and signs it with the authority protocol key. For test vectors, see `fn test_proof_of_possession`.

## How do I verify a signature in Move?

You can verify a personal-message signature onchain using the `sui::ed25519` or `sui::ecdsa_k1` module. `ed25519::ed25519_verify` checks the signature against exactly the bytes you pass as `message`. The client signs the 32-byte Blake2b-256 digest of the BCS-serialized `IntentMessage`, not the raw message. To verify, reconstruct the intent message as the `PersonalMessage` intent prefix `[3, 0, 0]` followed by the BCS-serialized message, hash the result with Blake2b-256, and pass the 32-byte digest to `ed25519_verify`.

In the following example, the `message` argument must be that 32-byte digest, not the raw message:

```move
use sui::ed25519;

public fun verify_personal_message(
    signature: vector<u8>,
    public_key: vector<u8>,
    message: vector<u8>,
) {
    // The client signs: Blake2b-256(BCS(IntentMessage { intent: Intent::personal_message(), value: PersonalMessage { message } }))
    // The intent prefix for PersonalMessage is [3, 0, 0]
    assert!(
        ed25519::ed25519_verify(&signature, &public_key, &message),
        0
    );
}
```

On the client side (TypeScript), produce the signature:

```typescript
const { signature } = await wallet.signPersonalMessage({
  message: new TextEncoder().encode('Hello from Sui'),
});
```

:::tip

When you sign application or offchain messages (for example, login challenges or authorization payloads), structure the message so no one can replay or misuse it in another context. Include a domain or app identifier, a chain or package identifier, the explicit purpose of the message, a nonce or request ID, and a timestamp or maximum age so the verifier can reject stale or replayed messages. See [Frontend and transaction signing](/develop/security/best-practices#frontend-and-transaction-signing) for details.

:::

:::info

Sui transaction intent signing is the cryptographic envelope format. For cross-chain bridge integrations, see the [Wormhole](https://wormhole.com/docs/) or [Axelar](https://docs.axelar.dev/) documentation.

:::
