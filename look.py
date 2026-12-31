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

def togli_bordi(img, max_frac=0.07, soglia=215, max_std=30, salto=18, margine=4):
    """Toglie le cornici bianche che il modello a volte disegna attorno alla tavola
    (stile 'illustrazione': bordo bianco a sinistra/destra o tutto intorno).
    Un lato ha una cornice solo se TUTTE e tre le cose sono vere:
      1. dall'esterno verso l'interno ci sono righe intere quasi bianche e uniformi;
      2. la fascia finisce presto (se arriva al limite e' un cielo o una nebbia, non una cornice);
      3. dove finisce c'e' un salto netto verso l'immagine (un cielo sfuma, una cornice no).
    Poi ritaglia e riporta l'immagine alla misura di prima, riempiendo senza deformare.
    Se non c'e' cornice restituisce l'immagine identica. Deterministico: solo conti sui pixel."""
    g = np.asarray(img.convert("L"), dtype=np.float32)
    h, w = g.shape
    nucleo = np.ones(15, dtype=np.float32) / 15.0

    def liscia(v):
        a = len(v) // 10               # ignoro gli angoli: li scurisce la vignettatura
        return np.convolve(v[a:len(v) - a], nucleo, mode="valid")   # toglie la grana

    def conta(linea, n):
        k = 0
        while k < n:
            v = liscia(linea(k))
            if v.mean() > soglia and v.std() < max_std:
                k += 1
            else:
                break
        if k == 0 or k >= n:
            return 0                   # niente fascia, oppure fascia troppo larga = contenuto
        fuori, dentro = liscia(linea(k - 1)), liscia(linea(min(k + 3, n + 3)))
        return k if float(np.abs(fuori - dentro).mean()) > salto else 0

    mx, my = int(w * max_frac), int(h * max_frac)
    sx = conta(lambda i: g[:, i], mx)
    dx = conta(lambda i: g[:, w - 1 - i], mx)
    su = conta(lambda i: g[i, :], my)
    giu = conta(lambda i: g[h - 1 - i, :], my)
    if not (sx or dx or su or giu):
        return img
    # un po' di margine in piu' sul lato con cornice: il confine e' sfumato
    box = (sx + (margine if sx else 0), su + (margine if su else 0),
           w - dx - (margine if dx else 0), h - giu - (margine if giu else 0))
    tagliata = img.crop(box)
    tw, th = tagliata.size
    scala = max(w / tw, h / th)
    tagliata = tagliata.resize((int(tw * scala + 0.5), int(th * scala + 0.5)), Image.LANCZOS)
    w2, h2 = tagliata.size
    return tagliata.crop(((w2 - w) // 2, (h2 - h) // 2, (w2 - w) // 2 + w, (h2 - h) // 2 + h))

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
