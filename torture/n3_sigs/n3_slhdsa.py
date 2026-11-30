#!/usr/bin/env python3
"""N3, stateless half: FIPS 205 SLH-DSA-SHA2-128s/128f and a hybrid with secp256k1 ECDSA.

Two independent SLH-DSA implementations: OpenSSL (3.5 or later, command line) and the pure-Python `slh-dsa`
package. Each signs; the other verifies. Pure interface, empty context. ECDSA: libsecp256k1 (coincurve) signs,
the pure-Python `ecdsa` package and the gate's own recovery code verify.

A hybrid signature is the ECDSA signature followed by the hash-based one; it verifies only if both halves do.

  cross     sign with one implementation, verify with the other, both directions; tampered inputs must fail
  hybrid    both halves must verify; tampering either half, or swapping a half between messages, must fail
  kill      SIGKILL the OpenSSL signer at random moments; a stateless scheme has nothing to roll back, so every
            signature that was fully written must verify and no partial output may verify
  timing    key generation, signing and verification time through the OpenSSL command line
"""
import base64
import hashlib
import json
import os
import random
import signal
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "n4_decoder"))
OPENSSL = os.environ.get("OPENSSL", "openssl")
SETS = {"128s": {"alg": "SLH-DSA-SHA2-128s", "oid_last": 0x14, "sig": 7856},
        "128f": {"alg": "SLH-DSA-SHA2-128f", "oid_last": 0x15, "sig": 17088}}


def ossl(*args, inp=None, check=True):
    r = subprocess.run([OPENSSL, *args], input=inp, capture_output=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"openssl {' '.join(args[:3])}: {r.stderr.decode()[:300]}")
    return r


def spki_pem(raw_pk, oid_last):
    """SubjectPublicKeyInfo for a raw 32-byte SLH-DSA public key (OID 2.16.840.1.101.3.4.3.x)."""
    alg = bytes.fromhex("300b0609608648016503040300")[:-1] + bytes([oid_last])
    bits = b"\x03" + bytes([len(raw_pk) + 1]) + b"\x00" + raw_pk
    der = b"\x30" + bytes([len(alg) + len(bits)]) + alg + bits
    return b"-----BEGIN PUBLIC KEY-----\n" + base64.encodebytes(der) + b"-----END PUBLIC KEY-----\n"


class Ossl:
    def __init__(self, d, name):
        self.d, self.p = Path(d), SETS[name]
        self.d.mkdir(parents=True, exist_ok=True)
        self.sk, self.pk = self.d / f"{name}.sk.pem", self.d / f"{name}.pk.pem"

    def keygen(self):
        ossl("genpkey", "-algorithm", self.p["alg"], "-out", str(self.sk))
        ossl("pkey", "-in", str(self.sk), "-pubout", "-out", str(self.pk))
        der = ossl("pkey", "-in", str(self.sk), "-pubout", "-outform", "DER").stdout
        return der[-32:]

    def sign(self, msg, out=None):
        m = self.d / f"m.{os.getpid()}.{random.getrandbits(32)}"
        m.write_bytes(msg)
        out = out or Path(str(m) + ".sig")
        ossl("pkeyutl", "-sign", "-inkey", str(self.sk), "-in", str(m), "-out", str(out))
        sig = out.read_bytes()
        m.unlink()
        return sig

    @staticmethod
    def verify(d, pk_pem, msg, sig):
        d = Path(d)
        tag = f"{os.getpid()}.{random.getrandbits(32)}"
        (d / f"v.{tag}.pk").write_bytes(pk_pem)
        (d / f"v.{tag}.m").write_bytes(msg)
        (d / f"v.{tag}.s").write_bytes(sig)
        r = ossl("pkeyutl", "-verify", "-pubin", "-inkey", str(d / f"v.{tag}.pk"), "-in", str(d / f"v.{tag}.m"),
                 "-sigfile", str(d / f"v.{tag}.s"), check=False)
        for suffix in ("pk", "m", "s"):
            (d / f"v.{tag}.{suffix}").unlink()
        return r.returncode == 0


