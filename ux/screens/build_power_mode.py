#!/usr/bin/env python3
"""Build the Power Mode mockups for the Atlas Omni Wallet design (UX_SPEC.md v0.2).

06_power_mode            the opt-in Power Mode screen with the charting panel
07_power_block_approve   a request opened from a Power Mode panel, on the one signing screen
08_power_boundary        what the display layer can and cannot reach

All values are sample data. The candles are a seeded random walk; every indicator on the chart is computed here
from those candles with the definitions in UX_SPEC.md, so the picture is consistent with itself and with nothing else.
Usage: build_power_mode.py [--no-png]
"""
import glob
import math
import os
import random
import subprocess
import sys

import build_screens as bs

HERE = bs.HERE
NOTICE = "Informational only — not financial advice"

# ---------------------------------------------------------------------------------------------------------------
# Sample candles and indicators
# ---------------------------------------------------------------------------------------------------------------
WARM, SHOWN = 80, 96          # 96 candles of 15 min = one UTC day; 80 earlier candles warm the averages up


def candles(seed: int = 1226):
    rnd = random.Random(seed)
    out, price = [], 0.00412
    for i in range(WARM + SHOWN):
        burst = 2.6 if 118 <= i <= 128 else 1.0
        drift = 0.0035 if 112 <= i <= 126 else (-0.0022 if 127 <= i <= 150 else 0.0004)
        ret = rnd.gauss(drift, 0.011 * burst)
        o = price
        c = max(o * (1 + ret), 1e-6)
        hi = max(o, c) * (1 + abs(rnd.gauss(0, 0.005 * burst)))
        lo = min(o, c) * (1 - abs(rnd.gauss(0, 0.005 * burst)))
        vol = math.exp(rnd.gauss(13.2, 0.45)) * (1 + 14 * abs(ret)) * burst
        out.append((o, hi, lo, c, vol))
        price = c
    return out


def sma(xs, n):
    return [None if i + 1 < n else sum(xs[i + 1 - n:i + 1]) / n for i in range(len(xs))]


def ema(xs, n):
    """Seeded with the simple mean of the first n values, then alpha = 2 / (n + 1)."""
    out, a, prev = [], 2 / (n + 1), None
    for i, x in enumerate(xs):
        if i + 1 < n:
            out.append(None)
        elif i + 1 == n:
            prev = sum(xs[:n]) / n
            out.append(prev)
        else:
            prev = a * x + (1 - a) * prev
            out.append(prev)
    return out


def bollinger(xs, n=20, k=2.0):
    mid, up, lo = sma(xs, n), [], []
    for i, m in enumerate(mid):
        if m is None:
            up.append(None); lo.append(None); continue
        w = xs[i + 1 - n:i + 1]
        sd = math.sqrt(sum((v - m) ** 2 for v in w) / n)     # population standard deviation
        up.append(m + k * sd); lo.append(m - k * sd)
    return mid, up, lo


