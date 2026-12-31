#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
🏛️  MILANO IG PIPELINE — generatore di caroselli Instagram su storie di Milano.

Uso:
    python milano.py --storia biscione oca_ambrose dragagna cranio_ospedale ultima_cena
    python milano.py --storia <slug> --solo testo     # scrive solo la sceneggiatura

Le storie stanno in archivio_storie/ (una cartella per citta', slug -> 12 tavole + caption).
Ogni storia vive in output/<slug>/ : sceneggiatura.json, images/, carousel/,
reel_frames/, musica.wav, reel_<slug>.mp4, caption.txt.
Le immagini già generate vengono saltate (cache).
"""
import argparse, json, os, subprocess, sys

BASE = os.path.dirname(os.path.abspath(__file__))
VENV_PY = os.path.join(BASE, "venv", "bin", "python")
import citta_lib

def archivio_di(slug):
    """archivio della citta' a cui appartiene lo slug (cache per citta')"""
    c = citta_lib.citta_di(slug)
    return c, citta_lib.archivio(c)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--storia", nargs="+", required=True,
                    help="slug storia di qualsiasi citta' registrata (vedi citta.json)")
    ap.add_argument("--solo-testo", action="store_true",
                    help="scrive solo le sceneggiature (niente immagini/video)")
    args = ap.parse_args()

    citta_cache = {}
    for s in args.storia:
        try:
            citta_cache[s] = citta_lib.citta_di(s)
        except KeyError:
            raise SystemExit(f"Slug sconosciuto: {s}. Storie disponibili: {citta_lib.all_slugs() if hasattr(citta_lib,'all_slugs') else [x for c in citta_lib.REG for x in citta_lib.archivio(c)]}")

    # 1. sceneggiature
    for slug in args.storia:
        c = citta_cache[slug]
        d = citta_lib.archivio(c)[slug]
        outdir = citta_lib.outdir(c, slug)
        os.makedirs(outdir, exist_ok=True)
        json.dump(d, open(f"{outdir}/sceneggiatura.json", "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        print(f"[{c}/{slug}] sceneggiatura: {d['titolo']} ({len(d['tavole'])} tavole)")
    if args.solo_testo:
        return

    # 2. immagini (un solo caricamento del modello per tutte le storie)
    subprocess.run([VENV_PY, f"{BASE}/generate_images.py", "--storia"] + args.storia, check=True)

    # 3. musica + assemblaggio per ogni storia
    for slug in args.storia:
        print(f"\n{'='*50}\n[{slug}] musica...\n{'='*50}")
        subprocess.run([VENV_PY, f"{BASE}/synth_music.py", "--slug", slug], check=True)
        print(f"[{slug}] assemblaggio carousel + reel...")
        subprocess.run([VENV_PY, f"{BASE}/assemble.py", "--slug", slug], check=True)

    print("\n🎬 PIPELINE COMPLETO.")
    for slug in args.storia:
        o = citta_lib.outdir(citta_lib.citta_di(slug), slug)
        print(f"  {o}/ -> carousel/, reel_{slug}.mp4, musica.wav, caption.txt")

if __name__ == "__main__":
    main()