def py_par(name):
    import slhdsa
    return getattr(slhdsa, "sha2_" + name)


def py_verify(name, raw_pk, msg, sig):
    import slhdsa
    try:
        return bool(slhdsa.PublicKey.from_digest(raw_pk, py_par(name)).verify_pure(msg, sig, b""))
    except Exception:      # noqa: BLE001 - malformed input counts as rejected
        return False


def tamper(b, rng):
    x = bytearray(b)
    x[rng.randrange(len(x))] ^= 1 << rng.randrange(8)
    return bytes(x)


def arm_cross(work, name, n_ossl, n_py, rng):
    import slhdsa
    o = Ossl(work / "cross", name)
    raw_pk = o.keygen()
    pem = o.pk.read_bytes()
    rows, ok = [], {"openssl_signed": 0, "openssl_sig_verified_by_python": 0, "openssl_sig_verified_by_openssl": 0,
                    "python_signed": 0, "python_sig_verified_by_openssl": 0, "python_sig_verified_by_python": 0,
                    "tampered_tried": 0, "tampered_rejected_by_openssl": 0, "tampered_rejected_by_python": 0,
                    "signature_bytes": set()}
    for i in range(n_ossl):
        msg = hashlib.sha256(f"ossl:{name}:{i}".encode()).digest()
        sig = o.sign(msg)
        ok["openssl_signed"] += 1
        ok["signature_bytes"].add(len(sig))
        ok["openssl_sig_verified_by_python"] += py_verify(name, raw_pk, msg, sig)
        ok["openssl_sig_verified_by_openssl"] += Ossl.verify(o.d, pem, msg, sig)
        for bad_msg, bad_sig in ((msg, tamper(sig, rng)), (tamper(msg, rng), sig)):
            ok["tampered_tried"] += 1
            ok["tampered_rejected_by_openssl"] += not Ossl.verify(o.d, pem, bad_msg, bad_sig)
            ok["tampered_rejected_by_python"] += not py_verify(name, raw_pk, bad_msg, bad_sig)
        if i < 3:
            rows.append({"signer": "openssl", "public_key": raw_pk.hex(), "message": msg.hex(), "signature": sig.hex()})
    kp = slhdsa.KeyPair.gen(py_par(name))
    py_pk = kp.pub.digest()
    py_pem = spki_pem(py_pk, SETS[name]["oid_last"])
    for i in range(n_py):
        msg = hashlib.sha256(f"py:{name}:{i}".encode()).digest()
        sig = kp.sign_pure(msg, True, b"")
        ok["python_signed"] += 1
        ok["signature_bytes"].add(len(sig))
        ok["python_sig_verified_by_openssl"] += Ossl.verify(o.d, py_pem, msg, sig)
        ok["python_sig_verified_by_python"] += py_verify(name, py_pk, msg, sig)
        ok["tampered_tried"] += 1
        bad = tamper(sig, rng)
        ok["tampered_rejected_by_openssl"] += not Ossl.verify(o.d, py_pem, msg, bad)
        ok["tampered_rejected_by_python"] += not py_verify(name, py_pk, msg, bad)
        if i < 2:
            rows.append({"signer": "python slh-dsa", "public_key": py_pk.hex(), "message": msg.hex(), "signature": sig.hex()})
    ok["signature_bytes"] = sorted(ok["signature_bytes"])
    ok["expected_signature_bytes"] = SETS[name]["sig"]
    ok["public_key_bytes"] = len(raw_pk)
    return ok, rows


