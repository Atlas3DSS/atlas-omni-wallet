#!/usr/bin/env python3
"""N1: power cut during signing, SQLite `synchronous=FULL` against `NORMAL`, with the real gate.

Each stream is a small Linux guest under QEMU with its own ext4 disk image. The guest runs the Verified Ledger
gate (reserve a leaf, then print the released leaf index on the serial console). The host kills the QEMU process
with SIGKILL at a random moment and boots the same disk again. Killing QEMU discards the guest's memory, page
cache included, so for the guest it is a power cut; the virtual disk keeps exactly what the guest had handed to
it. A disk that acknowledges a flush and then loses the data is not modelled.

A leaf index seen on the console in two different boots (or twice) is a reused leaf.

Needs root in a container: qemu-system-x86, busybox-static, e2fsprogs, cpio, and a kernel image (fetched with
apt-get download). Uses KVM when /dev/kvm is usable, otherwise software emulation.
"""
import glob
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATE = HERE.parent / "vendor" / "ledger_neuron_lens_gate.py"


def sh(cmd, **kw):
    return subprocess.run(cmd, shell=True, check=True, capture_output=True, text=True, **kw).stdout


def build_guest(build):
    """Kernel from the distribution package, initramfs with busybox, this machine's python3 and the gate."""
    build.mkdir(parents=True, exist_ok=True)
    kdir = build / "kernel"
    if not list(kdir.glob("boot/vmlinuz-*")):
        kdir.mkdir(exist_ok=True)
        dep = sh("apt-cache depends linux-image-virtual | awk '/Depends: linux-image-[0-9]/{print $2}' | head -1").strip()
        mods = dep.replace("linux-image-", "linux-modules-")
        sh(f"cd {kdir} && apt-get download {dep} {mods} >/dev/null && for f in *.deb; do dpkg-deb -x $f .; done")
    vmlinuz = sorted(kdir.glob("boot/vmlinuz-*"))[-1]
    config = sorted(kdir.glob("boot/config-*"))[-1].read_text()
    has = lambda k: f"CONFIG_{k}=y" in config
    if has("VIRTIO_BLK") and has("VIRTIO_PCI"):
        disk_if = "virtio"
    elif has("ATA_PIIX") and has("BLK_DEV_SD"):
        disk_if = "ide"
    else:
        sys.exit("guest kernel has neither virtio-blk nor ata_piix built in")
    assert has("EXT4_FS") and has("SERIAL_8250_CONSOLE"), "guest kernel lacks built-in ext4 or serial console"

    root = build / "root"
    shutil.rmtree(root, ignore_errors=True)
    for d in ("bin", "proc", "sys", "dev", "data", "gate", "usr/bin", "usr/lib", "tmp", "etc"):
        (root / d).mkdir(parents=True)
    bb = shutil.which("busybox")
    assert "statically linked" in sh(f"file -L {bb}"), "busybox must be the static build"
    shutil.copy(bb, root / "bin/busybox")
    for a in ("sh", "mount", "sleep", "mkdir", "poweroff", "cat", "echo", "ls"):
        os.symlink("busybox", root / "bin" / a)
    py = os.path.realpath("/usr/bin/python3")           # the system interpreter, not a venv's
    ver = sh(f"{py} -c 'import sys;print(\"python%d.%d\"%sys.version_info[:2])'").strip()
    shutil.copy(py, root / "usr/bin/python3")
    stdlib = Path(f"/usr/lib/{ver}")
    shutil.copytree(stdlib, root / "usr/lib" / ver, symlinks=False,
                    ignore=shutil.ignore_patterns("test", "tests", "idlelib", "tkinter", "ensurepip", "lib2to3",
                                                  "distutils", "pydoc_data", "turtledemo", "__pycache__", "config-*",
                                                  "dist-packages", "site-packages", "unittest", "venv"))
    libs = set()
    for f in [py] + glob.glob(str(stdlib / "lib-dynload" / "*.so")):
        for line in sh(f"ldd {f} 2>/dev/null || true").splitlines():
            parts = line.split()
            path = parts[2] if "=>" in parts and len(parts) > 3 else (parts[0] if parts and parts[0].startswith("/") else None)
            if path and os.path.exists(path):
                libs.add(path)
    for lib in libs:
        dst = root / lib.lstrip("/")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(os.path.realpath(lib), dst)
    if not (root / "lib64").exists():
        ld = [x for x in libs if "ld-linux" in x]
        if ld and not (root / ld[0].lstrip("/")).exists():
            (root / "lib64").mkdir(exist_ok=True)
            shutil.copy(os.path.realpath(ld[0]), root / "lib64" / os.path.basename(ld[0]))
    shutil.copy(GATE, root / "gate/ledger_neuron_lens_gate.py")
    shutil.copy(HERE / "guest_signer.py", root / "gate/guest_signer.py")
    sh(f"{py} -m compileall -q {root}/gate {root}/usr/lib/{ver}/sqlite3 {root}/usr/lib/{ver}/json >/dev/null 2>&1 || true")
    (root / "init").write_text(
        "#!/bin/sh\n"
        "mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev 2>/dev/null\n"
        "D=''\n"
        "for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30; do\n"
        "  [ -b /dev/vda ] && D=/dev/vda && break; [ -b /dev/sda ] && D=/dev/sda && break; sleep 0.2\n"
        "done\n"
        "[ -z \"$D\" ] && echo 'N1 NODISK' && poweroff -f\n"
        "mount -t ext4 $D /data || { echo 'N1 MOUNTFAIL'; poweroff -f; }\n"
        "mkdir -p /data/ledger\n"
        "export PYTHONHOME=/usr PYTHONHASHSEED=0 PYTHONUNBUFFERED=1 HOME=/tmp\n"
        "/usr/bin/python3 /gate/guest_signer.py\n"
        "echo \"N1 EXIT $?\"\n"
        "poweroff -f\n")
    os.chmod(root / "init", 0o755)
    initrd = build / "initramfs.cpio.gz"
    sh(f"cd {root} && find . | cpio -o -H newc 2>/dev/null | gzip -1 > {initrd}")
    kvm = os.access("/dev/kvm", os.R_OK | os.W_OK)
    return {"vmlinuz": str(vmlinuz), "initrd": str(initrd), "disk_if": disk_if, "accel": "kvm" if kvm else "tcg",
            "kernel_package": vmlinuz.name, "initramfs_bytes": initrd.stat().st_size,
            "qemu": sh("qemu-system-x86_64 --version").splitlines()[0], "python_in_guest": ver}


