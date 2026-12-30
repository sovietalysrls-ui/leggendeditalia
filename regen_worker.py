# -*- coding: utf-8 -*-
"""Rigenera UNA tavola con nuovo seed. Usato da studio.py:
python regen_worker.py --slug X --n 5"""
import argparse, random, sys
import torch
from diffusers import AutoPipelineForText2Image
import json, os, shutil

# modello capace (Juggernaut/SDXL Base) se la GPU ha VRAM a sufficienza:
# stessa scelta del batch in generate_images.py
from generate_images import carica_capable, CAPABLE_STEPS, CAPABLE_CFG

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
# Steesso motore e stesse regole del batch principale: mai piu' stili diversi.
from generate_images import STYLE, ERA_FIX, FIGURE_FIX, FIGURE_RE, NEG
NEED_MB = 7000

ap = argparse.ArgumentParser()
ap.add_argument("--slug", required=True)
ap.add_argument("--n", type=int, required=True)
args = ap.parse_args()

import citta_lib
_C = citta_lib.citta_di(args.slug)
p = f"{citta_lib.outdir(_C, args.slug)}/sceneggiatura.json"
d = json.load(open(p, encoding="utf-8"))
t = [x for x in d["tavole"] if x["n"] == args.n][0]
out = f"{citta_lib.outdir(_C, args.slug)}/images/tavola_{args.n:02d}.png"
import time
if os.path.exists(out):
    # backup veloce (ultima versione) + cronologia completa e permanente
    shutil.copy(out, out.replace(".png", "_bak.png"))
    hist = f"{citta_lib.outdir(_C, args.slug)}/images/history"
    os.makedirs(hist, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    shutil.copy(out, f"{hist}/tavola_{args.n:02d}_{ts}.png")

# Scegli il motore: SDXL-Turbo se c'e' GPU con VRAM libera (o anche su CPU),
# mai SD-turbo: look diverso e peggiore rispetto al resto del pacchetto.
import subprocess
def free_vram():
    try:
        o = subprocess.run(["nvidia-smi", "--query-gpu=memory.free",
                            "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=30)
        return int(o.stdout.strip().splitlines()[0])
    except Exception:
        return 0

v = free_vram()
capable = torch.cuda.is_available() and v >= 7000
if capable:
    print(f"GPU libera ({v}MiB): modello CAPACE su GPU", flush=True)
    pipe, _desc = carica_capable(torch.float16)
    pipe = pipe.to("cuda")
    dev = "cuda"
else:
    # riserva: turbo (GPU se basta, altrimenti CPU). Mai sd-turbo.
    if torch.cuda.is_available() and v >= NEED_MB:
        model, dev, dtype = "stabilityai/sdxl-turbo", "cuda", torch.float16
        print(f"GPU libera ({v}MiB): SDXL-Turbo su GPU", flush=True)
    else:
        model, dev, dtype = "stabilityai/sdxl-turbo", "cpu", torch.float32
        print(f"niente GPU libera ({v}MiB): SDXL-Turbo su CPU (~2 min)", flush=True)
    pipe = AutoPipelineForText2Image.from_pretrained(model, torch_dtype=dtype).to(dev)
pipe.set_progress_bar_config(disable=True)
# Stessa identica logica del batch (build_prompt), col tokenizer della pipeline:
# il vecchio CLIPTokenizer.from_pretrained(model) caricava un tokenizer VUOTO
# (vocab=2) e il fit a 77 token azzerava la scena -> tavole tutte uguali.
from generate_images import NEG, FIGURE_RE, MODERN_NEG, build_prompt
tok = pipe.tokenizer
if tok.vocab_size < 10000:
    raise SystemExit(f"ERRORE: tokenizer corrotto (vocab={tok.vocab_size})")
fig = bool(FIGURE_RE.search(t["prompt"]))
prompt = build_prompt(t, tok)
# Capace: 28 step, guidance vera, negativi SEMPRE attivi (stessi valori del batch).
# Turbo: 4 step; con cfg=0.0 i negativi vengono ignorati da diffusers: per le
# scene con figure usiamo guidance 2.0 + NEG veri, paesaggi cfg 0.0.
g = torch.Generator(dev).manual_seed(random.randint(1, 10**9))
if capable:
    kw = dict(num_inference_steps=CAPABLE_STEPS, guidance_scale=CAPABLE_CFG,
              negative_prompt=NEG + ", " + MODERN_NEG,
              width=832, height=1472)
else:
    kw = dict(num_inference_steps=4,
               guidance_scale=(3.0 if fig else 0.0),
               negative_prompt=(NEG + ", " + MODERN_NEG) if fig else None,
               width=1024, height=1280)
# se il modello del chat ha rioccupato la GPU, la elimina: l'utente ha gia'
# scelto di tenere la scheda libera per il modello capace
from generate_images import _proc_esterne_gpu, _svuota_da_esterni
if capable:
    _est = _proc_esterne_gpu()
    if _est:
        _svuota_da_esterni()
        print(f"GPU rioccupata da {', '.join(n for _, _, n in _est)}: eliminata.", flush=True)
        torch.cuda.empty_cache()
try:
    img = pipe(prompt, generator=g, **kw).images[0]
except torch.cuda.OutOfMemoryError:
    torch.cuda.empty_cache()
    if capable and _proc_esterne_gpu():
        _svuota_da_esterni()
        img = pipe(prompt, generator=g, **kw).images[0]
    else:
        raise
# look finale (grana+vignettatura) incorporato: stesso filtro delle batch
import look as look_mod
img.convert("RGB")
img = look_mod.film_grade(img.convert("RGB"))
img.save(out)
sp = f"{os.path.dirname(out)}/.look_ok/{os.path.basename(out)}.txt"
os.makedirs(os.path.dirname(sp), exist_ok=True)
open(sp, "w").write("look1\n")
try:
    torch.cuda.empty_cache()
except Exception:
    pass
print("rigenerata tavola", args.n)