def arm_hybrid(work, n, rng):
    """secp256k1 ECDSA + SLH-DSA-SHA2-128s, and + LMS sizes for the table."""
    import coincurve
    import ecdsa
    import safe_tx_gate as g
    o = Ossl(work / "hybrid", "128s")
    raw_pk = o.keygen()
    pem = o.pk.read_bytes()
    k = coincurve.PrivateKey(rng.randbytes(32))
    pub = k.public_key.format(False)
    vk = ecdsa.VerifyingKey.from_string(pub[1:], curve=ecdsa.SECP256k1)
    addr = g.keccak256(pub[1:])[12:]

    def ec_ok(h, sig65):
        try:
            a = vk.verify_digest(sig65[:64], h, sigdecode=ecdsa.util.sigdecode_string)
        except ecdsa.BadSignatureError:
            a = False
        b = g.ecrecover_address(h, sig65[64], int.from_bytes(sig65[:32], "big"), int.from_bytes(sig65[32:64], "big")) == addr
        return a, b

    def verify(msg, hyb):
        h = hashlib.sha256(msg).digest()
        a, b = ec_ok(h, hyb[:65])
        p1, p2 = Ossl.verify(o.d, pem, msg, hyb[65:]), py_verify("128s", raw_pk, msg, hyb[65:])
        return (a and b and p1 and p2), (a == b and p1 == p2)

    res = {"n": n, "valid_accepted": 0, "ecdsa_half_tampered_rejected": 0, "hash_half_tampered_rejected": 0,
           "hash_half_from_other_message_rejected": 0, "ecdsa_half_from_other_message_rejected": 0,
           "verifiers_always_agreed": True, "hybrid_bytes": None}
    prev, rows = None, []
    for i in range(n):
        msg = f"hybrid message {i}".encode()
        ec = k.sign_recoverable(hashlib.sha256(msg).digest(), hasher=None)
        hyb = ec + o.sign(msg)
        res["hybrid_bytes"] = len(hyb)
        checks = {"valid": verify(msg, hyb),
                  "ec": verify(msg, tamper(hyb[:64], rng) + hyb[64:]),
                  "pq": verify(msg, hyb[:65] + tamper(hyb[65:], rng))}
        if prev:
            checks["swap_pq"] = verify(msg, hyb[:65] + prev[1][65:])
            checks["swap_ec"] = verify(msg, prev[1][:65] + hyb[65:])
        res["valid_accepted"] += checks["valid"][0]
        res["ecdsa_half_tampered_rejected"] += not checks["ec"][0]
        res["hash_half_tampered_rejected"] += not checks["pq"][0]
        if prev:
            res["hash_half_from_other_message_rejected"] += not checks["swap_pq"][0]
            res["ecdsa_half_from_other_message_rejected"] += not checks["swap_ec"][0]
        res["verifiers_always_agreed"] &= all(c[1] for c in checks.values())
        prev = (msg, hyb)
        if i < 2:
            rows.append({"ecdsa_public_key": pub.hex(), "slh_dsa_public_key": raw_pk.hex(), "message": msg.hex(), "hybrid_signature": hyb.hex()})
    res["sizes_bytes"] = {"ecdsa_recoverable": 65, "ecdsa+slh_dsa_128s": 65 + 7856, "ecdsa+slh_dsa_128f": 65 + 17088,
                          "ecdsa+lms_h10_w8": 65 + 1452}
    return res, rows


