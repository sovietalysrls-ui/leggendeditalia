# -*- coding: utf-8 -*-
"""look.py — UNICA fonte di verita' per il look finale delle immagini.

film_grade() viene applicato UNA volta sola al salvataggio di ogni tavola
(generate_images.py e regen_worker.py) e mai piu': assemble.py legge gia'
con grana e vignettatura incorporate. ISEMPOTENZA: ogni immagine graded
ha uno stamp in images/.look_ok/<nome>.txt, cosi' le migrazioni o
ri-esecuzioni non applicano mai la grana due volte (grana doppia = brutta).
"""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

def film_grade(img, grain=14, vignette=0.45):
    """grana fotografica + vignettatura: unify look su tutta la citta'."""
    w, h = img.size
    arr = np.array(img.convert("RGB"), dtype=np.int16)
    noise = np.random.default_rng(42).normal(0, grain, (h, w, 1)).astype(np.int16)
    arr = np.clip(arr + noise, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr)
    mask = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mask)
    d.ellipse([-w * 0.35, -h * 0.35, w * 1.35, h * 1.35], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(int(w * 0.18)))
    dark = Image.new("RGB", (w, h), (2, 2, 6))
    img = Image.composite(img, dark, Image.blend(mask, Image.new("L", (w, h), 255), vignette * 0.5))
    return img

def _stamp_path(img_path):
    return os.path.join(os.path.dirname(img_path), ".look_ok",
                        os.path.basename(img_path) + ".txt")

def gia_graded(img_path):
    return os.path.exists(_stamp_path(img_path))

def grade_e_stamp(img_path):
    """Applica il look a un PNG esistente e marca lo stamp (idempotente:
    se gia' graded NON tocca nulla)."""
    if gia_graded(img_path):
        return False
    img = Image.open(img_path).convert("RGB")
    img = film_grade(img)
    img.save(img_path)
    sp = _stamp_path(img_path)
    os.makedirs(os.path.dirname(sp), exist_ok=True)
    with open(sp, "w") as f:
        f.write("look1\n")
    return True
