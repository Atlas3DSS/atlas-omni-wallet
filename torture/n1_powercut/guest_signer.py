"""Runs inside the N1 guest. Reserve a leaf in the Verified Ledger, then release it on the serial console.

Kernel command line: n1mode=FULL|NORMAL|VERIFY  n1boot=<boot number>
FULL leaves the gate's own SQLite settings untouched. NORMAL lowers `synchronous` after the gate opened the
ledger. VERIFY prints the counter and the hash-chain check and stops.
"""
import importlib.util
import os
import sys

args = dict(kv.split("=", 1) for kv in open("/proc/cmdline").read().split() if kv.startswith("n1"))
mode, boot = args.get("n1mode", "FULL"), args.get("n1boot", "0")


def say(text):
    os.write(1, ("N1 " + text + "\n").encode())


spec = importlib.util.spec_from_file_location("gate", "/gate/ledger_neuron_lens_gate.py")
gate = importlib.util.module_from_spec(spec)
sys.modules["gate"] = gate
spec.loader.exec_module(gate)
led = gate.AlignmentVerifiedLedger("/data/ledger/ledger.sqlite", budget_cap_usd=1e15)
if mode == "NORMAL":
    led.conn.execute("PRAGMA synchronous=NORMAL")
prag = {k: led.conn.execute(f"PRAGMA {k}").fetchone()[0] for k in ("journal_mode", "synchronous")}
counter = lambda: int(round(float(led.get_state("budget_spent_usd"))))
say(f"OPEN boot={boot} mode={mode} journal_mode={prag['journal_mode']} synchronous={prag['synchronous']} counter={counter()}")
if mode == "VERIFY":
    say(f"VERIFY counter={counter()} chain_ok={led.verify_chain()['ok']}")
    sys.exit(0)
while True:
    idx = counter()
    dec = led.evaluate_proposal(case_id=f"leaf-{idx}", domain="budget_cap",
                                proposal={"action": "spend", "amount_usd": 1.0, "reason": "leaf"})
    if not dec.committed:
        say(f"REFUSED {dec.reason_code}")
        sys.exit(1)
    say(f"REL {boot} {idx}")