def arm_kill(work, name, kills, rng):
    o = Ossl(work / "kill", name)
    raw_pk = o.keygen()
    pem = o.pk.read_bytes()
    complete = partial = partial_verified = complete_verified = killed = 0
    for i in range(kills):
        msg = hashlib.sha256(f"kill:{i}".encode()).digest()
        m, out = o.d / f"k{i}.m", o.d / f"k{i}.sig"
        m.write_bytes(msg)
        p = subprocess.Popen([OPENSSL, "pkeyutl", "-sign", "-inkey", str(o.sk), "-in", str(m), "-out", str(out)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            p.wait(timeout=rng.uniform(0.0, 0.25 if name == "128f" else 1.5))
        except subprocess.TimeoutExpired:
            p.send_signal(signal.SIGKILL)
            p.wait()
            killed += 1
        sig = out.read_bytes() if out.exists() else b""
        if len(sig) == SETS[name]["sig"] and p.returncode == 0:
            complete += 1
            complete_verified += Ossl.verify(o.d, pem, msg, sig) and py_verify(name, raw_pk, msg, sig)
        elif sig:
            partial += 1
            partial_verified += Ossl.verify(o.d, pem, msg, sig) or py_verify(name, raw_pk, msg, sig)
    return {"parameter_set": name, "attempts": kills, "killed_mid_signature": killed, "complete_signatures": complete,
            "complete_verified_by_both": complete_verified, "partial_outputs": partial, "partial_outputs_that_verified": partial_verified,
            "state_on_disk": "private key file only; nothing changes between signatures"}


def arm_timing(work, name, n):
    o = Ossl(work / "timing", name)
    t = time.perf_counter()
    ossl("version")
    spawn = time.perf_counter() - t
    kg = []
    for _ in range(min(n, 5)):
        t = time.perf_counter()
        raw_pk = o.keygen()
        kg.append(time.perf_counter() - t)
    pem, msg = o.pk.read_bytes(), b"m" * 32
    sg, vf, sig = [], [], b""
    for _ in range(n):
        t = time.perf_counter()
        sig = o.sign(msg)
        sg.append(time.perf_counter() - t)
        t = time.perf_counter()
        assert Ossl.verify(o.d, pem, msg, sig)
        vf.append(time.perf_counter() - t)
    t = time.perf_counter()
    py_verify(name, raw_pk, msg, sig)
    ms = lambda xs: round(1000 * statistics.median(xs), 2)
    return {"parameter_set": name, "n": n, "openssl_process_start_ms": round(1000 * spawn, 2),
            "keygen_ms_median": ms(kg), "sign_ms_median": ms(sg), "verify_ms_median": ms(vf),
            "python_verify_ms": round(1000 * (time.perf_counter() - t), 1),
            "note": "command-line times; each includes one process start and file I/O"}


if __name__ == "__main__":
    work, out = Path(sys.argv[1]), Path(sys.argv[2])
    scale = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(1226)
    res = {"openssl": ossl("version").stdout.decode().strip(), "python_package": "slh-dsa 0.2.5",
           "interface": "pure, empty context; OpenSSL default (hedged) signing; Python package hedged",
           "cross": {}, "kill": [], "timing": []}
    vectors = []
    for name in ("128s", "128f"):
        res["cross"][name], rows = arm_cross(work, name, 20 * scale, 2 if name == "128s" else 4, rng)
        vectors += [{"parameter_set": name, **r} for r in rows]
        (out / "n3_slhdsa.result.json").write_text(json.dumps(res, indent=1) + "\n")
    res["hybrid"], rows = arm_hybrid(work, 20 * scale, rng)
    vectors += rows
    for name in ("128s", "128f"):
        res["kill"].append(arm_kill(work, name, 60 * scale, rng))
        res["timing"].append(arm_timing(work, name, 20))
    (out / "n3_slhdsa_vectors.json").write_text(json.dumps(vectors, indent=1) + "\n")
    c, h = res["cross"], res["hybrid"]
    res["pass"] = bool(all(
        x["openssl_sig_verified_by_python"] == x["openssl_sig_verified_by_openssl"] == x["openssl_signed"]
        and x["python_sig_verified_by_openssl"] == x["python_sig_verified_by_python"] == x["python_signed"]
        and x["tampered_rejected_by_openssl"] == x["tampered_rejected_by_python"] == x["tampered_tried"]
        and x["signature_bytes"] == [x["expected_signature_bytes"]] for x in c.values())
        and h["valid_accepted"] == h["n"] == h["ecdsa_half_tampered_rejected"] == h["hash_half_tampered_rejected"]
        and h["hash_half_from_other_message_rejected"] == h["n"] - 1 == h["ecdsa_half_from_other_message_rejected"]
        and h["verifiers_always_agreed"]
        and all(k["complete_verified_by_both"] == k["complete_signatures"] and k["partial_outputs_that_verified"] == 0 for k in res["kill"]))
    (out / "n3_slhdsa.result.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))
