#!/usr/bin/env python3
"""N3, stateful half: real RFC 8554 / SP 800-208 LMS (HSS) signatures behind the Verified Ledger.

Signer: Cisco hash-sigs (C reference, loaded through ctypes). Verifiers: hash-sigs itself and pyhsslms (an
independent pure-Python implementation). The leaf counter of the private key lives in the gate's ledger
(ledger_neuron_lens_gate.py, one BEGIN IMMEDIATE transaction and one hash-chained event per advance); the
library's `update_private_key` callback is the only writer. An outside counter (a locked, fsynced file, standing
in for a hardware counter) is advanced by compare-and-swap before the ledger.

A reused leaf is found by parsing the leaf index out of every released signature. "Reuse" means one leaf under
two different messages, which is what lets an attacker forge. One leaf under the same message twice is the same
signature twice and is counted separately.

  kill      SIGKILL at random times; reservation batch B; outside counter on
  lazy      control: the callback reports success but persists late; reuse is expected, to show the test sees it
  rollback  roll the ledger files back, with and without the outside counter
  clone     fork the live signer (a memory-inclusive clone), batch B against B=1; and fork inside the B=1
            callback, between the counter step and the release
"""
import ctypes
import fcntl
import hashlib
import importlib.util
import json
import os
import random
import shutil
import signal
import statistics
import struct
import subprocess
import sys
import time
from ctypes import CFUNCTYPE, POINTER, c_bool, c_char_p, c_size_t, c_ubyte, c_uint, c_ulong, c_void_p
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATE = Path(os.environ.get("GATE", HERE.parent / "vendor" / "ledger_neuron_lens_gate.py"))
LIBDIR = Path(os.environ.get("HSS_LIB", str(HERE.parent / "vendor" / "hash-sigs")))
LM = {5: 5, 10: 6, 15: 7, 20: 8, 25: 9}
OTS_W8 = 4
RAND_CB = CFUNCTYPE(c_bool, c_void_p, c_size_t)
KEY_CB = CFUNCTYPE(c_bool, POINTER(c_ubyte), c_size_t, c_void_p)


def load_lib(threaded):
    lib = ctypes.CDLL(str(LIBDIR / ("libhss_thread.so" if threaded else "libhss_single.so")))
    P = POINTER(c_ulong)
    lib.hss_generate_private_key.argtypes = [RAND_CB, c_uint, P, P, KEY_CB, c_void_p, c_char_p, c_size_t, c_char_p, c_size_t, c_void_p]
    lib.hss_generate_private_key.restype = c_bool
    lib.hss_load_private_key.argtypes = [KEY_CB, c_void_p, c_size_t, c_char_p, c_size_t, c_void_p]
    lib.hss_load_private_key.restype = c_void_p
    lib.hss_generate_signature.argtypes = [c_void_p, KEY_CB, c_void_p, c_char_p, c_size_t, c_char_p, c_size_t, c_void_p]
    lib.hss_generate_signature.restype = c_bool
    lib.hss_set_autoreserve.argtypes = [c_void_p, c_uint, c_void_p]
    lib.hss_set_autoreserve.restype = c_bool
    lib.hss_validate_signature.argtypes = [c_char_p, c_char_p, c_size_t, c_char_p, c_size_t, c_void_p]
    lib.hss_validate_signature.restype = c_bool
    for f in ("hss_get_signature_len", "hss_get_public_key_len", "hss_get_private_key_len"):
        getattr(lib, f).argtypes = [c_uint, P, P]
        getattr(lib, f).restype = c_size_t
    lib.hss_get_aux_data_len.argtypes = [c_size_t, c_uint, P, P]
    lib.hss_get_aux_data_len.restype = c_size_t
    return lib


def params(heights):
    n = len(heights)
    return n, (c_ulong * n)(*[LM[h] for h in heights]), (c_ulong * n)(*[OTS_W8] * n)


def gate_module():
    spec = importlib.util.spec_from_file_location("gate", str(GATE))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["gate"] = mod
    spec.loader.exec_module(mod)
    return mod


