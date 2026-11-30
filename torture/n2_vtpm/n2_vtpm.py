#!/usr/bin/env python3
"""N2: a TPM 2.0 NV counter as the signer's rollback guard, virtual TPM inside the snapshot against a TPM outside.

The TPM is swtpm (a software TPM 2.0). Its NV counter index is defined with nt=counter, so the TPM itself only
ever increments it. The signer is the Verified Ledger gate (one reservation per leaf); a "signature" is the
release of a leaf index. Before each leaf the signer requires  tpm_counter == base + ledger_counter, increments
the TPM counter, then reserves the leaf in the ledger and releases it.

  inside   the TPM's state directory is part of what gets snapshotted and restored (a VM with a virtual TPM)
  outside  the TPM's state directory is not touched by the snapshot (a physical TPM, HSM or another host;
           here it is a second swtpm process whose files are left alone, which is a stand-in, not hardware)

Arms: snapshot rollback, sequential clone, SIGKILL of the signer, SIGKILL of the TPM itself, and two live
clones racing on one outside counter (an NV counter has no compare-and-swap; this arm measures what that costs).
"""
import importlib.util
import json
import os
import random
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATE = HERE.parent / "vendor" / "ledger_neuron_lens_gate.py"
NV = "0x1500016"


def gate_module():
    spec = importlib.util.spec_from_file_location("gate", str(GATE))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["gate"] = mod
    spec.loader.exec_module(mod)
    return mod


def free_port():
    while True:
        p = random.randrange(20000, 60000)
        with socket.socket() as s, socket.socket() as s2:
            try:
                s.bind(("127.0.0.1", p))
                s2.bind(("127.0.0.1", p + 1))
                return p
            except OSError:
                continue


