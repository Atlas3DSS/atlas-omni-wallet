# On-chain verification cost of LMS and SLH-DSA signatures

Solidity verifiers for LMS (RFC 8554 / SP 800-208) and SLH-DSA-SHA2-128s/128f (FIPS 205), run on a local Anvil
chain. Every case is a signed transaction; gas is read from its receipt.

## Run

    FOUNDRY_BIN=/path/to/foundry VENV=/path/to/venv ./run.sh

`FOUNDRY_BIN` holds `anvil`. `VENV` needs `eth-account` and `eth-abi`. The compiler is the static
`bin/solc` (0.8.30, sha256 in the result file); no network is used. Output goes to `results/`:
`onchain_verify.json` (one record per case, deployments, environment, summary), `raw_txs/<tx hash>.hex`
(every signed transaction), `anvil.log`, `run.log`. The exit code is 0 only if every case matches its
expected result.

`gen_vectors.py` rebuilds `vectors/`. It needs `pyhsslms`, `slh-dsa`, a built `demo` from
`../vendor/hash-sigs` (`--demo PATH`), and network access once for the NIST file.

## What is checked

- LMS, `LMS_SHA256_M32_H10` and `H15` with `LMOTS_SHA256_N32_W8`: signatures from pyhsslms and from the
  Cisco hash-sigs reference.
- SLH-DSA-SHA2-128s and -128f: signatures from the pure-Python `slh-dsa` package (pure interface;
  deterministic, hedged, and with a 16-byte context), and the 56 SLH-DSA-SHA2-128s/128f cases of NIST's
  ACVP sigVer sample vectors (external pure and internal interfaces), each with NIST's expected result.
- Tampered inputs for both schemes: flipped bytes in the signature, message and public key, wrong LMS leaf
  index, wrong context, wrong parameter set, truncated signature.
- Baselines: `ecrecover`, and a call that carries the same number of calldata bytes without verifying.

## Limits

- LMS H20 and H25 are accepted by the contract but were not run; no key of that height was generated.
- LM-OTS W1, W2 and W4, multi-level HSS, the SHAKE and 192/256-bit SLH-DSA sets, and HashSLH-DSA
  (pre-hash) are not implemented.
- The contracts have not been audited. `LmsVerifier` checks one signature; it does not track used leaves.
- Anvil runs with its defaults (30,000,000 block gas limit, hard fork reported in the result file).