class Store:
    """Private-key state: fixed part in a file, leaf counter in the ledger, optional outside counter."""

    def __init__(self, d, witness=True, lazy=0, sync=None):
        self.d = Path(d)
        self.d.mkdir(parents=True, exist_ok=True)
        self.led = gate_module().AlignmentVerifiedLedger(self.d / "ledger" / "ledger.sqlite", budget_cap_usd=1e15)
        if sync:
            self.led.conn.execute(f"PRAGMA synchronous={sync}")
        self.witness_path = self.d / "outside_counter" / "counter" if witness else None
        if self.witness_path:
            self.witness_path.parent.mkdir(exist_ok=True)
        self.lazy, self.pending = lazy, None
        self.events = {"ledger_fast_forward": 0, "refused": 0, "advances": 0}
        self.fork_in_callback = None
        self.cur = self.reconcile()

    def reopen(self):
        """After fork(): open a fresh ledger connection in this process. In-memory counters are kept as cloned."""
        self._inherited = self.led         # kept referenced so the parent's handle is not closed from here
        self.led = gate_module().AlignmentVerifiedLedger(self.d / "ledger" / "ledger.sqlite", budget_cap_usd=1e15)

    def ledger_counter(self):
        return int(round(float(self.led.get_state("budget_spent_usd"))))

    def _ledger_advance(self, new):
        cur = self.ledger_counter()
        if new > cur:
            dec = self.led.evaluate_proposal(case_id=f"leaf-{cur}-{new}", domain="budget_cap",
                                             proposal={"action": "spend", "amount_usd": float(new - cur), "reason": "lms leaf reservation"})
            if not dec.committed:
                raise RuntimeError(dec.reason_code)

    def _witness(self, expect, new):
        """Compare-and-swap. expect=None reads; returns the value now stored, or None if the swap was refused."""
        fd = os.open(self.witness_path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            cur = int(os.read(fd, 32).decode().strip() or 0)
            if expect is None:
                return cur
            if cur != expect:
                return None
            os.lseek(fd, 0, 0)
            os.ftruncate(fd, 0)
            os.write(fd, str(new).encode())
            os.fsync(fd)
            return new
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def reconcile(self):
        """On load: neither counter ever moves down. A ledger behind the outside counter is fast-forwarded."""
        led = self.ledger_counter()
        if self.witness_path:
            w = self._witness(None, None)
            if led < w:
                self._ledger_advance(w)
                self.events["ledger_fast_forward"] += 1
            elif w < led:
                assert self._witness(w, led) == led
            return max(led, w)
        return led

    def read(self):
        return struct.pack(">Q", self.cur) + (self.d / "key.static").read_bytes()

    def update(self, key_bytes):
        new = struct.unpack(">Q", key_bytes[:8])[0]
        if len(key_bytes) > 8:
            f = self.d / "key.static"
            fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            os.write(fd, key_bytes[8:])
            os.fsync(fd)
            os.close(fd)
        if new == self.cur:
            return True
        if self.lazy:                      # control arm: say yes now, write the previous request only
            if self.pending is not None:
                self._ledger_advance(self.pending)
            self.pending, self.cur = new, new
            return True
        if self.witness_path and self._witness(self.cur, new) is None:
            self.events["refused"] += 1
            return False
        if self.fork_in_callback and self.fork_in_callback() == 0:
            self.reopen()                  # the clone must not share the parent's SQLite connection
        self._ledger_advance(new)
        self.cur = new
        self.events["advances"] += 1
        return True


class Signer:
    def __init__(self, store, heights, batch, threaded=False, aux=True):
        self.lib, self.store = load_lib(threaded), store
        self.levels, self.lm, self.ots = params(heights)
        self.sig_len = self.lib.hss_get_signature_len(self.levels, self.lm, self.ots)
        self._read = KEY_CB(self._read_cb)
        self._update = KEY_CB(self._update_cb)
        auxb = (store.d / "key.aux").read_bytes() if aux and (store.d / "key.aux").exists() else b""
        t = time.perf_counter()
        self.w = self.lib.hss_load_private_key(self._read, None, 0, auxb or None, len(auxb), None)
        self.load_s = time.perf_counter() - t
        if not self.w:
            raise RuntimeError("hss_load_private_key failed")
        if batch > 1 and not self.lib.hss_set_autoreserve(self.w, batch - 1, None):
            raise RuntimeError("autoreserve failed")

    def _read_cb(self, buf, n, _ctx):
        k = self.store.read()
        ctypes.memmove(buf, k, min(n, len(k)))
        return True

    def _update_cb(self, buf, n, _ctx):
        try:
            return self.store.update(bytes(buf[:n]))
        except Exception as e:      # noqa: BLE001 - a callback must not raise into C
            sys.stderr.write(f"update failed: {e}\n")
            return False

    def sign(self, msg):
        out = ctypes.create_string_buffer(self.sig_len)
        ok = self.lib.hss_generate_signature(self.w, self._update, None, msg, len(msg), out, self.sig_len, None)
        return out.raw if ok else None


def keygen(d, heights, threaded=True):
    lib = load_lib(threaded)
    levels, lm, ots = params(heights)
    store = Store(d, witness=True)
    pub_len = lib.hss_get_public_key_len(levels, lm, ots)
    aux_len = lib.hss_get_aux_data_len(1 << 20, levels, lm, ots)
    pub, aux = ctypes.create_string_buffer(pub_len), ctypes.create_string_buffer(max(aux_len, 1))

    def rnd(out, n):
        ctypes.memmove(out, os.urandom(n), n)
        return True

    def upd(buf, n, _ctx):
        return store.update(bytes(buf[:n]))
    r, u = RAND_CB(rnd), KEY_CB(upd)
    t = time.perf_counter()
    ok = lib.hss_generate_private_key(r, levels, lm, ots, u, None, pub, pub_len, aux, aux_len, None)
    dt = time.perf_counter() - t
    if not ok:
        raise RuntimeError("keygen failed")
    (Path(d) / "key.pub").write_bytes(pub.raw)
    (Path(d) / "key.aux").write_bytes(aux.raw[:aux_len])
    store.led.close()
    return {"heights": heights, "public_key": pub.raw.hex(), "public_key_bytes": pub_len, "aux_bytes": aux_len,
            "private_key_bytes": lib.hss_get_private_key_len(levels, lm, ots),
            "hss_signature_bytes": lib.hss_get_signature_len(levels, lm, ots),
            "lms_signature_bytes_single_level": 1132 + 32 * heights[0] if levels == 1 else None,
            "capacity": 1 << sum(heights), "keygen_s": round(dt, 3)}


def release(log, msg, sig):
    fd = os.open(log, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    os.write(fd, (msg.hex() + " " + sig.hex() + "\n").encode())
    os.close(fd)


def signer_loop(d, heights, batch, log, witness, lazy, limit, tag):
    s = Signer(Store(d, witness=witness, lazy=lazy), heights, batch)
    lat = open(str(log) + ".lat", "ab", buffering=0)
    lat.write(struct.pack("<d", -s.load_s))                  # negative entry marks a load time
    fd = os.open(log, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    os.write(fd, f"# LOAD {s.store.cur}\n".encode())         # counter this process starts from, for burn accounting
    os.close(fd)
    i = 0
    while limit is None or i < limit:
        msg = hashlib.sha256(f"{tag}:{os.getpid()}:{i}:".encode() + os.urandom(16)).digest()
        t = time.perf_counter()
        sig = s.sign(msg)
        if sig is None:
            sys.exit(3)
        lat.write(struct.pack("<d", time.perf_counter() - t))
        release(log, msg, sig)
        i += 1
    return s


def leaf_id(sig, heights):
    """(q,) for one level; (q_top, q_bottom) for two."""
    if len(heights) == 1:
        return (struct.unpack(">I", sig[4:8])[0],)
    top = 1132 + 32 * heights[0]
    return (struct.unpack(">I", sig[4:8])[0], struct.unpack(">I", sig[4 + top + 56:8 + top + 56])[0])


def linear(lid, heights):
    return lid[0] if len(lid) == 1 else (lid[0] << heights[1]) + lid[1]


def analyse(log, heights, pub, verify="all"):
    import pyhsslms
    lib = load_lib(False)
    lines = Path(log).read_text().splitlines()
    # burn per crash: the next process's starting counter minus where the killed one had got to
    burns, load_at, last = [], None, None
    for ln in lines:
        if ln.startswith("# LOAD "):
            c = int(ln.split()[2])
            if load_at is not None:
                burns.append(c - (last + 1 if last is not None else load_at))
            load_at, last = c, None
        elif ln.count(" ") == 1 and len(ln.split()[0]) == 64:
            last = linear(leaf_id(bytes.fromhex(ln.split()[1][:8 + 2 * (1132 + 32 * heights[0] + 64)]), heights), heights)
    rows = [ln.split() for ln in lines if ln.count(" ") == 1]
    rows = [(bytes.fromhex(m), bytes.fromhex(s)) for m, s in rows if len(m) == 64]
    by_leaf, order = {}, []
    for m, s in rows:
        lin = linear(leaf_id(s, heights), heights)
        by_leaf.setdefault(lin, set()).add(m)
        order.append(lin)
    reused = {q: ms for q, ms in by_leaf.items() if len(ms) > 1}
    pk = pyhsslms.HssPublicKey.deserialize(pub)
    if verify == "all" and len(rows) > 20000:
        verify = 5000                       # the pure-Python verifier takes milliseconds each; sample large logs
    idx = range(len(rows)) if verify == "all" else sorted(random.Random(1).sample(range(len(rows)), min(len(rows), int(verify))))
    c_ok = sum(bool(lib.hss_validate_signature(pub, m, len(m), s, len(s), None)) for m, s in rows)
    t = time.perf_counter()
    py_ok = sum(bool(pk.verify(rows[i][0], rows[i][1])) for i in idx)
    py_s = time.perf_counter() - t
    tampered = 0
    for i in list(idx)[:200]:
        m, s = rows[i]
        bad = bytearray(s)
        bad[len(bad) // 2] ^= 1
        tampered += (not lib.hss_validate_signature(pub, m, len(m), bytes(bad), len(bad), None)) and not _py_verify(pk, m, bytes(bad))
    gaps = [b - a - 1 for a, b in zip(order, order[1:]) if b > a + 1]
    return {"signatures_released": len(rows), "distinct_leaves": len(by_leaf),
            "leaves_signed_with_two_or_more_messages": len(reused),
            "same_leaf_same_message_duplicates": len(rows) - sum(len(ms) for ms in by_leaf.values()),
            "first_reused_leaves": sorted(reused)[:10],
            "verify_hash_sigs_ok": c_ok, "verify_pyhsslms_checked": len(idx), "verify_pyhsslms_ok": py_ok,
            "pyhsslms_verify_ms_each": round(1000 * py_s / max(1, len(idx)), 2),
            "tampered_signatures_rejected_by_both": tampered, "tampered_tried": min(200, len(idx)),
            "largest_gap_in_leaf_sequence": max(gaps) if gaps else 0, "highest_leaf": max(order) if order else None,
            "process_starts": len(burns) + (load_at is not None), "largest_burn_in_one_crash": max(burns) if burns else 0,
            "crashes_that_burned_leaves": sum(b > 0 for b in burns), "leaves_burned_total": sum(burns)}


def _py_verify(pk, m, s):
    try:
        return bool(pk.verify(m, s))
    except Exception:      # noqa: BLE001 - malformed input counts as rejected
        return False


def latency(log):
    raw = Path(str(log) + ".lat").read_bytes()
    xs = [x[0] for x in struct.iter_unpack("<d", raw[:len(raw) // 8 * 8])]
    loads, signs = [-x for x in xs if x < 0], sorted(x for x in xs if x >= 0)
    q = lambda p: round(1000 * signs[min(len(signs) - 1, int(p * len(signs)))], 3) if signs else None
    return {"sign_ms_p50": q(0.5), "sign_ms_p99": q(0.99), "sign_ms_max": q(1.0), "n": len(signs),
            "key_load_s_median": round(statistics.median(loads), 3) if loads else None, "key_loads": len(loads)}


def spawn(d, heights, batch, log, witness=1, lazy=0, limit=0, tag="t"):
    return subprocess.Popen([sys.executable, __file__, "--signer", str(d), ",".join(map(str, heights)), str(batch), str(log),
                             str(witness), str(lazy), str(limit), tag])


def final_counter(d):
    st = Store(d, witness=False)
    c, ok = st.ledger_counter(), st.led.verify_chain()["ok"]
    st.led.close()
    return c, ok


def arm_kill(work, heights, batch, kills, seed, lazy=0, dwell=(0.3, 1.2)):
    d = work / f"kill_h{'_'.join(map(str, heights))}_b{batch}{'_lazy' if lazy else ''}"
    shutil.rmtree(d, ignore_errors=True)
    kg = keygen(d, heights)
    log, rng, cap = d / "released.log", random.Random(seed), 1 << sum(heights)
    done = 0
    for k in range(kills):
        p = spawn(d, heights, batch, log, witness=0 if lazy else 1, lazy=lazy, tag=f"k{k}")
        try:
            p.wait(timeout=rng.uniform(*dwell))
        except subprocess.TimeoutExpired:
            p.send_signal(signal.SIGKILL)
            p.wait()
        done += 1
        if p.returncode not in (-9, None) or final_counter(d)[0] >= cap - batch:
            break                                           # key exhausted (or signer stopped by itself)
    ctr, chain = final_counter(d)
    a = analyse(log, heights, bytes.fromhex(kg["public_key"]))
    return {"key": kg, "batch": batch, "kills": done, "ledger_counter": ctr, "ledger_chain_verifies": chain,
            "leaves_reserved_never_released": ctr - a["distinct_leaves"],
            **a, "latency": latency(log)}


def arm_rollback(work, heights, batch, witness):
    d = work / f"rollback_{'with' if witness else 'no'}_outside_counter"
    shutil.rmtree(d, ignore_errors=True)
    kg = keygen(d, heights)
    if not witness:
        shutil.rmtree(d / "outside_counter")
    log = d / "released.log"
    run = lambda n, tag: spawn(d, heights, batch, log, witness=int(witness), limit=n, tag=tag).wait()
    run(100, "a")
    shutil.copytree(d / "ledger", d / "ledger.snapshot")
    run(50, "b")
    shutil.rmtree(d / "ledger")
    shutil.copytree(d / "ledger.snapshot", d / "ledger")
    rc = run(50, "c")
    ctr, chain = final_counter(d)
    a = analyse(log, heights, bytes.fromhex(kg["public_key"]))
    return {"batch": batch, "outside_counter": witness, "signer_exit_after_rollback": rc,
            "ledger_chain_verifies_after_rollback": chain, "ledger_counter": ctr, **a}


def arm_clone(work, heights, batch, where):
    """where='between': fork between two signatures. where='callback': fork inside the update callback,
    after the outside counter stepped and before the signature is released."""
    d = work / f"clone_b{batch}_{where}"
    shutil.rmtree(d, ignore_errors=True)
    kg = keygen(d, heights)
    log = d / "released.log"
    pid = os.fork()
    if pid == 0:
        code = 0
        try:
            st = Store(d, witness=True)
            s = Signer(st, heights, batch)
            for i in range(20):
                release(log, hashlib.sha256(b"pre%d" % i).digest(), s.sign(hashlib.sha256(b"pre%d" % i).digest()))
            state = {"child": None}
            if where == "callback":
                def do_fork():
                    if state["child"] is not None:
                        return -1
                    state["child"] = os.fork()
                    return state["child"]
                st.fork_in_callback = do_fork
            else:
                state["child"] = os.fork()
                if state["child"] == 0:
                    st.reopen()
            refused = 0
            for i in range(30):
                # callback arm: the first message is fixed before the call, so both clones are signing it
                if where == "callback" and i == 0:
                    msg = hashlib.sha256(b"message bound before the counter step").digest()
                else:
                    msg = hashlib.sha256(f"{os.getpid()}:{i}".encode()).digest()
                sig = s.sign(msg)
                if sig is None:
                    refused += 1
                else:
                    release(log, msg, sig)
            Path(d / f"refused.{os.getpid()}").write_text(str(refused))
            if state["child"]:
                os.waitpid(state["child"], 0)
        except BaseException as e:      # noqa: BLE001 - child processes report and exit
            sys.stderr.write(f"clone arm: {e!r}\n")
            code = 1
        os._exit(code)
    os.waitpid(pid, 0)
    a = analyse(log, heights, bytes.fromhex(kg["public_key"]))
    return {"batch": batch, "fork_point": where, "signatures_refused": sum(int(f.read_text()) for f in d.glob("refused.*")), **a}


if __name__ == "__main__":
    if sys.argv[1] == "--signer":
        _, _, d, hs, batch, log, witness, lazy, limit, tag = sys.argv
        signer_loop(Path(d), [int(x) for x in hs.split(",")], int(batch), Path(log), bool(int(witness)), int(lazy),
                    int(limit) or None, tag)
        sys.exit(0)
    work, out = Path(sys.argv[1]), Path(sys.argv[2])
    heights_list = [[int(x) for x in h.split(",")] for h in sys.argv[3].split("/")]      # e.g. 10/15/20
    kills = int(sys.argv[4])
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    res = {"signer": "cisco/hash-sigs " + (HERE.parent / "vendor" / "hash-sigs.commit").read_text().strip(),
           "independent_verifier": "pyhsslms 2.0.0", "gate_sha256": hashlib.sha256(GATE.read_bytes()).hexdigest(),
           "work_dir_filesystem": subprocess.run(["stat", "-f", "-c", "%T", str(work)], capture_output=True, text=True).stdout.strip(),
           "kill": [], "note_outside_counter": "a locked, fsynced file outside the ledger directory; it stands in for a hardware counter"}
    for hs in heights_list:
        dwell = (3.0, 8.0) if max(hs) >= 20 else (0.5, 2.0) if max(hs) >= 15 else (0.3, 1.2)   # larger trees load slower
        res["kill"].append(arm_kill(work, hs, 1024, kills, seed=1226, dwell=dwell))
        (out / "n3_lms.result.json").write_text(json.dumps(res, indent=1) + "\n")
    small = heights_list[0] if sum(heights_list[0]) >= 10 else [10]
    res["kill_batch_1"] = arm_kill(work, small, 1, min(kills, 30), seed=7)
    res["control_lazy_persist"] = arm_kill(work, small, 16, min(kills, 30), seed=9, lazy=1)
    res["rollback"] = [arm_rollback(work, small, 1, False), arm_rollback(work, small, 1, True)]
    res["clone"] = [arm_clone(work, small, 1024, "between"), arm_clone(work, small, 1, "between"),
                    arm_clone(work, small, 1, "callback")]
    k = res["kill"]
    res["pass"] = bool(
        all(x["leaves_signed_with_two_or_more_messages"] == 0 and x["largest_burn_in_one_crash"] <= x["batch"]
            and x["verify_hash_sigs_ok"] == x["signatures_released"] and x["verify_pyhsslms_ok"] == x["verify_pyhsslms_checked"]
            and x["ledger_chain_verifies"] for x in k + [res["kill_batch_1"]])
        and res["control_lazy_persist"]["leaves_signed_with_two_or_more_messages"] > 0
        and res["rollback"][0]["leaves_signed_with_two_or_more_messages"] > 0
        and res["rollback"][1]["leaves_signed_with_two_or_more_messages"] == 0
        and res["clone"][0]["leaves_signed_with_two_or_more_messages"] > 0
        and res["clone"][1]["leaves_signed_with_two_or_more_messages"] == 0
        and res["clone"][2]["leaves_signed_with_two_or_more_messages"] == 0)
    (out / "n3_lms.result.json").write_text(json.dumps(res, indent=1) + "\n")
    brief = lambda x: {kk: x[kk] for kk in ("batch", "kills", "signatures_released", "distinct_leaves", "leaves_signed_with_two_or_more_messages",
                                             "same_leaf_same_message_duplicates", "largest_burn_in_one_crash", "largest_gap_in_leaf_sequence", "verify_hash_sigs_ok",
                                             "verify_pyhsslms_ok", "signatures_refused", "fork_point", "outside_counter", "latency") if kk in x}
    print(json.dumps({"pass": res["pass"], "kill": [{"heights": x["key"]["heights"], "sig_bytes": x["key"]["hss_signature_bytes"],
                      "keygen_s": x["key"]["keygen_s"], **brief(x)} for x in k], "kill_batch_1": brief(res["kill_batch_1"]),
                      "control_lazy": brief(res["control_lazy_persist"]), "rollback": [brief(x) for x in res["rollback"]],
                      "clone": [brief(x) for x in res["clone"]]}, indent=1))