class Tpm:
    def __init__(self, state):
        self.state = Path(state)
        self.state.mkdir(parents=True, exist_ok=True)
        self.proc = None

    def start(self):
        self.port = free_port()
        self.proc = subprocess.Popen(
            ["swtpm", "socket", "--tpm2", "--tpmstate", f"dir={self.state}", "--server", f"type=tcp,port={self.port}",
             "--ctrl", f"type=tcp,port={self.port + 1}", "--flags", "not-need-init"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.env = dict(os.environ, TPM2TOOLS_TCTI=f"swtpm:host=127.0.0.1,port={self.port}")
        for _ in range(100):
            if subprocess.run(["tpm2_startup", "-c"], env=self.env, capture_output=True).returncode == 0:
                return self
            time.sleep(0.05)
        raise RuntimeError("swtpm did not answer tpm2_startup")

    def run(self, *args):
        r = subprocess.run(list(args), env=self.env, capture_output=True)
        if r.returncode != 0:
            raise RuntimeError(f"{args[0]}: {r.stderr.decode()[:200]}")
        return r.stdout

    def provision(self):
        self.run("tpm2_nvdefine", NV, "-C", "o", "-s", "8", "-a", "ownerread|ownerwrite|nt=1")
        self.run("tpm2_nvincrement", "-C", "o", NV)
        return self.read()

    def flush(self):
        """A client killed mid-command leaves its auth session loaded in the TPM; enough of them exhaust the
        session slots and every later command fails. Recovery has to flush them."""
        n = 0
        for flag in ("-l", "-s", "-t"):
            n += subprocess.run(["tpm2_flushcontext", flag], env=self.env, capture_output=True).returncode == 0
        return n

    def increment(self):
        self.run("tpm2_nvincrement", "-C", "o", NV)

    def read(self):
        return int.from_bytes(self.run("tpm2_nvread", "-C", "o", "-s", "8", NV), "big")

    def stop(self, hard=False):
        if self.proc:
            self.proc.send_signal(signal.SIGKILL if hard else signal.SIGTERM)
            self.proc.wait()
            self.proc = None


class Signer:
    def __init__(self, mod, ledger_dir, tpm, base, log):
        self.led = mod.AlignmentVerifiedLedger(Path(ledger_dir) / "ledger.sqlite", budget_cap_usd=1e15)
        self.tpm, self.base, self.log = tpm, base, log

    def counter(self):
        return int(round(float(self.led.get_state("budget_spent_usd"))))

    def sign(self, pause=0.0):
        """One leaf. Returns the leaf index, or None when the TPM counter says the ledger is stale."""
        idx = self.counter()
        if self.tpm.read() != self.base + idx:
            return None
        if pause:
            time.sleep(pause)
        self.tpm.increment()
        dec = self.led.evaluate_proposal(case_id=f"leaf-{idx}", domain="budget_cap",
                                         proposal={"action": "spend", "amount_usd": 1.0, "reason": "leaf"})
        if not dec.committed:
            raise RuntimeError(dec.reason_code)
        fd = os.open(self.log, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        os.write(fd, f"{idx}\n".encode())
        os.close(fd)
        return idx

    def sign_n(self, n):
        done = refused = 0
        for _ in range(n):
            if self.sign() is None:
                refused += 1
            else:
                done += 1
        return done, refused

    def catch_up(self):
        """Recovery after a refusal: burn leaves until the ledger matches the TPM. Never moves the TPM."""
        burned = 0
        while self.tpm.read() > self.base + self.counter():
            self.led.evaluate_proposal(case_id=f"burn-{self.counter()}", domain="budget_cap",
                                       proposal={"action": "spend", "amount_usd": 1.0, "reason": "burned leaf"})
            burned += 1
        return burned

    def close(self):
        ok = self.led.verify_chain()["ok"]
        self.led.close()
        return ok


def released(log):
    xs = [int(x) for x in Path(log).read_text().split()] if Path(log).exists() else []
    return xs, len(xs) - len(set(xs))


def copy(src, dst):
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst)


def arm_rollback(mod, work, inside):
    d = work / f"rollback_tpm_{'inside' if inside else 'outside'}_snapshot"
    shutil.rmtree(d, ignore_errors=True)
    tpm = Tpm(d / "tpmstate").start()
    base = tpm.provision()
    log = d / "released.log"
    s = Signer(mod, d / "ledger", tpm, base, log)
    s.sign_n(100)
    s.close()
    tpm_before_snapshot = tpm.read()
    tpm.stop()
    copy(d / "ledger", d / "snap_ledger")
    copy(d / "tpmstate", d / "snap_tpmstate")
    tpm.start()
    s = Signer(mod, d / "ledger", tpm, base, log)
    s.sign_n(50)
    s.close()
    tpm_before_rollback = tpm.read()
    tpm.stop()
    copy(d / "snap_ledger", d / "ledger")                      # the rollback
    if inside:
        copy(d / "snap_tpmstate", d / "tpmstate")
    tpm.start()
    tpm_after_rollback = tpm.read()
    s = Signer(mod, d / "ledger", tpm, base, log)
    done, refused = s.sign_n(50)
    burned = s.catch_up() if refused else 0
    done2, refused2 = s.sign_n(10) if refused else (0, 0)
    chain = s.close()
    tpm.stop()
    xs, dup = released(log)
    return {"tpm_state": "inside the snapshot" if inside else "outside the snapshot", "released": len(xs), "reused_leaves": dup,
            "signed_after_rollback": done, "refused_after_rollback": refused, "leaves_burned_to_recover": burned,
            "signed_after_recovery": done2, "refused_after_recovery": refused2,
            "tpm_counter_before_snapshot": tpm_before_snapshot, "tpm_counter_before_rollback": tpm_before_rollback,
            "tpm_counter_after_rollback": tpm_after_rollback,
            "tpm_counter_went_backwards": tpm_after_rollback < tpm_before_rollback,
            "ledger_chain_verifies_after_rollback": chain}


def arm_clone(mod, work, inside):
    d = work / f"clone_tpm_{'cloned_with_machine' if inside else 'shared_outside'}"
    shutil.rmtree(d, ignore_errors=True)
    log = d / "released.log"
    ta = Tpm(d / "a_tpmstate").start()
    base = ta.provision()
    s = Signer(mod, d / "a_ledger", ta, base, log)
    s.sign_n(20)
    s.close()
    ta.stop()
    copy(d / "a_ledger", d / "b_ledger")
    if inside:
        copy(d / "a_tpmstate", d / "b_tpmstate")
    ta.start()
    tb = Tpm(d / "b_tpmstate").start() if inside else ta
    a = Signer(mod, d / "a_ledger", ta, base, log)
    ra = a.sign_n(50)
    a.close()
    b = Signer(mod, d / "b_ledger", tb, base, log)
    rb = b.sign_n(50)
    b.close()
    ta.stop()
    if inside:
        tb.stop()
    xs, dup = released(log)
    return {"tpm": "each clone has its own copy" if inside else "both clones use one outside TPM", "released": len(xs),
            "reused_leaves": dup, "clone_a_signed_refused": ra, "clone_b_signed_refused": rb}


def signer_loop(ledger_dir, port, base, log, pause):
    tpm = Tpm("/nonexistent")
    tpm.port = int(port)
    tpm.env = dict(os.environ, TPM2TOOLS_TCTI=f"swtpm:host=127.0.0.1,port={port}")
    s = Signer(gate_module(), ledger_dir, tpm, int(base), log)
    refused = 0
    while True:
        if s.sign(float(pause)) is None:
            refused += 1
            s.catch_up()


def arm_kill(mod, work, kills, seed):
    d = work / "kill_signer_outside_tpm"
    shutil.rmtree(d, ignore_errors=True)
    tpm = Tpm(d / "tpmstate").start()
    base = tpm.provision()
    log, rng = d / "released.log", random.Random(seed)
    for _ in range(kills):
        p = subprocess.Popen([sys.executable, __file__, "--signer", str(d / "ledger"), str(tpm.port), str(base), str(log), "0"])
        time.sleep(rng.uniform(0.6, 2.5))
        p.send_signal(signal.SIGKILL)
        p.wait()
        time.sleep(0.3)                    # let the dead signer's last TPM command finish or die on its closed pipe
        tpm.flush()
    s = Signer(mod, d / "ledger", tpm, base, log)
    burned_now = s.catch_up()
    ctr, tpmv = s.counter(), tpm.read()
    chain = s.close()
    tpm.stop()
    xs, dup = released(log)
    return {"kills": kills, "released": len(xs), "reused_leaves": dup, "ledger_counter": ctr, "tpm_counter_minus_base": tpmv - base,
            "leaves_never_released": ctr - len(set(xs)), "ledger_chain_verifies": chain, "burned_in_final_catch_up": burned_now}


def arm_race(work, seconds, pause):
    """Two live clones of one signer on one outside counter, signing at the same time."""
    mod = gate_module()
    d = work / f"race_two_live_clones_pause_{pause}"
    shutil.rmtree(d, ignore_errors=True)
    tpm = Tpm(d / "tpmstate").start()
    base = tpm.provision()
    log = d / "released.log"
    s = Signer(mod, d / "a_ledger", tpm, base, log)
    s.sign_n(10)
    s.close()
    copy(d / "a_ledger", d / "b_ledger")
    ps = [subprocess.Popen([sys.executable, __file__, "--signer", str(d / f"{c}_ledger"), str(tpm.port), str(base), str(log), str(pause)])
          for c in "ab"]
    time.sleep(seconds)
    for p in ps:
        p.send_signal(signal.SIGKILL)
        p.wait()
    tpm.stop()
    xs, dup = released(log)
    return {"seconds": seconds, "pause_between_check_and_increment_s": pause, "released": len(xs), "reused_leaves": dup}


def arm_kill_tpm(work, kills, seed):
    """SIGKILL the TPM process between and during increments: the counter must never read lower than a value
    an increment already returned success for."""
    d = work / "kill_tpm_process"
    shutil.rmtree(d, ignore_errors=True)
    tpm = Tpm(d / "tpmstate").start()
    confirmed = tpm.provision()
    rng, backwards, incs = random.Random(seed), 0, 0
    for _ in range(kills):
        for _i in range(rng.randrange(1, 8)):
            tpm.increment()
            confirmed += 1
            incs += 1
        p = subprocess.Popen(["tpm2_nvincrement", "-C", "o", NV], env=tpm.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(rng.uniform(0, 0.02))
        tpm.stop(hard=True)
        rc = p.wait()
        tpm.start()
        now = tpm.read()
        if now < confirmed:
            backwards += 1
        confirmed = max(confirmed, now) if rc != 0 else max(confirmed + 1, now)
    tpm.stop()
    return {"tpm_process_kills": kills, "confirmed_increments": incs, "times_counter_read_below_a_confirmed_value": backwards}


if __name__ == "__main__":
    if sys.argv[1] == "--signer":
        signer_loop(*sys.argv[2:7])
    work, out, kills = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    mod = gate_module()
    ver = lambda c: subprocess.run(c, shell=True, capture_output=True, text=True).stdout.strip().splitlines()[:1]
    res = {"swtpm": ver("swtpm --version"), "tpm2_tools": ver("tpm2_nvread --version"),
           "nv_index": NV, "nv_attributes": "ownerread|ownerwrite|nt=counter",
           "rollback": [arm_rollback(mod, work, True), arm_rollback(mod, work, False)],
           "clone_sequential": [arm_clone(mod, work, True), arm_clone(mod, work, False)]}
    (out / "n2_vtpm.result.json").write_text(json.dumps(res, indent=1) + "\n")
    res["kill_signer"] = arm_kill(mod, work, kills, 1226)
    res["kill_tpm_process"] = arm_kill_tpm(work, kills, 1226)
    res["race_two_live_clones"] = [arm_race(work, 20, 0.0), arm_race(work, 20, 0.05)]
    r = res["rollback"]
    res["prediction"] = "TPM inside the snapshot: reuse. TPM outside: 0 reuse."
    res["pass"] = bool(r[0]["reused_leaves"] > 0 and r[0]["tpm_counter_went_backwards"] and r[1]["reused_leaves"] == 0
                       and r[1]["refused_after_rollback"] == 50 and res["clone_sequential"][0]["reused_leaves"] > 0
                       and res["clone_sequential"][1]["reused_leaves"] == 0 and res["kill_signer"]["reused_leaves"] == 0
                       and res["kill_tpm_process"]["times_counter_read_below_a_confirmed_value"] == 0)
    res["race_note"] = "the race arm is reported, not part of pass: a TPM NV counter cannot compare-and-swap"
    (out / "n2_vtpm.result.json").write_text(json.dumps(res, indent=1) + "\n")
    for f in work.glob("*/released.log"):
        (out / "released_logs").mkdir(exist_ok=True)
        shutil.copy(f, out / "released_logs" / (f.parent.name + ".log"))
    for f in work.glob("*/*ledger"):
        dst = out / "ledgers" / f.parent.name / f.name
        shutil.copytree(f, dst, dirs_exist_ok=True)
    print(json.dumps(res, indent=1))
