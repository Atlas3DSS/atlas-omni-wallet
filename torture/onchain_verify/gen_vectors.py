#!/usr/bin/env python3
"""Make the signature vectors the on-chain verifiers are checked against. Output: vectors/*.json.

  lms.json     LMS_SHA256_M32_H10 / LMOTS_SHA256_N32_W8 from pyhsslms (pure Python, RFC 8554), and single-level
               HSS keys from the Cisco hash-sigs reference (C) at H10, H15 and, with --h20, H20.
  slhdsa.json  SLH-DSA-SHA2-128s and -128f from the pure-Python `slh-dsa` package: pure interface, deterministic
               (opt_rand = PK.seed) and hedged, with an empty and a non-empty context.
  acvp_slhdsa_sha2_128.json   the SLH-DSA-SHA2-128s/128f groups of NIST's ACVP sigVer sample vectors
               (usnistgov/ACVP-Server), external-pure and internal interfaces, 56 cases with expected results.

Secret keys are not written. Each vector records which tool made it.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
VEC = HERE / "vectors"
ACVP_URL = ("https://raw.githubusercontent.com/usnistgov/ACVP-Server/master/gen-val/json-files/"
            "SLH-DSA-sigVer-FIPS205/internalProjection.json")


def sha256_hex(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def gen_lms(demo: Path, with_h20: bool):
    import pyhsslms
    out = []
    t = time.time()
    sk = pyhsslms.LmsPrivateKey(lms_type=pyhsslms.lms_sha256_m32_h10, lmots_type=pyhsslms.lmots_sha256_n32_w8)
    pk = sk.publicKey().serialize()
    keygen_s = time.time() - t
    for n in range(2):
        msg = os.urandom(32)
        sig = sk.sign(msg)
        assert sk.publicKey().verify(msg, sig)
        out.append({"name": f"lms_h10_w8_pyhsslms_q{n}", "signer": f"pyhsslms {pyhsslms.__version__}",
                    "param": "LMS_SHA256_M32_H10 / LMOTS_SHA256_N32_W8", "h": 10, "format": "lms",
                    "pk": pk.hex(), "msg": msg.hex(), "sig": sig.hex(), "keygen_s": round(keygen_s, 2)})
    if demo and demo.exists():
        rev = (HERE.parent / "vendor" / "hash-sigs")
        commit = subprocess.run(["git", "-C", str(rev), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        heights = [10, 15] + ([20] if with_h20 else [])
        for h in heights:
            with tempfile.TemporaryDirectory() as td:
                t = time.time()
                subprocess.run([str(demo), "genkey", "key", f"{h}/8"], cwd=td, check=True, capture_output=True)
                keygen_s = time.time() - t
                hss_pk = Path(td, "key.pub").read_bytes()
                for n in range(2):
                    msg = os.urandom(32)
                    Path(td, "m.bin").write_bytes(msg)
                    subprocess.run([str(demo), "sign", "key", "m.bin"], cwd=td, check=True, capture_output=True)
                    hss_sig = Path(td, "m.bin.sig").read_bytes()
                    v = subprocess.run([str(demo), "verify", "key", "m.bin"], cwd=td, capture_output=True, text=True)
                    assert "Signature verified" in v.stdout, v.stdout
                    assert hss_pk[:4] == b"\x00\x00\x00\x01" and hss_sig[:4] == b"\x00\x00\x00\x00"
                    out.append({"name": f"lms_h{h}_w8_cisco_q{n}", "signer": f"cisco/hash-sigs {commit[:12]} demo",
                                "param": f"HSS L=1, LMS_SHA256_M32_H{h} / LMOTS_SHA256_N32_W8", "h": h,
                                "format": "hss_l1", "hss_pk": hss_pk.hex(), "hss_sig": hss_sig.hex(),
                                "pk": hss_pk[4:].hex(), "msg": msg.hex(), "sig": hss_sig[4:].hex(),
                                "keygen_s": round(keygen_s, 2)})
    return out


def gen_slh():
    from importlib.metadata import version
    from slhdsa import KeyPair, sha2_128s, sha2_128f
    out = []
    for label, par, ps in (("128s", sha2_128s, 0), ("128f", sha2_128f, 1)):
        t = time.time()
        kp = KeyPair.gen(par)
        keygen_s = time.time() - t
        pk = kp.pub.digest()
        for mode, randomize, ctx in (("deterministic", False, b""), ("hedged", True, b""),
                                     ("deterministic", False, b"omni-wallet-1226")):
            msg = os.urandom(32)
            t = time.time()
            sig = kp.sign_pure(msg, randomize, ctx)
            sign_s = time.time() - t
            assert kp.verify_pure(msg, sig, ctx)
            out.append({"name": f"slhdsa_sha2_{label}_py_{mode}_ctx{len(ctx)}",
                        "signer": f"slh-dsa {version('slh-dsa')} (pure Python)",
                        "param": f"SLH-DSA-SHA2-{label}", "param_set": ps, "interface": "pure",
                        "randomness": mode + (" (opt_rand = PK.seed)" if not randomize else " (random opt_rand)"),
                        "ctx": ctx.hex(), "pk": pk.hex(), "msg": msg.hex(), "sig": sig.hex(),
                        "keygen_s": round(keygen_s, 2), "sign_s": round(sign_s, 2)})
    return out


def gen_acvp(src: Path):
    if not src.exists():
        src.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(ACVP_URL, src)
    raw = src.read_bytes()
    d = json.loads(raw)
    cases = []
    for g in d["testGroups"]:
        if g["parameterSet"] not in ("SLH-DSA-SHA2-128s", "SLH-DSA-SHA2-128f"):
            continue
        if not ((g["signatureInterface"] == "external" and g["preHash"] == "pure")
                or g["signatureInterface"] == "internal"):
            continue
        for t in g["tests"]:
            cases.append({"tgId": g["tgId"], "tcId": t["tcId"], "param": g["parameterSet"],
                          "param_set": 0 if g["parameterSet"].endswith("128s") else 1,
                          "interface": "pure" if g["signatureInterface"] == "external" else "internal",
                          "expected": bool(t["testPassed"]), "reason": t.get("reason", ""),
                          "pk": t["pk"].lower(), "msg": t["message"].lower(),
                          "ctx": t.get("context", "").lower(), "sig": t["signature"].lower()})
    return {"source_url": ACVP_URL, "source_sha256": sha256_hex(raw), "vsId": d["vsId"], "revision": d["revision"],
            "isSample": d["isSample"], "cases": cases}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", default=str(HERE / "build" / "hash-sigs" / "demo"))
    ap.add_argument("--h20", action="store_true")
    ap.add_argument("--only", default="lms,slh,acvp")
    a = ap.parse_args()
    VEC.mkdir(exist_ok=True)
    only = a.only.split(",")
    if "lms" in only:
        (VEC / "lms.json").write_text(json.dumps(gen_lms(Path(a.demo), a.h20), indent=1) + "\n")
    if "slh" in only:
        (VEC / "slhdsa.json").write_text(json.dumps(gen_slh(), indent=1) + "\n")
    if "acvp" in only:
        (VEC / "acvp_slhdsa_sha2_128.json").write_text(
            json.dumps(gen_acvp(HERE / "build" / "acvp_slhdsa_sigver.json"), indent=1) + "\n")
    for f in sorted(VEC.glob("*.json")):
        print(f.name, f.stat().st_size, sha256_hex(f.read_bytes()))


if __name__ == "__main__":
    sys.exit(main())
