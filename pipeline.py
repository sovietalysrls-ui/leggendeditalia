#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""pipeline.py — orchestratore completo "Storie e Leggende di Milano".

Gestisce in sequenza tutte le fasi per ogni storia:
  1. testo/immagini-testo  (milano.py)
  2. voce Kokoro            (voice.py, venv-kokoro)
  3. musica                 (synth_music.py)
  4. immagini               (generate_images.py — SDXL su GPU se libera >=7GB,
                             altrimenti SD-turbo su CPU; dopo la generazione la
                             VRAM viene SEMPRE liberata)
  5. montaggio reel/carousel (assemble.py)
  6. export Desktop + zip

Uso:
  ./pipeline.sh                       # tutte le storie, idempotente (salta il gia' fatto)
  ./pipeline.sh --storia moise --force-image   # forza le immagini di una storia
  ./pipeline.sh --wait-gpu            # attende GPU libera >=7GB, poi lavora in SDXL

Log: pipeline.log  (in tempo reale:  tail -f pipeline.log)
"""
import argparse, os, shutil, subprocess, sys, time, zipfile
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(BASE, "venv", "bin", "python")
VENV_V = os.path.join(BASE, "venv-kokoro", "bin", "python")
# NB: percorsi assoluti reali (in questa sandbox ~ viene riscritto)
DESKTOP = "/home/andrea/Desktop/MilanoIG"
ZIP_OUT = "/home/andrea/Downloads/milano_ig_sdxl_nuovo.zip"
SLUGS = ["re_magi", "biscione", "oca_ambrose", "dragagna",
         "cranio_ospedale", "ultima_cena", "moise"]
NEED_MB = 7000
LOG = os.path.join(BASE, "pipeline.log")

def log(msg):
    line = f"[{datetime.now().strftime('%d/%m %H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")

def run(cmd, cwd=BASE):
    log("$ " + " ".join(cmd))
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)

def free_vram():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free",
                              "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=30)
        return int(out.stdout.strip().splitlines()[0])
    except Exception:
        return 0

def exists(path):
    return os.path.exists(path) and os.path.getsize(path) > 1024

def fase_storia(slug, force_image=False):
    """Esegue le fasi della storia; salta cio' che esiste gia' (idempotente)."""
    import citta_lib
    d = citta_lib.outdir(citta_lib.citta_di(slug), slug)
    sc = f"{d}/sceneggiatura.json"

    # 1) testo
    if not exists(sc):
        log(f"[{slug}] fase 1/6: testo")
        r = run([VENV, f"{BASE}/milano.py", "--storia", slug])
        if r.returncode != 0:
            log(f"[{slug}] ERRORE testo: {r.stderr[-300:]}"); return False
    else:
        log(f"[{slug}] fase 1/6: testo gia' fatto, salto")

    # 2) voce
    if not exists(f"{d}/voce.wav"):
        log(f"[{slug}] fase 2/6: voce")
        r = run([VENV_V, f"{BASE}/voice.py", "--slug", slug])
        if r.returncode != 0:
            log(f"[{slug}] ERRORE voce: {r.stderr[-300:]}"); return False

    # 3) musica
    if not exists(f"{d}/musica.wav"):
        log(f"[{slug}] fase 3/6: musica")
        r = run([VENV_V, f"{BASE}/synth_music.py", "--slug", slug])
        if r.returncode != 0:
            log(f"[{slug}] ATT: musica fallita (continuo senza): {r.stderr[-200:]}")

    # 4) immagini — GPU se libera, altrimenti CPU
    import json
    script = json.load(open(sc, encoding="utf-8"))
    n_tav = len(script["tavole"])
    immagini = [f"{d}/images/tavola_{t['n']:02d}.png" for t in script["tavole"]]
    da_fare = [p for p in immagini if force_image or not exists(p)]
    if da_fare:
        vram = free_vram()
        if vram >= NEED_MB:
            model, dove = "stabilityai/sdxl-turbo", "GPU"
        else:
            model, dove = "stabilityai/sd-turbo", "CPU"
        log(f"[{slug}] fase 4/6: {len(da_fare)} immagini su {dove} "
            f"(VRAM libera {vram}MiB, soglia {NEED_MB})")
        cmd = [VENV, f"{BASE}/generate_images.py", "--storia", slug,
               "--model", model]
        if force_image:
            cmd.append("--force")
        r = run(cmd)
        if r.returncode != 0:
            log(f"[{slug}] ERRORE immagini: {r.stderr[-300:]}"); return False
        log(f"[{slug}] VRAM liberata dopo la generazione (fine fase)")
    else:
        log(f"[{slug}] fase 4/6: immagini gia' fatte, salto")

    # 5) montaggio (reel + carousel + caption)
    if not exists(f"{d}/reel_{slug}.mp4"):
        log(f"[{slug}] fase 5/6: montaggio reel")
        r = run([VENV, f"{BASE}/assemble.py", "--slug", slug])
        if r.returncode != 0:
            log(f"[{slug}] ERRORE montaggio: {r.stderr[-300:]}"); return False
    else:
        log(f"[{slug}] fase 5/6: reel gia' fatto, salto")
    return True

def esporta(slugs):
    import citta_lib
    log(f"fase 6/6: export Desktop + zip")
    os.makedirs(DESKTOP, exist_ok=True)
    for slug in slugs:
        d = citta_lib.outdir(citta_lib.citta_di(slug), slug)
        dd = f"{DESKTOP}/{slug}"
        os.makedirs(dd, exist_ok=True)
        shutil.copy2(f"{d}/reel_{slug}.mp4", DESKTOP)
        shutil.copy2(f"{d}/caption.txt", dd)
        car = f"{d}/carousel"
        if os.path.isdir(car):
            dst = f"{dd}/carousel"
            os.makedirs(dst, exist_ok=True)
            for f in os.listdir(car):
                shutil.copy2(f"{car}/{f}", dst)
    with zipfile.ZipFile(ZIP_OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for slug in slugs:
            for root, _, files in os.walk(f"{DESKTOP}/{slug}"):
                if "/images" in root:
                    continue
                for f in files:
                    p = os.path.join(root, f)
                    z.write(p, os.path.relpath(p, DESKTOP))
    log(f"ZIP: {ZIP_OUT} ({os.path.getsize(ZIP_OUT)/1e6:.0f}MB)")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--citta", default=None,
                    help=f"elabora tutte le storie di questa citta' (registra in citta.json se manca): {', '.join(citta_lib.REG)}")
    ap.add_argument("--storia", nargs="*", default=SLUGS)
    ap.add_argument("--force-image", action="store_true")
    ap.add_argument("--wait-gpu", action="store_true")
    ap.add_argument("--model", default=None, help="forza il modello immagini")
    args = ap.parse_args()

    log(f"=== PIPELINE avviata: {args.storia} ===")
    if args.wait_gpu:
        while True:
            v = free_vram()
            log(f"attendo GPU libera: {v}MiB / {NEED_MB}MiB")
            if v >= NEED_MB:
                break
            time.sleep(180)
    slugs = args.storia
    if args.citta:
        import citta_lib
        c = citta_lib.aggiungi_citta(args.citta)
        slugs = list(citta_lib.archivio(c).keys())
        if not slugs:
            raise SystemExit(f"citta '{c}' registrata ma senza storie in archivio_storie/{c}.json")
        log(f"citta '{c}': {len(slugs)} storie -> {slugs}")
    ok = []
    for slug in slugs:
        if fase_storia(slug, args.force_image):
            ok.append(slug)
    if ok:
        esporta(ok)
    log("=== PIPELINE COMPLETA ===" if len(ok) == len(args.storia)
        else f"=== PIPELINE finita con errori: {set(args.storia)-set(ok)} ===")

if __name__ == "__main__":
    main()
