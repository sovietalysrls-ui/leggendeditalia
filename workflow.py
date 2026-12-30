#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Workflow autonomo: attende la GPU libera, poi rigenera tutto in SDXL e rimonta i pacchetti."""
import json, os, subprocess, time, sys, io, zipfile
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(BASE, "venv", "bin", "python")
LOG = os.path.join(BASE, "workflow.log")
SLUGS = ["biscione", "oca_ambrose", "dragagna", "cranio_ospedale", "ultima_cena", "moise", "re_magi"]
NEED_MB = 7000   # VRAM libera minima per SDXL-turbo
CHECK_S = 180    # intervallo di controllo GPU

def log(msg):
    line = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")

def free_vram():
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=30)
        return int(out.stdout.strip().splitlines()[0])
    except Exception as e:
        log(f"nvidia-smi errore: {e}")
        return 0

def run(cmd, **kw):
    log("$ " + " ".join(cmd))
    return subprocess.run(cmd, cwd=BASE, **kw)

def rigenera_sdxl():
    """Cancella le immagini e le rifà in SDXL-turbo su GPU."""
    import glob
    for slug in SLUGS:
        for p in glob.glob(f"{BASE}/output/{slug}/images/*.png"):
            os.remove(p)
    r = run([VENV, f"{BASE}/generate_images.py", "--model", "stabilityai/sdxl-turbo",
             "--storia"] + SLUGS)
    if r.returncode != 0:
        log("ERRORE generazione SDXL, riprovo al prossimo ciclo GPU")
        return False
    return True

def rimonta():
    for slug in SLUGS:
        r = run([VENV, f"{BASE}/assemble.py", "--slug", slug], capture_output=True, text=True)
        log(f"assemble {slug}: rc={r.returncode}")
    # ZIP finale
    from PIL import Image
    zp = f"{BASE}/output/pacchetto_milano_ig.zip"
    buf = io.BytesIO()
    z = zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED)
    for slug in SLUGS:
        d = f"{BASE}/output/{slug}"
        for f in sorted(os.listdir(f"{d}/carousel")):
            if f.endswith(".png"):
                o = io.BytesIO()
                Image.open(f"{d}/carousel/{f}").convert("RGB").save(o, "JPEG", quality=94)
                z.writestr(f"{slug}/carousel/{f.replace('.png', '.jpg')}", o.getvalue())
        z.write(f"{d}/caption.txt", f"{slug}/caption.txt")
        z.write(f"{d}/anteprima_carousel.png", f"{slug}/anteprima_carousel.png")
    z.close()
    with open(zp, "wb") as f:
        f.write(buf.getvalue())
    log(f"ZIP finale: {os.path.getsize(zp)/1e6:.0f}MB")

def main():
    log(f"workflow avviato. slugs: {SLUGS}. soglia GPU: {NEED_MB}MB")
    ciclo = 0
    while True:
        ciclo += 1
        f = free_vram()
        log(f"ciclo {ciclo}: VRAM libera {f}MiB")
        if f >= NEED_MB:
            log("GPU libera: parte la rigenerazione SDXL")
            if rigenera_sdxl():
                rimonta()
                log("WORKFLOW COMPLETO ✅")
                return 0
        time.sleep(CHECK_S)

if __name__ == "__main__":
    sys.exit(main())
