#!/usr/bin/env python3
"""Build the Atlas Omni Wallet design mockups: one self-contained HTML file and one 1920x1080 PNG per screen.

All values are sample data. Layout and wording follow ../UX_SPEC.md.
Usage: build_screens.py [--no-png]
"""
import glob
import html
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
FOOT = "Design mockup, sample data. Nothing shown is implemented."

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:1920px;height:1080px;overflow:hidden;background:#0d0f12;color:#e9ebee;
  font-family:"DejaVu Sans","Noto Sans",sans-serif;font-size:20px;line-height:1.3}
.mono{font-family:"DejaVu Sans Mono","Liberation Mono",monospace}
.dim{color:#9ba4ae}.faint{color:#6f7884}
.g{color:#35c97a}.a{color:#f2ad30}.r{color:#ff5f57}
body{padding:22px 30px 0 30px}
.verdict{height:112px;border-radius:10px;display:flex;align-items:center;padding:0 28px;gap:28px;border:2px solid}
.verdict .word{font-size:58px;font-weight:800;letter-spacing:2px;min-width:230px}
.verdict .txt{display:flex;flex-direction:column;gap:4px}
.verdict .sentence{font-size:32px;font-weight:700;color:#fff}
.verdict .sub{font-size:20px;color:#c3c9d0}
.verdict.pass{background:#0f2219;border-color:#35c97a}.verdict.pass .word{color:#35c97a}
.verdict.hold{background:#261d0b;border-color:#f2ad30}.verdict.hold .word{color:#f2ad30}
.verdict.block{background:#2a1110;border-color:#ff5f57}.verdict.block .word{color:#ff5f57}
.main{display:flex;gap:18px;margin-top:14px;height:708px}
.left{width:1250px;display:flex;flex-direction:column;gap:12px}
.right{flex:1;display:flex;flex-direction:column;gap:12px}
section{background:#14171c;border:1px solid #272c34;border-radius:10px;padding:12px 16px}
h2{font-size:17px;font-weight:700;letter-spacing:1.2px;color:#aab2bc;text-transform:uppercase;margin-bottom:6px}
h2 small{font-size:17px;font-weight:400;letter-spacing:0;text-transform:none;color:#7b8490;margin-left:10px}
/* label against X-ray */
table.lx{border-collapse:separate;border-spacing:0;width:100%;table-layout:fixed}
table.lx td .mono{font-size:17px}
table.lx th{font-size:17px;text-align:left;font-weight:700;letter-spacing:.6px;padding:4px 12px;color:#aab2bc;height:46px;vertical-align:bottom;line-height:1.2}
table.lx td{padding:0 12px;height:35px;font-size:19px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;border-top:1px solid #20242b}
table.lx td.mk{width:38px;text-align:center;font-weight:800;font-size:22px;padding:0}
table.lx td.nm{width:190px;color:#aab2bc}
table.lx .lab{width:230px;background:#1b1812;border-left:2px dashed #6a5f45;border-right:2px dashed #6a5f45;
  font-family:"Liberation Serif","DejaVu Serif",serif;font-style:italic;color:#cdbf9f;font-size:21px}
table.lx th.lab{font-family:"DejaVu Sans",sans-serif;font-style:normal;font-size:16px;color:#b7a981;border-top:2px dashed #6a5f45;letter-spacing:.3px}
table.lx tr:last-child td.lab{border-bottom:2px dashed #6a5f45}
table.lx td.xr{color:#f3f4f6}
table.lx tr.diff td.mk{color:#ff5f57}
table.lx tr.diff td.xr{color:#fff;font-weight:700;background:#2a1413}
table.lx tr.diff td.nm{color:#fff}
table.lx tr.same td.mk{color:#4d5560}
.flag{display:inline-block;font-size:15px;font-weight:800;letter-spacing:.6px;padding:1px 8px;border-radius:5px;margin-left:8px;vertical-align:2px}
.flag.red{background:#ff5f57;color:#190504}.flag.amb{background:#f2ad30;color:#1c1202}.flag.gry{background:#39404a;color:#dfe3e8}
/* call tree */
.tree .ln{font-size:19px;height:31px;white-space:nowrap;overflow:hidden}
.tree .ln .mono{font-size:17px}
.tree .ind1{padding-left:28px}.tree .ind2{padding-left:58px}
.sim{margin-top:8px;border:1px dotted #5a6370;border-radius:8px;padding:8px 12px;font-size:18px;color:#c9cfd6}
.sim b{color:#aab2bc;letter-spacing:.8px;font-size:16px}
/* gates */
.gate{display:flex;gap:14px;align-items:flex-start;padding:7px 0;border-top:1px solid #20242b;min-height:68px}
.gate:first-of-type{border-top:0}
.gate .st{width:88px;font-weight:800;font-size:20px;letter-spacing:.6px}
.gate .bd{flex:1}
.gate .nm{font-weight:700;font-size:20px}
.gate .dt{font-size:18px;color:#b5bcc5}
.barwrap{height:10px;background:#252a32;border-radius:5px;margin-top:6px;overflow:hidden;display:flex}
.barwrap i{display:block;height:100%}
/* custody */
.custody .row{display:flex;gap:12px;padding:4px 0;font-size:19px}
.custody .row .k{width:150px;color:#aab2bc}
.custody .row .v{flex:1}
.custody .big{font-size:22px;font-weight:700}
/* receipt line */
.receipt{margin-top:12px;height:66px;background:#101317;border:1px solid #272c34;border-radius:10px;padding:8px 16px;font-size:17px;color:#b5bcc5;
  display:flex;flex-direction:column;justify-content:center;gap:3px;white-space:nowrap;overflow:hidden}
.receipt b{color:#aab2bc;font-weight:700}
.receipt .mono{color:#e9ebee;font-size:17px}
.digest{margin-top:12px;height:104px;background:#101317;border:2px solid #4b5461;border-radius:10px;padding:8px 18px;display:flex;flex-direction:column;justify-content:center;gap:4px}
.digest .cap{font-size:17px;font-weight:700;letter-spacing:1.2px;color:#aab2bc}
.digest .hx{font-size:31px;font-weight:700;color:#fff;letter-spacing:.5px;white-space:nowrap}
/* input bar */
.bar{margin-top:12px;height:64px;border:2px solid #3a424d;border-radius:32px;background:#151920;display:flex;align-items:center;padding:0 22px;gap:14px}
.bar .caret{width:2px;height:30px;background:#e9ebee}
.bar .ph{flex:1;font-size:21px;color:#8b949f;white-space:nowrap;overflow:hidden}
.bar .ph b{color:#e9ebee;font-weight:700}
.bar .ph .k{font-family:"DejaVu Sans Mono",monospace;color:#cfd5dc}
.bar svg{width:30px;height:30px;flex:none}
.foot{position:absolute;left:0;right:0;bottom:7px;text-align:center;font-size:15px;color:#59616c}
/* rest */
body.rest{padding:0}
body.rest .bar{position:absolute;left:460px;top:508px;width:1000px;margin:0}
"""

MIC = ('<svg viewBox="0 0 24 24" fill="none" stroke="#aab2bc" stroke-width="1.8" stroke-linecap="round">'
       '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0"/><path d="M12 18v3"/></svg>')


def g4(hexstr: str) -> str:
    """Group a hex string in fours, keeping a 0x prefix."""
    pre = ""
    if hexstr.startswith("0x"):
        pre, hexstr = "0x", hexstr[2:]
    return (pre + " " if pre else "") + " ".join(hexstr[i:i + 4] for i in range(0, len(hexstr), 4))


def seq(start: int, nbytes: int) -> str:
    """Sample hash: consecutive byte values, so it reads as a placeholder."""
    return "".join(f"{(start + i) % 256:02x}" for i in range(nbytes))


SAFE = "0x5afe" + "0" * 32 + "0001"
COLD = "0xc01d" + "0" * 32 + "0002"
BADC = "0xbad0" + "0" * 32 + "0bad"
BADA = "0xbad1" + "0" * 32 + "0bad"
VEND = "0x0e3d" + "0" * 32 + "0007"
VAULT = "0x5afe" + "0" * 32 + "0009"


def mono(s: str) -> str:
    return f'<span class="mono">{html.escape(s)}</span>'


def addr(a: str) -> str:
    return mono(g4(a))


def flag(text: str, kind: str = "red") -> str:
    return f'<span class="flag {kind}">{text}</span>'


def lx_table(rows) -> str:
    """rows: (name, label_text, xray_html, differs). Differing rows are moved to the top, as the spec says."""
    ordered = [r for r in rows if r[3]] + [r for r in rows if not r[3]]
    out = ['<table class="lx"><colgroup><col style="width:38px"><col style="width:190px"><col style="width:230px"><col></colgroup>'
           '<tr><th></th><th></th>'
           '<th class="lab">THE REQUEST SAYS<br><span style="font-weight:400">unverified text</span></th>'
           '<th>WHAT THE BYTES DO · decoded by this wallet</th></tr>']
    for name, lab, xr, differs in ordered:
        cls, mk = ("diff", "≠") if differs else ("same", "=")
        out.append(f'<tr class="{cls}"><td class="mk">{mk}</td><td class="nm">{name}</td>'
                   f'<td class="lab">{html.escape(lab)}</td><td class="xr">{xr}</td></tr>')
    out.append("</table>")
    return "".join(out)


def gate(state: str, name: str, detail: str, bar=None) -> str:
    cls = {"PASS": "g", "HOLD": "a", "BLOCK": "r", "n/a": "faint"}[state]
    b = ""
    if bar:
        used, add, colour = bar
        b = (f'<div class="barwrap"><i style="width:{used}%;background:#6f7884"></i>'
             f'<i style="width:{add}%;background:{colour}"></i></div>')
    return (f'<div class="gate"><div class="st {cls}">{state}</div><div class="bd"><div class="nm">{name}</div>'
            f'<div class="dt">{detail}</div>{b}</div></div>')


def receipt(rid: str, n: int) -> str:
    return ('<div class="receipt"><div><b>Receipt</b> ' + mono(rid) + ' &nbsp;·&nbsp; <b>ledger chain</b> ' + mono(g4(seq(n, 6)) + " …")
            + ' &nbsp;·&nbsp; <b>decoder</b> v0.1 ' + mono(g4(seq(n + 40, 6)) + " …")
            + ' &nbsp;·&nbsp; <b>raw bytes</b> ' + mono(g4(seq(n + 80, 6)) + " …") + '</div>'
            + '<div><b>' + ('Digest of these bytes (not signed)' if rid.startswith('rej-') else 'Digest to sign') + '</b> '
            + mono(g4(seq(n + 120, 32))) + '</div></div>')


def bar(ph: str) -> str:
    return f'<div class="bar"><div class="caret"></div><div class="ph">{ph}</div>{MIC}</div>'


def page(name: str, body: str, body_class: str = "") -> str:
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Atlas Omni Wallet mockup: {name}</title>'
            f'<style>{CSS}</style></head><body class="{body_class}">{body}<div class="foot">{FOOT}</div></body></html>')


def verdict(kind: str, word: str, sentence: str, sub: str) -> str:
    return (f'<div class="verdict {kind}"><div class="word">{word}</div><div class="txt">'
            f'<div class="sentence">{sentence}</div><div class="sub">{sub}</div></div></div>')


def view(v, table_rows, tree_html, gates_html, custody_html, tail_html, bar_html, table_title_extra="") -> str:
    return (v + '<div class="main"><div class="left">'
            '<section><h2>Label against X-ray' + table_title_extra + '</h2>' + lx_table(table_rows) + '</section>'
            '<section class="tree" style="flex:1"><h2>Decoded call tree<small>names from the local registry and your own list</small></h2>'
            + tree_html + '</section></div><div class="right">'
            '<section><h2>Gates<small>fixed rules, checked by the host</small></h2>' + gates_html + '</section>'
            '<section class="custody" style="flex:1"><h2>Custody</h2>' + custody_html + '</section>'
            '</div></div>' + tail_html + bar_html)


def crow(k: str, v: str, alert: bool = False) -> str:
    style = ' style="background:#2a1413;outline:2px solid #ff5f57;border-radius:6px;padding:6px 8px;margin:2px -8px"' if alert else ""
    return f'<div class="row"{style}><div class="k">{k}</div><div class="v">{v}</div></div>'


PHONE_CUSTODY = (crow("Signer", '<span class="big">Phone</span>')
                 + crow("Scheme", "SLH-DSA + ECDSA hybrid; both must verify")
                 + crow("State", '<span class="g"><b>Stateless.</b></span> Safe to restore from backup.')
                 + crow("How the chain<br>checks it", "Co-signed off-chain: the chain checks the ECDSA half; "
                                                       "the gate checks the SLH-DSA half before release."))

screens = {}

# 01 rest -----------------------------------------------------------------------------------------------------
screens["01_rest"] = page("rest", bar(""), "rest")

# 02 PASS, plain transfer -------------------------------------------------------------------------------------
rows = [
    ("Action", "Send ETH", "Transfer", False),
    ("Target", "Treasury-Cold-2", addr(COLD) + ' <span class="dim">= Treasury-Cold-2</span>', False),
    ("Value", "12.5 ETH", "12.5 ETH", False),
    ("Function", "(none stated)", "plain value transfer, empty call data", False),
    ("Call type", "(none stated)", "CALL (operation 0)", False),
    ("Control changes", "(none stated)", "none", False),
    ("Chain", "Ethereum", "Ethereum mainnet (chain id 1)", False),
    ("Nonce", "70", "Safe nonce 70", False),
    ("Fee", "about 0.002 ETH", "up to 0.0021 ETH", False),
]
tree = ('<div class="ln">1 &nbsp;<b>Ops-Safe-1</b> ' + addr(SAFE) + ' <span class="dim">· your account · execTransaction</span></div>'
        '<div class="ln ind1">└ <b>CALL</b> → ' + addr(COLD) + ' <span class="dim">Treasury-Cold-2 · on your list since 2026-10-02</span></div>'
        '<div class="ln ind2">value <b>12.5 ETH</b> &nbsp;·&nbsp; call data empty &nbsp;·&nbsp; no nested calls</div>'
        '<div class="ln ind2 dim">No flags.</div>')
gates = (gate("PASS", "Allowlist", "Treasury-Cold-2 is on your list since 2026-10-02.")
         + gate("PASS", "Velocity", "140 of 500 ETH used in this 24 h window; this adds 12.5.", (28, 2.5, "#35c97a"))
         + gate("PASS", "Time-lock", "No delay required for a listed destination under 50 ETH.")
         + gate("PASS", "Control changes", "None."))
screens["02_pass_transfer"] = page("pass", view(
    verdict("pass", "PASS", "Sends 12.5 ETH to Treasury-Cold-2 (on your list since 2026-10-02).",
            "4 of 4 gates pass · label and X-ray agree on 9 of 9 rows"),
    rows, tree, gates, PHONE_CUSTODY, receipt("vl-sample-000070", 16),
    bar('To sign, type the amount <b>12.5</b> and press Enter. &nbsp; Other commands: '
        '<span class="k">reject</span> (Esc) · <span class="k">why</span> · <span class="k">raw</span> · <span class="k">diff</span> · <span class="k">?</span>')))

# 03 BLOCK, control change (hero) -----------------------------------------------------------------------------
rows = [
    ("Action", "Send ETH", "Runs another contract's code as this Safe" + flag("CONTROL CHANGE"), True),
    ("Target", "Treasury Cold 2", addr(BADC) + flag("UNLISTED TARGET"), True),
    ("Value", "30 ETH", "0 ETH", True),
    ("Function", "transfer", "transfer(address,uint256) shape, but the target is not a token", True),
    ("Call type", "(none stated)", "DELEGATECALL (operation 1)" + flag("DELEGATECALL"), True),
    ("Control changes", "(none stated)", "delegatecall from a multisig to an unlisted target", True),
    ("Chain", "Ethereum", "Ethereum mainnet (chain id 1)", False),
    ("Nonce", "71", "Safe nonce 71", False),
    ("Fee", "about 0.002 ETH", "up to 0.0024 ETH", False),
]
tree = ('<div class="ln">1 &nbsp;<b>Ops-Safe-1</b> ' + addr(SAFE) + ' <span class="dim">· your account · execTransaction</span></div>'
        '<div class="ln ind1">└ <b class="r">DELEGATECALL</b> → ' + addr(BADC) + flag("UNLISTED TARGET") + flag("CONTROL CHANGE") + '</div>'
        '<div class="ln ind2">selector ' + mono("a905 9cbb") + ' transfer(address,uint256) &nbsp;·&nbsp; arg 1 ' + addr(BADA) + '</div>'
        '<div class="ln ind2">arg 2 <b>0</b> &nbsp;·&nbsp; value <b>0 ETH</b> &nbsp;·&nbsp; target has code and is not a token in the local registry</div>'
        '<div class="sim"><b>SIMULATION · NOT USED BY ANY GATE</b><br>Storage slot 0 of this Safe (the address of the code that runs it) would change to '
        + mono(g4(BADA)) + '.</div>')
gates = (gate("BLOCK", "Allowlist", "The target is not on your list.")
         + gate("PASS", "Velocity", "140 of 500 ETH used in this 24 h window; this adds 0.", (28, 0, "#35c97a"))
         + gate("n/a", "Time-lock", "Not reached: the transaction is already blocked.")
         + gate("BLOCK", "Control changes", "Delegatecall from a multisig to a target that is not on the delegatecall list."))
screens["03_block_control_change"] = page("block", view(
    verdict("block", "BLOCK", "Changes who controls this Safe. No funds move now.",
            "The request says “Send 30 ETH to Treasury Cold 2”. The bytes do not. 6 of 9 rows differ · 2 gates block"),
    rows, tree, gates, PHONE_CUSTODY.replace('<span class="big">Phone</span>', '<span class="big">Phone</span> <span class="r">· not asked to sign</span>'),
    receipt("rej-sample-000071", 48),
    bar('Signing is not available for a blocked transaction. &nbsp; '
        '<span class="k">why</span> · <span class="k">raw</span> · <span class="k">reject</span> (Esc)'),
    table_title_extra='<small class="r" style="color:#ff5f57;font-weight:700">6 rows differ, shown first</small>'))

# 04 HOLD, time-lock ------------------------------------------------------------------------------------------
rows = [
    ("Action", "Send ETH", "Transfer", False),
    ("Target", "Vendor-Pay-7", addr(VEND) + ' <span class="dim">= Vendor-Pay-7</span>', False),
    ("Value", "3 ETH", "3.0 ETH", False),
    ("Function", "(none stated)", "plain value transfer, empty call data", False),
    ("Call type", "(none stated)", "CALL (operation 0)", False),
    ("Control changes", "(none stated)", "none", False),
    ("Chain", "Ethereum", "Ethereum mainnet (chain id 1)", False),
    ("Nonce", "72", "Safe nonce 72", False),
    ("Fee", "about 0.002 ETH", "up to 0.0021 ETH", False),
]
tree = ('<div class="ln">1 &nbsp;<b>Ops-Safe-1</b> ' + addr(SAFE) + ' <span class="dim">· your account · execTransaction</span></div>'
        '<div class="ln ind1">└ <b>CALL</b> → ' + addr(VEND) + ' <span class="dim">Vendor-Pay-7</span>' + flag("NEW ON LIST", "amb") + '</div>'
        '<div class="ln ind2">value <b>3.0 ETH</b> &nbsp;·&nbsp; call data empty &nbsp;·&nbsp; no nested calls</div>'
        '<div class="ln ind2 dim">Added to your list on 2026-11-29 at 09:12 UTC. A new destination waits 24 h before its first payment.</div>')
gates = (gate("PASS", "Allowlist", "Vendor-Pay-7 is on your list since 2026-11-29 09:12 UTC.")
         + gate("PASS", "Velocity", "152.5 of 500 ETH used in this 24 h window; this adds 3.0.", (30.5, 0.6, "#35c97a"))
         + gate("HOLD", "Time-lock", "24 h delay for a new destination. <b>23 h 41 min left.</b> Earliest 2026-11-30 09:12 UTC.", (1.3, 98.7, "#f2ad30"))
         + gate("PASS", "Control changes", "None."))
screens["04_hold_timelock"] = page("hold", view(
    verdict("hold", "HOLD", "Sends 3.0 ETH to Vendor-Pay-7, added to your list today.",
            "Waiting on the time-lock: 23 h 41 min left · earliest 2026-11-30 09:12 UTC · 3 of 4 gates pass"),
    rows, tree, gates, PHONE_CUSTODY, receipt("vl-sample-000072", 80),
    bar('Nothing to sign until the delay ends. &nbsp; <span class="k">cancel</span> removes it from the queue · '
        '<span class="k">why time-lock</span> · <span class="k">raw</span> · Esc leaves it waiting')))

# 05 vault custody, PASS and counter mismatch -----------------------------------------------------------------
rows = [
    ("Action", "Send ETH", "Transfer", False),
    ("Target", "Treasury-Cold-2", addr(COLD) + ' <span class="dim">= Treasury-Cold-2</span>', False),
    ("Value", "250 ETH", "250.0 ETH", False),
    ("Function", "(none stated)", "plain value transfer, empty call data", False),
    ("Call type", "(none stated)", "CALL (operation 0)", False),
    ("Control changes", "(none stated)", "none", False),
    ("Chain", "Ethereum", "Ethereum mainnet (chain id 1)", False),
    ("Nonce", "12", "Safe nonce 12", False),
    ("Fee", "about 0.002 ETH", "up to 0.0021 ETH", False),
]
tree = ('<div class="ln">1 &nbsp;<b>Vault-Safe-1</b> ' + addr(VAULT) + ' <span class="dim">· your account · execTransaction</span></div>'
        '<div class="ln ind1">└ <b>CALL</b> → ' + addr(COLD) + ' <span class="dim">Treasury-Cold-2 · on your list since 2026-10-02</span></div>'
        '<div class="ln ind2">value <b>250.0 ETH</b> &nbsp;·&nbsp; call data empty &nbsp;·&nbsp; no nested calls</div>'
        '<div class="ln ind2 dim">No flags. Two separately written decoders gave the same record.</div>')
gates_ok = (gate("PASS", "Allowlist", "Treasury-Cold-2 is on your list since 2026-10-02.")
            + gate("PASS", "Velocity", "0 of 1,000 ETH used in this 24 h window; this adds 250.", (0, 25, "#35c97a"))
            + gate("PASS", "Time-lock", "48 h vault delay ended 2026-11-29 08:00 UTC.")
            + gate("PASS", "Control changes", "None."))


def vault_custody(ok: bool) -> str:
    leaf = ('<div class="barwrap" style="height:12px;margin-top:5px"><i style="width:40.1%;background:#6f7884"></i>'
            '<i style="width:.6%;background:#fff"></i></div>')
    if ok:
        counter = '<span class="g"><b>EQUAL.</b></span> Hardware 1 · ledger 1'
        state = 'Next leaf <b>412 of 1,024</b> · 613 left' + leaf
    else:
        counter = '<span class="r"><b>MISMATCH.</b></span> Hardware <b>2</b> · ledger <b>1</b>'
        state = 'Ledger says next leaf <b>412 of 1,024</b>' + leaf
    return (crow("Signer", '<span class="big">Vault</span> · hardware module')
            + crow("Scheme", "LMS, SHA-256, height 10")
            + crow("Leaf", state)
            + crow("Counter", counter, alert=not ok)
            + crow("Signing", "Inside the module; the key cannot be exported")
            + crow("How the chain<br>checks it", "Smart account (design target): a verifier on the Safe "
                                                  "checks the LMS signature."))


def digest(n: int, live: bool) -> str:
    cap = ("DIGEST TO SIGN · THE SAME 64 CHARACTERS MUST APPEAR ON THE SIGNING DEVICE" if live
           else "DIGEST · NOT SENT TO THE SIGNING DEVICE")
    return ('<div class="digest"><div class="cap">' + cap + ' &nbsp;<span style="font-weight:400;letter-spacing:0;color:#7b8490">receipt '
            + ("vl-sample-000012" if live else "rej-sample-000012") + ' · decoder v0.1 ' + g4(seq(n + 40, 6)) + ' … · raw bytes ' + g4(seq(n + 80, 6))
            + ' …</span></div><div class="hx mono"' + ('' if live else ' style="color:#6f7884"') + '>' + g4(seq(n + 120, 32)) + '</div></div>')


CSS_VAULT = "<style>.main{height:670px}.tree .ln{height:29px}.gate{min-height:56px;padding:5px 0}</style>"
screens["05_vault_custody"] = page("vault", CSS_VAULT + view(
    verdict("pass", "PASS", "Sends 250 ETH from the vault to Treasury-Cold-2 (on your list since 2026-10-02).",
            "4 of 4 gates pass · label and X-ray agree on 9 of 9 rows · hardware counter equals ledger counter"),
    rows, tree, gates_ok, vault_custody(True), digest(112, True),
    bar('To sign, type the amount <b>250</b> and press Enter, then confirm the digest on the device. &nbsp; '
        '<span class="k">reject</span> (Esc) · <span class="k">why</span> · <span class="k">raw</span>')))

gates_bad = gates_ok + ""
screens["05b_vault_counter_mismatch"] = page("vault counter mismatch", CSS_VAULT + view(
    verdict("block", "BLOCK", "This vault cannot sign: its ledger is behind the hardware counter.",
            "Rollback or clone suspected. The transaction itself passes 4 of 4 gates; the custody check blocks it."),
    rows, tree, gates_bad, vault_custody(False), digest(112, False),
    bar('Signing is not available: the counters disagree. &nbsp; <span class="k">why counter</span> · <span class="k">raw</span> · '
        '<span class="k">reject</span> (Esc)')))


def main() -> None:
    for name, doc in screens.items():
        (HERE / f"{name}.html").write_text(doc, encoding="utf-8")
    if "--no-png" in sys.argv:
        return
    chrome = sorted(glob.glob(os.path.expanduser(
        "~/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell")))[-1]
    for name in screens:
        out = HERE / f"{name}.png"
        subprocess.run([chrome, "--no-sandbox", "--hide-scrollbars", "--force-device-scale-factor=1",
                        "--window-size=1920,1080", f"--screenshot={out}", f"file://{HERE / (name + '.html')}"],
                       check=True, capture_output=True)
        print(name, out.stat().st_size)


if __name__ == "__main__":
    main()