def boot(g, disk, mode, boot_no, kill_after, log, boot_timeout=180):
    """One boot. kill_after=None lets the guest finish (VERIFY). Returns the N1 lines seen and how it ended."""
    cmd = ["qemu-system-x86_64", "-accel", g["accel"], "-cpu", "max" if g["accel"] == "tcg" else "host", "-m", "448", "-smp", "1",
           "-display", "none", "-monitor", "none", "-serial", "stdio", "-no-reboot", "-nodefaults",
           "-kernel", g["vmlinuz"], "-initrd", g["initrd"],
           "-append", f"console=ttyS0 quiet panic=-1 random.trust_cpu=on n1mode={mode} n1boot={boot_no}",
           "-drive", f"file={disk},format=raw,if={g['disk_if']},cache=writeback"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    lines, first_rel, killed = [], [None], [False]

    def reader():
        for raw in p.stdout:
            s = raw.decode(errors="replace").strip()
            log.write(f"{time.time():.3f} b{boot_no} {s}\n")
            if s.startswith("N1 ") and raw.endswith(b"\n"):
                lines.append(s)
                if s.startswith("N1 REL") and first_rel[0] is None:
                    first_rel[0] = time.time()
    t = threading.Thread(target=reader, daemon=True)
    t.start()
    t0 = time.time()
    while p.poll() is None:
        now = time.time()
        if kill_after is not None and first_rel[0] is not None and now - first_rel[0] >= kill_after:
            p.send_signal(signal.SIGKILL)
            killed[0] = True
            break
        if now - t0 > boot_timeout:
            p.send_signal(signal.SIGKILL)
            break
        time.sleep(0.01)
    p.wait()
    t.join(timeout=5)
    return lines, {"killed_while_signing": killed[0], "boot_to_first_release_s": round(first_rel[0] - t0, 2) if first_rel[0] else None,
                   "wall_s": round(time.time() - t0, 2)}


def stream(g, work, mode, sid, kills, seed):
    d = work / f"{mode}_{sid:03d}"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    disk = d / "disk.img"
    sh(f"truncate -s 96M {disk} && mkfs.ext4 -q -F {disk}")
    rng = random.Random(seed * 100003 + sid)
    released, per_boot, problems = {}, [], []
    with open(d / "console.log", "w") as log:
        for b in range(kills):
            lines, info = boot(g, disk, mode, b, rng.uniform(0.2, 7.0), log)
            opened = next((ln for ln in lines if ln.startswith("N1 OPEN")), None)
            rel = [int(ln.split()[3]) for ln in lines if ln.startswith("N1 REL")]
            start_counter = int(opened.split("counter=")[1]) if opened else None
            if not info["killed_while_signing"]:
                problems.append({"boot": b, "lines": lines[-3:]})
            for q in rel:
                released.setdefault(q, []).append(b)
            per_boot.append({"boot": b, "start_counter": start_counter, "released": len(rel),
                             "first": rel[0] if rel else None, "last": rel[-1] if rel else None, **info,
                             "pragmas": opened.split("mode=")[1] if opened else None})
        lines, info = boot(g, disk, "VERIFY", kills, None, log)
        ver = next((ln for ln in lines if ln.startswith("N1 VERIFY")), "")
    reused = sorted(q for q, bs in released.items() if len(bs) > 1)
    lost = [max(0, per_boot[i]["last"] + 1 - per_boot[i + 1]["start_counter"]) for i in range(len(per_boot) - 1)
            if per_boot[i]["last"] is not None and per_boot[i + 1]["start_counter"] is not None]
    burned = [max(0, per_boot[i + 1]["start_counter"] - per_boot[i]["last"] - 1) for i in range(len(per_boot) - 1)
              if per_boot[i]["last"] is not None and per_boot[i + 1]["start_counter"] is not None]
    for name in ("ledger.sqlite", "ledger.sqlite-wal"):
        subprocess.run(f"debugfs -R 'dump /ledger/{name} {d}/{name}' {disk} >/dev/null 2>&1", shell=True)
    disk.unlink()
    return {"stream": sid, "mode": mode, "boots_killed": sum(b["killed_while_signing"] for b in per_boot),
            "boots_not_killed_while_signing": problems, "leaves_released": sum(len(v) for v in released.values()),
            "distinct_leaves": len(released), "reused_leaves": len(reused), "first_reused": reused[:8],
            "released_leaves_rolled_back_per_cut": lost, "reserved_leaves_never_released_per_cut": burned,
            "final_verify": ver, "per_boot": per_boot}


def main():
    work, out = Path(sys.argv[1]), Path(sys.argv[2])
    streams, kills = int(sys.argv[3]), int(sys.argv[4])
    parallel = int(sys.argv[5]) if len(sys.argv) > 5 else max(1, (os.cpu_count() or 2) - 2)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    g = build_guest(work / "guest")
    res = {"guest": g, "streams_per_mode": streams, "power_cuts_per_stream": kills, "parallel": parallel,
           "work_filesystem": sh(f"stat -f -c %T {work}").strip(), "modes": {}}
    (out / "n1_powercut.result.json").write_text(json.dumps(res, indent=1) + "\n")
    jobs = [(m, s) for s in range(streams) for m in ("FULL", "NORMAL")]
    with ThreadPoolExecutor(parallel) as ex:
        rows = list(ex.map(lambda ms: stream(g, work, ms[0], ms[1], kills, 1226), jobs))
    for mode in ("FULL", "NORMAL"):
        rs = [r for r in rows if r["mode"] == mode]
        lost = [x for r in rs for x in r["released_leaves_rolled_back_per_cut"]]
        burned = [x for r in rs for x in r["reserved_leaves_never_released_per_cut"]]
        res["modes"][mode] = {
            "streams": len(rs), "power_cuts": sum(r["boots_killed"] for r in rs),
            "boots_not_killed_while_signing": sum(len(r["boots_not_killed_while_signing"]) for r in rs),
            "leaves_released": sum(r["leaves_released"] for r in rs),
            "reused_leaves": sum(r["reused_leaves"] for r in rs),
            "streams_with_reuse": sum(r["reused_leaves"] > 0 for r in rs),
            "power_cuts_that_rolled_back_a_released_leaf": sum(x > 0 for x in lost),
            "max_released_leaves_rolled_back_in_one_cut": max(lost) if lost else 0,
            "max_reserved_leaves_never_released_in_one_cut": max(burned) if burned else 0,
            "pragmas_seen": sorted({b["pragmas"] for r in rs for b in r["per_boot"] if b["pragmas"]})[:3],
            "final_chain_ok_streams": sum("chain_ok=True" in r["final_verify"] for r in rs),
            "median_boot_to_first_release_s": sorted(b["boot_to_first_release_s"] or 0 for r in rs for b in r["per_boot"])[len(rs) * kills // 2] if rs else None}
    (out / "n1_streams.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    for r in rows:      # keep each stream's console log and the dumped ledger
        src = work / f"{r['mode']}_{r['stream']:03d}"
        dst = out / "streams" / src.name
        dst.mkdir(parents=True, exist_ok=True)
        for f in src.iterdir():
            shutil.copy(f, dst / f.name)
    f, n = res["modes"]["FULL"], res["modes"]["NORMAL"]
    res["prediction"] = "0 reuse at FULL; at least 1 at NORMAL"
    res["pass"] = bool(f["reused_leaves"] == 0 and f["power_cuts"] > 0 and n["reused_leaves"] >= 1
                       and f["final_chain_ok_streams"] == f["streams"])
    (out / "n1_powercut.result.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps({k: v for k, v in res.items()}, indent=1))


if __name__ == "__main__":
    main()