def rsi(xs, n=14):
    """Wilder's smoothing."""
    out, ag, al = [None] * len(xs), None, None
    for i in range(1, len(xs)):
        ch = xs[i] - xs[i - 1]
        g, l = max(ch, 0.0), max(-ch, 0.0)
        if i < n:
            continue
        if i == n:
            diffs = [xs[j] - xs[j - 1] for j in range(1, n + 1)]
            ag = sum(max(d, 0.0) for d in diffs) / n
            al = sum(max(-d, 0.0) for d in diffs) / n
        else:
            ag = (ag * (n - 1) + g) / n
            al = (al * (n - 1) + l) / n
        out[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def macd(xs, fast=12, slow=26, sig=9):
    ef, es = ema(xs, fast), ema(xs, slow)
    line = [None if a is None or b is None else a - b for a, b in zip(ef, es)]
    first = next(i for i, v in enumerate(line) if v is not None)
    signal = [None] * first + ema(line[first:], sig)
    hist = [None if a is None or b is None else a - b for a, b in zip(line, signal)]
    return line, signal, hist


def vwap_session(cs):
    """Anchored at the first candle given: running sum(typical price x volume) / sum(volume)."""
    out, pv, v = [], 0.0, 0.0
    for o, h, l, c, vol in cs:
        pv += (h + l + c) / 3 * vol
        v += vol
        out.append(pv / v)
    return out


# ---------------------------------------------------------------------------------------------------------------
# Chart as inline SVG
# ---------------------------------------------------------------------------------------------------------------
W, AXIS = 1010, 86
PLOT = W - AXIS
STEP = PLOT / SHOWN
H_PRICE, H_VOL, H_RSI, H_MACD = 262, 54, 70, 80
UP, DOWN, BLUE, AMBER, PURPLE = "#35c97a", "#ff5f57", "#8fc1ff", "#f2ad30", "#c792ea"


def xs_(i):
    return (i + 0.5) * STEP


def path(vals, ymap, colour, width=1.8, dash=""):
    pts, seg = [], []
    for i, v in enumerate(vals):
        if v is None:
            if seg:
                pts.append(seg); seg = []
            continue
        seg.append(f"{xs_(i):.1f},{ymap(v):.1f}")
    if seg:
        pts.append(seg)
    d = " ".join("M" + " L".join(s) for s in pts)
    da = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="{width}"{da}/>'


def fmt_price(v):
    return f"{v:.5f}"


def pane(height, inner, ticks, title):
    """ticks: list of (y, text). A pane is its own svg so panes stack with CSS."""
    grid = "".join(f'<line x1="0" x2="{PLOT}" y1="{y:.1f}" y2="{y:.1f}" stroke="#20242b"/>'
                   f'<text x="{PLOT + 8}" y="{y + 5:.1f}" fill="#9ba4ae" font-size="15">{t}</text>' for y, t in ticks)
    return (f'<svg class="pane" width="{W}" height="{height}" viewBox="0 0 {W} {height}">'
            f'<rect x="0" y="0" width="{PLOT}" height="{height}" fill="#101317"/>{grid}{inner}'
            f'<text x="8" y="17" fill="#aab2bc" font-size="15" font-weight="700">{title}</text></svg>')


def build_chart():
    allc = candles()
    close = [c[3] for c in allc]
    bb_mid, bb_up, bb_lo = bollinger(close)
    e12, s50 = ema(close, 12), sma(close, 50)
    r14 = rsi(close)
    m_line, m_sig, m_hist = macd(close)
    shown = allc[WARM:]
    vw = vwap_session(shown)
    cut = lambda xs: xs[WARM:]
    bb_mid, bb_up, bb_lo, e12, s50, r14, m_line, m_sig, m_hist = map(cut, (bb_mid, bb_up, bb_lo, e12, s50, r14, m_line, m_sig, m_hist))
    assert all(v is not None for v in bb_mid + e12 + s50 + r14 + m_sig), "warm-up too short for an indicator"

    # price pane
    hi = max(max(c[1] for c in shown), max(bb_up))
    lo = min(min(c[2] for c in shown), min(bb_lo))
    pad = (hi - lo) * 0.06
    hi, lo = hi + pad, lo - pad
    yp = lambda v: 24 + (hi - v) / (hi - lo) * (H_PRICE - 30)
    band = ("M" + " L".join(f"{xs_(i):.1f},{yp(v):.1f}" for i, v in enumerate(bb_up))
            + " L" + " L".join(f"{xs_(i):.1f},{yp(v):.1f}" for i, v in reversed(list(enumerate(bb_lo)))) + " Z")
    inner = f'<path d="{band}" fill="{BLUE}" fill-opacity="0.09"/>'
    inner += path(bb_up, yp, BLUE, 1.2) + path(bb_lo, yp, BLUE, 1.2) + path(bb_mid, yp, BLUE, 1.0, "5 4")
    for i, (o, h, l, c, v) in enumerate(shown):
        col = UP if c >= o else DOWN
        x = xs_(i)
        top, bot = yp(max(o, c)), yp(min(o, c))
        inner += (f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{yp(h):.1f}" y2="{yp(l):.1f}" stroke="{col}" stroke-width="1.4"/>'
                  f'<rect x="{x - 3.1:.1f}" y="{top:.1f}" width="6.2" height="{max(bot - top, 1.2):.1f}" fill="{col}"/>')
    inner += path(s50, yp, PURPLE, 1.8) + path(e12, yp, AMBER, 1.8) + path(vw, yp, "#ffffff", 1.6, "7 4")
    ticks = [(yp(lo + (hi - lo) * f), fmt_price(lo + (hi - lo) * f)) for f in (0.12, 0.37, 0.62, 0.87)]
    p_price = pane(H_PRICE, inner, ticks, "")

    # volume pane
    vmax = max(c[4] for c in shown)
    inner = ""
    for i, (o, h, l, c, v) in enumerate(shown):
        hh = v / vmax * (H_VOL - 22)
        inner += f'<rect x="{xs_(i) - 3.1:.1f}" y="{H_VOL - hh:.1f}" width="6.2" height="{hh:.1f}" fill="{UP if c >= o else DOWN}" fill-opacity="0.75"/>'
    p_vol = pane(H_VOL, inner, [(H_VOL - (H_VOL - 22), f"{vmax / 1e6:.1f} M")], "VOLUME")

    # RSI pane
    yr = lambda v: 6 + (100 - v) / 100 * (H_RSI - 12)
    inner = (f'<rect x="0" y="{yr(70):.1f}" width="{PLOT}" height="{yr(30) - yr(70):.1f}" fill="{BLUE}" fill-opacity="0.06"/>'
             + path(r14, yr, BLUE, 1.8))
    p_rsi = pane(H_RSI, inner, [(yr(70), "70"), (yr(30), "30")], "RSI 14")

    # MACD pane
    m = max(max(abs(v) for v in m_line), max(abs(v) for v in m_sig), max(abs(v) for v in m_hist)) * 1.12
    ym = lambda v: H_MACD / 2 - v / m * (H_MACD / 2 - 6)
    inner = ""
    for i, v in enumerate(m_hist):
        y0, y1 = ym(0), ym(v)
        inner += f'<rect x="{xs_(i) - 3.1:.1f}" y="{min(y0, y1):.1f}" width="6.2" height="{max(abs(y1 - y0), 0.8):.1f}" fill="{UP if v >= 0 else DOWN}" fill-opacity="0.7"/>'
    inner += path(m_line, ym, BLUE, 1.8) + path(m_sig, ym, AMBER, 1.6)
    p_macd = pane(H_MACD, inner, [(ym(0), "0")], "MACD 12, 26, 9")

    hours = "".join(f'<span style="left:{max(xs_(i) - 30, 0):.0f}px">{i // 4:02d}:00</span>' for i in range(0, SHOWN, 16))
    last = shown[-1]
    chg = (last[3] / shown[0][0] - 1) * 100
    stats = {
        "last": fmt_price(last[3]), "chg": f"{chg:+.1f} %", "chg_cls": "g" if chg >= 0 else "r",
        "bb": f"{fmt_price(bb_up[-1])} / {fmt_price(bb_mid[-1])} / {fmt_price(bb_lo[-1])}",
        "ema": fmt_price(e12[-1]), "sma": fmt_price(s50[-1]), "vwap": fmt_price(vw[-1]),
        "rsi": f"{r14[-1]:.1f}", "macd": f"{m_line[-1] * 1e5:+.2f} / {m_sig[-1] * 1e5:+.2f} / {m_hist[-1] * 1e5:+.2f}",
        "vol": f"{sum(c[4] for c in shown) / 1e6:.1f} M",
    }
    return p_price + p_vol + p_rsi + p_macd + f'<div class="hours" style="width:{PLOT}px">{hours}</div>', stats


# ---------------------------------------------------------------------------------------------------------------
# 06 Power Mode screen
# ---------------------------------------------------------------------------------------------------------------
CSS6 = """
.pm-top{height:58px;border:2px solid #4b5461;border-radius:10px;background:#14171c;display:flex;align-items:center;padding:0 18px;gap:16px;white-space:nowrap}
.pm-top .badge{font-size:22px;font-weight:800;letter-spacing:2px;color:#0d0f12;background:#e9ebee;border-radius:6px;padding:3px 12px}
.pm-top .how{color:#aab2bc;font-size:19px}
.pm-top .rule{margin-left:auto;font-size:19px;color:#d8cba8;border-left:2px dashed #6a5f45;padding-left:16px}
.pm{display:flex;gap:14px;margin-top:12px;height:866px}
.rail{width:214px;display:flex;flex-direction:column;gap:12px}
.rail .it{font-size:19px;padding:5px 10px;border-radius:6px;color:#c3c9d0;white-space:nowrap}
.rail .it.on{background:#252a32;color:#fff;font-weight:700}
.rail .kv{font-size:16px;color:#b5bcc5;line-height:1.35;margin-top:3px}
.rail .kv b{color:#e9ebee}
.mid{width:1046px;display:flex;flex-direction:column;gap:12px}
.side{flex:1;display:flex;flex-direction:column;gap:12px;min-width:0}
.untrusted{border:2px dashed #6a5f45 !important}
.tag{display:inline-block;font-size:14px;font-weight:800;letter-spacing:.6px;padding:1px 7px;border-radius:5px;vertical-align:2px;margin-left:6px}
.tag.un{background:#f2ad30;color:#1c1202}.tag.q{background:#ff5f57;color:#190504}.tag.ok{background:#39404a;color:#dfe3e8}
.tag.feed{background:transparent;border:1px dashed #6a5f45;color:#d8cba8;font-weight:700}
.chead{display:flex;align-items:baseline;gap:14px;white-space:nowrap}
.chead .pair{font-size:25px;font-weight:800;color:#fff}
.chead .px{font-size:25px;font-weight:700}
.chead .tag{margin-left:auto}
.nfa{font-size:18px;font-weight:700;color:#1c1202;background:#f2ad30;border-radius:6px;padding:3px 12px;margin-bottom:8px;white-space:nowrap}
.nfa span{font-weight:400}
.legend{display:flex;gap:16px;font-size:16px;color:#c3c9d0;margin:5px 0 6px;white-space:nowrap}
.legend i{display:inline-block;width:18px;height:0;border-top:3px solid;vertical-align:5px;margin-right:5px}
.legend b{color:#fff;font-weight:700}
svg.pane{display:block;margin-top:4px}
.hours{position:relative;height:18px;font-size:14px;color:#7b8490}
.hours span{position:absolute;top:1px;width:60px;text-align:center}
.below{display:flex;gap:12px;flex:1;min-height:0}
.below section{flex:1;min-width:0}
.rowl{display:flex;gap:10px;font-size:17px;padding:4px 0;border-top:1px solid #20242b;white-space:nowrap;overflow:hidden}
.rowl:first-of-type{border-top:0}
.rowl .n{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis}
.rowl .v{color:#e9ebee;text-align:right}
.small{font-size:16px;color:#9ba4ae;line-height:1.35}
.tiles{display:flex;gap:10px}
.tile{flex:1;height:150px;border-radius:8px;border:1px solid #272c34;position:relative;overflow:hidden;background:#101317}
.tile .cap{position:absolute;left:0;right:0;bottom:0;font-size:13px;padding:2px 6px;background:rgba(13,15,18,.85);color:#c3c9d0;white-space:nowrap;overflow:hidden}
.tile.q{border:2px solid #ff5f57;background:repeating-linear-gradient(45deg,#1b1414 0 10px,#241313 10px 20px)}
.tile.q .x{position:absolute;left:0;right:0;top:40px;text-align:center;font-size:13px;font-weight:800;color:#ff5f57;line-height:1.35}
"""


def art(seed):
    """A generated placeholder picture, so no real artwork appears."""
    rnd = random.Random(seed)
    cols = ["#8fc1ff", "#c792ea", "#35c97a", "#f2ad30"]
    shapes = "".join(f'<circle cx="{rnd.randint(10, 110)}" cy="{rnd.randint(10, 80)}" r="{rnd.randint(8, 26)}" '
                     f'fill="{rnd.choice(cols)}" fill-opacity="0.55"/>' for _ in range(6))
    return f'<svg width="100%" height="100%" viewBox="0 0 120 90" preserveAspectRatio="xMidYMid slice">{shapes}</svg>'


def rowl(name, value, cls=""):
    return f'<div class="rowl"><div class="n">{name}</div><div class="v {cls}">{value}</div></div>'


def screen06():
    chart, s = build_chart()
    items = ["Accounts", "Portfolio", "Swap", "dApp sessions", "Networks · RPC", "Key slots", "NFTs", "Tokens", "Charts", "Rules", "Ledger"]
    rail = ('<section><h2>Panels</h2>' + "".join(f'<div class="it{" on" if i == "Charts" else ""}">{i}</div>' for i in items) + '</section>'
            '<section style="flex:1"><h2>Key slots</h2>'
            '<div class="kv"><b>Phone</b><br>SLH-DSA + ECDSA</div>'
            '<div class="kv"><b>Vault</b><br>LMS, hardware module</div>'
            '<div class="kv"><b>Hardware wallet</b><br>empty slot</div>'
            '<h2 style="margin-top:12px">Networks</h2>'
            '<div class="kv"><b>Ethereum</b> · default</div>'
            '<div class="kv"><b>Base</b> · default</div>'
            '<div class="kv"><b>Solana</b> · custom RPC,<br><span class="a">panels only</span></div>'
            '</section>')
    legend = (f'<span><i style="border-color:{bs_blue()}"></i>Bollinger 20, 2 <b>{s["bb"]}</b></span>'
              f'<span><i style="border-color:#f2ad30"></i>EMA 12 <b>{s["ema"]}</b></span>'
              f'<span><i style="border-color:#c792ea"></i>SMA 50 <b>{s["sma"]}</b></span>'
              f'<span><i style="border-color:#fff;border-top-style:dashed"></i>VWAP <b>{s["vwap"]}</b></span>')
    legend2 = (f'<span>RSI 14 <b>{s["rsi"]}</b></span><span>MACD line / signal / histogram, ×10⁻⁵ <b>{s["macd"]}</b></span>'
               f'<span>Volume, session <b>{s["vol"]}</b></span>')
    chart_sec = (f'<section class="untrusted"><div class="nfa">{NOTICE} <span>· the lines are arithmetic on the candles of an unverified feed</span></div>'
                 '<div class="chead"><span class="pair">SMPL-MEME-1 / USDC</span>'
                 '<span class="dim">15 min · one UTC day</span>'
                 f'<span class="px">{s["last"]}</span><span class="px {s["chg_cls"]}">{s["chg"]}</span>'
                 '<span class="tag feed">SAMPLE FEED</span></div>'
                 f'<div class="legend">{legend}</div><div class="legend" style="margin-top:-2px">{legend2}</div>{chart}</section>')
    swap = ('<section class="untrusted"><h2>Swap · route preview<small>a quote</small></h2>'
            + rowl("You give", "1,000 USDC")
            + rowl("Quoted by the router", "about 236,400 SMPL-MEME-1")
            + rowl("Route", "USDC → WETH → SMPL-MEME-1 · 2 hops")
            + '<div class="small" style="margin-top:6px">Signing opens the X-ray, which reads the minimum you receive '
              'and every spender from the bytes.</div></section>')
    sessions = ('<section class="untrusted"><h2>dApp sessions<small>never pre-approve</small></h2>'
                + rowl("swap.example · Ethereum", "0 waiting")
                + rowl('rewards-portal.example<span class="tag q">QUARANTINED</span>', '<span class="r">1 blocked</span>')
                + rowl("nft-market.example · Solana", "0 waiting")
                + '<div class="small" style="margin-top:6px">Every request from a session goes through intake and the gate. '
                  '<span class="mono">revoke &lt;name&gt;</span> ends one.</div></section>')
    portfolio = ('<section><h2>Portfolio<small>amounts read from each chain</small></h2>'
                 + rowl("Ops-Safe-1 · Ethereum", "318.40 ETH")
                 + rowl("Phone-1 · Ethereum", "2.75 ETH · 4,120 USDC")
                 + rowl("Phone-1 · Base", "0.80 ETH")
                 + rowl("Phone-Sol-1 · Solana", "96.2 SOL · 1,500 USDC")
                 + rowl("Vault-Safe-1 · Ethereum", "1,750 ETH")
                 + '<div class="small" style="margin-top:5px">Fiat estimates use the price feed and are shown only here. '
                   'Spending caps are counted in units of each asset.</div></section>')
    tokens = ('<section class="untrusted"><h2>Tracked tokens<small>tracked is not registered</small></h2>'
              + rowl('USDC <span class="tag ok">LOCAL REGISTRY</span>', "5,620")
              + rowl('SMPL-MEME-1 <span class="mono dim">0x3e3e … 0001</span><span class="tag un">UNVERIFIED</span>', f'<span class="{s["chg_cls"]}">{s["chg"]}</span>')
              + rowl('SMPL-MEME-2 <span class="mono dim">Mem2 … 0002</span><span class="tag un">UNVERIFIED</span>', '<span class="r">−42.0 %</span>')
              + rowl('<span class="mono">0xa1d0 … 0003</span><span class="tag q">QUARANTINED</span>', "arrived unasked")
              + '<div class="small" style="margin-top:5px">A symbol typed here is a nickname for this panel. '
                'On the signing screen an unregistered token shows as its address.</div></section>')
    nfts = ('<section class="untrusted" style="flex:1"><h2>NFT gallery<small>metadata and pictures are untrusted</small></h2><div class="tiles">'
            f'<div class="tile">{art(1)}<div class="cap">Sample #12</div></div>'
            f'<div class="tile">{art(2)}<div class="cap">Sample #7</div></div>'
            '<div class="tile q"><div class="x">QUARANTINED<br>picture not loaded</div><div class="cap">arrived unasked</div></div>'
            '<div class="tile q"><div class="x">QUARANTINED<br>link disabled</div><div class="cap">“claim” link</div></div>'
            '</div><div class="small" style="margin-top:6px">An item you did not ask for is quarantined: no picture, no link, no script. '
            'Moving, burning or “claiming” it is a transaction and goes to the X-ray.</div></section>')
    top = ('<div class="pm-top"><span class="badge">POWER MODE</span><span class="how">opt-in · Ctrl+F10 returns to the empty screen</span>'
           '<span class="rule">Dashed panels are display only. Nothing on this screen can sign, approve or change a rule.</span></div>')
    body = (top + '<div class="pm"><div class="rail">' + rail + '</div><div class="mid">' + chart_sec
            + '<div class="below">' + swap + sessions + '</div></div><div class="side">' + portfolio + tokens + nfts + '</div></div>'
            + bs.bar('Ask or act here. A request to sign replaces this screen with the X-ray. &nbsp; '
                     '<span class="k">swap</span> · <span class="k">send</span> · <span class="k">sessions</span> · <span class="k">Ctrl+F10</span>'))
    return bs.page("power mode", f"<style>{CSS6}</style>" + body)


def bs_blue():
    return BLUE


# ---------------------------------------------------------------------------------------------------------------
# 07 a request that started in a Power Mode panel
# ---------------------------------------------------------------------------------------------------------------
USDC = "0x05dc" + "0" * 32 + "0005"
SPENDER = "0xbad2" + "0" * 32 + "0bad"
PHONE = "0x0f0e" + "0" * 32 + "0011"


def screen07():
    a, fl = bs.addr, bs.flag
    rows = [
        ("Action", "Claim reward", "Token approval for your USDC" + fl("CONTROL CHANGE"), True),
        ("Target", "Rewards portal", a(USDC) + ' <span class="dim">= USDC</span>', True),
        ("Value", "(none stated)", "0 ETH · approval amount <b>unlimited</b> (2²⁵⁶ − 1)" + fl("UNLIMITED APPROVAL"), True),
        ("Function", "claim", "approve(address,uint256)", True),
        ("Control changes", "(none stated)", "spender can move all your USDC, now and later", True),
        ("Call type", "(none stated)", "CALL", False),
        ("Chain", "Ethereum", "Ethereum mainnet (chain id 1)", False),
        ("Nonce", "(none stated)", "account nonce 41", False),
        ("Fee", "free", "up to 0.0009 ETH", True),
    ]
    tree = ('<div class="ln">1 &nbsp;<b>Phone-1</b> ' + a(PHONE) + ' <span class="dim">· your account</span></div>'
            '<div class="ln ind1">└ <b>CALL</b> → ' + a(USDC) + ' <span class="dim">USDC · local registry</span></div>'
            '<div class="ln ind2">selector ' + bs.mono("095e a7b3") + ' approve(address,uint256)</div>'
            '<div class="ln ind2">spender ' + a(SPENDER) + fl("UNLISTED TARGET") + '</div>'
            '<div class="ln ind2">amount <b>2²⁵⁶ − 1</b>' + fl("UNLIMITED APPROVAL") + ' &nbsp;·&nbsp; value <b>0 ETH</b> &nbsp;·&nbsp; no nested calls</div>'
            '<div class="sim"><b>WHERE THIS CAME FROM · NOT USED BY ANY GATE</b><br>Session rewards-portal.example, opened from a quarantined '
            'NFT gallery item. The panels closed when it arrived.</div>')
    gates = (bs.gate("BLOCK", "Allowlist", "The spender is not on your list.")
             + bs.gate("BLOCK", "Velocity", "An unlimited approval is over the cap of 5,000 USDC per 24 h.", (22, 78, "#ff5f57"))
             + bs.gate("n/a", "Time-lock", "Not reached: the transaction is already blocked.")
             + bs.gate("HOLD", "Control changes", "Token approval. On its own this would wait 24 h on a phone account."))
    custody = bs.PHONE_CUSTODY.replace('<span class="big">Phone</span>', '<span class="big">Phone</span> <span class="r">· not asked to sign</span>')
    body = bs.view(
        bs.verdict("block", "BLOCK", "Lets an unlisted address spend all your USDC. No funds move now.",
                   "The request says “Claim reward”. The bytes do not. 6 of 9 rows differ · 2 gates block"),
        rows, tree, gates, custody, bs.receipt("rej-sample-000041", 144),
        bs.bar('Signing is not available for a blocked transaction. &nbsp; <span class="k">why</span> · <span class="k">raw</span> · '
               '<span class="k">reject</span> (Esc) returns to Power Mode'),
        table_title_extra='<small class="r" style="color:#ff5f57;font-weight:700">6 rows differ, shown first</small>')
    return bs.page("power mode request, blocked", body)


# ---------------------------------------------------------------------------------------------------------------
# 08 boundary picture
# ---------------------------------------------------------------------------------------------------------------
CSS8 = """
html,body{height:940px}
.bt{font-size:34px;font-weight:800;color:#fff;margin-bottom:4px}
.bs{font-size:21px;color:#c3c9d0;margin-bottom:16px}
.zone{position:absolute;top:128px;height:650px;border-radius:14px;padding:16px 20px}
.zone h3{font-size:22px;letter-spacing:1.5px;font-weight:800;margin-bottom:4px}
.zone .zs{font-size:19px;color:#c3c9d0;margin-bottom:14px;line-height:1.3}
.z1{left:30px;width:690px;border:3px dashed #6a5f45;background:#17150f}
.z1 h3{color:#d8cba8}
.z2{left:1140px;width:750px;border:3px solid #35c97a;background:#0f1914}
.z2 h3{color:#35c97a}
.chips{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.chip{border:1px dashed #6a5f45;border-radius:8px;padding:12px 14px;font-size:21px;background:#1b1812;color:#e9ebee;line-height:1.25}
.chip small{display:block;font-size:17px;color:#b7a981}
.step{border:1px solid #2c5a41;border-radius:8px;padding:9px 14px;font-size:20px;background:#12211a;margin-bottom:8px;line-height:1.25}
.step b{color:#fff}.step small{display:block;font-size:16px;color:#9fb8aa}
.gap{position:absolute;left:720px;width:420px;top:128px;height:650px}
.arrow{position:absolute;left:14px;right:14px;text-align:center;font-size:18px;line-height:1.3}
.arrow .ln{height:0;border-top:4px solid;margin:8px 0;position:relative}
.arrow .ln:after{content:"";position:absolute;top:-11px;border:9px solid transparent}
.arrow.fwd{color:#e9ebee}.arrow.fwd .ln{border-color:#e9ebee}.arrow.fwd .ln:after{right:-4px;border-left-color:#e9ebee}
.arrow.back{color:#9fb8aa}.arrow.back .ln{border-color:#35c97a;border-top-style:dashed}.arrow.back .ln:after{left:-4px;border-right-color:#35c97a}
.arrow.no{color:#ff8a84}.arrow.no .ln{border-color:#ff5f57;border-top-style:dotted;margin:26px 0}
.arrow.no .x{position:absolute;left:50%;top:-22px;margin-left:-16px;font-size:36px;font-weight:800;color:#ff5f57;background:#0d0f12;width:32px;line-height:40px}
.bn{position:absolute;left:30px;right:30px;top:796px;font-size:21px;color:#c3c9d0;line-height:1.4}
.bn b{color:#fff}
"""


def screen08():
    chip = lambda t, s: f'<div class="chip">{t}<small>{s}</small></div>'
    step = lambda t, s: f'<div class="step"><b>{t}</b><small>{s}</small></div>'
    z1 = ('<div class="zone z1"><h3>POWER MODE DISPLAY LAYER</h3><div class="zs">Untrusted and read-only. Runs as its own process with no keys. '
          'Treated like a website the wallet does not trust.</div><div class="chips">'
          + chip("Charts and indicators", NOTICE.lower())
          + chip("Price and OHLCV feeds", "may be wrong, late or hostile")
          + chip("NFT pictures and metadata", "hostile content by default")
          + chip("Meme-token tracker", "nicknames, not registry entries")
          + chip("Portfolio and fiat estimates", "amounts from chain, prices from feed")
          + chip("Swap route preview", "a router's quote")
          + chip("dApp session pages", "each one a requester")
          + chip("Custom RPC for panels", "can lie to the panels only")
          + '</div></div>')
    z2 = ('<div class="zone z2"><h3>SIGNING PATH</h3><div class="zs">The same five steps as Default Mode. No model and no panel sits in it.</div>'
          + step("1 Intake", "splits a request into raw bytes and a label")
          + step("2 Chain adapter", "its own RPC endpoints; changing one is a time-locked rule change")
          + step("3 Independent decoder", "bytes in, record out; local registry only; never sees the label")
          + step("4 Gate · PASS / HOLD / BLOCK", "fixed rules over the record and the ledger; decision is a function of policy and bytes")
          + step("5 Signer", "signs only the digest shown on the signing screen")
          + step("Rules, allowlist, caps, registry", "changed only through the time-locked rule path")
          + '</div>')
    gap = ('<div class="gap">'
           '<div class="arrow fwd" style="top:110px"><b>the only way in</b><div class="ln"></div>raw transaction bytes + a label,<br>through intake, as from any website</div>'
           '<div class="arrow no" style="top:270px">no write to rules, allowlist, caps,<br>registry, gate state or signer<div class="ln"><span class="x">×</span></div>'
           'no approval, no pre-approval,<br>no lowering of a verdict</div>'
           '<div class="arrow back" style="top:500px"><div class="ln"></div>read-only copies: balances,<br>receipts, verdict history</div>'
           '</div>')
    note = ('<div class="bn"><b>What this buys.</b> A wrong price, a forged candle, a hostile NFT picture or a lying dApp page can mislead what the '
            'panels show. None of them is an input to the gate, in either direction, so none can turn a BLOCK into a PASS or sign anything. '
            '<b>What it does not buy:</b> it cannot stop a person from choosing a bad trade the rules allow.</div>')
    body = ('<div class="bt">Power Mode is a window, not a door</div>'
            '<div class="bs">Design boundary, v0.2. The panels can show anything; only raw bytes reach the signing path, and they are X-rayed there.</div>'
            + z1 + gap + z2 + note)
    return bs.page("power mode boundary", f"<style>{CSS8}</style>" + body)


def main():
    screens = {"06_power_mode": screen06(), "07_power_block_approve": screen07(), "08_power_boundary": screen08()}
    for name, doc in screens.items():
        (HERE / f"{name}.html").write_text(doc, encoding="utf-8")
    if "--no-png" in sys.argv:
        return
    chrome = sorted(glob.glob(os.path.expanduser(
        "~/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell")))[-1]
    for name in screens:
        out = HERE / f"{name}.png"
        height = 940 if name == "08_power_boundary" else 1080
        subprocess.run([chrome, "--no-sandbox", "--hide-scrollbars", "--force-device-scale-factor=1",
                        f"--window-size=1920,{height}", f"--screenshot={out}", f"file://{HERE / (name + '.html')}"],
                       check=True, capture_output=True)
        print(name, out.stat().st_size)


if __name__ == "__main__":
    main()
