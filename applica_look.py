# -*- coding: utf-8 -*-
"""applica_look.py — Applica il look finale (grana + vignettatura) alle tavole.

Uso:
  applica_look.py --slug milano/re_magi --tavola 1   # una sola tavola
  applica_look.py --slug milano/re_magi             # tutte le tavole

Idempotente: se l'immagine è già stata graded (stamp in .look_ok/) non la tocca.
"""
import argparse, os
from PIL import Image
import look as look_mod

BASE = os.path.dirname(os.path.abspath(__file__))

ap = argparse.ArgumentParser()
ap.add_argument("--slug", required=True)
ap.add_argument("--tavola", type=int, help="numero tavola (opzionale, se omesso applica a tutte)")
args = ap.parse_args()

import citta_lib
_C = citta_lib.citta_di(args.slug)
FDIR = f"{citta_lib.outdir(_C, args.slug)}/images"

files = []
if args.tavola:
    p = f"{FDIR}/tavola_{args.tavola:02d}.png"
    if os.path.exists(p):
        files.append(p)
else:
    for f in sorted(os.listdir(FDIR)):
        if f.startswith("tavola_") and f.endswith(".png"):
            files.append(f"{FDIR}/{f}")

for p in files:
    if look_mod.gia_graded(p):
        print(f"[skip] {os.path.basename(p)} già graded")
        continue
    look_mod.grade_e_stamp(p)
    print(f"[ok] {os.path.basename(p)} graded")

print(f"Done. {len(files)} immagini controllate.")
