# -*- coding: utf-8 -*-
"""Copertina brand e schermata finale: stesso template per tutte le storie, con la citta' giusta.
Uso: python cover.py --slug slug1 slug2 [--citta bergamo]"""
import argparse, os
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import citta_lib

BASE = os.path.dirname(os.path.abspath(__file__))
W, H = 1080, 1920
SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
SERIF_I = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

GOLD = (200, 170, 90)
GOLD_LIGHT = (225, 200, 130)
CREAM = (245, 240, 228)

def spaced_text(d, cx, y, text, font, fill, tracking):
    """testo centrato con letter-spacing, ritorna l'altezza usata"""
    widths = [d.textbbox((0, 0), ch, font=font)[2] for ch in text]
    total = sum(widths) + tracking * (len(text) - 1)
    x = cx - total / 2
    for ch, wch in zip(text, widths):
        d.text((x, y), ch, font=font, fill=fill)
        x += wch + tracking
    return total

def _citta(slug, citta):
    if citta:
        return citta
    try:
        return citta_lib.citta_di(slug)
    except KeyError:
        return "milano"

def _fondo():
    """fondo comune a copertina e schermata finale: gradiente scuro, alone dorato, doppia cornice."""
    img = Image.new("RGB", (W, H), (6, 10, 13))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(8 + 10 * (1 - t)), int(16 + 14 * (1 - t)), int(20 + 12 * (1 - t))))
    halo = Image.new("RGB", (W, H), (86, 66, 30))
    mask = Image.new("L", (W, H), 0)
    cx, cy = W // 2, int(H * 0.40)
    ImageDraw.Draw(mask).ellipse([cx - 380, cy - 380, cx + 380, cy + 380], fill=255)
    img.paste(halo, (0, 0), mask.filter(ImageFilter.GaussianBlur(220)))
    d = ImageDraw.Draw(img)
    for m, wd, col in [(60, 3, GOLD), (76, 1, (140, 115, 60))]:
        d.rectangle([m, m, W - m, H - m], outline=col, width=wd)
    for (x0, y0) in [(60, 60), (W - 60, 60), (60, H - 60), (W - 60, H - 60)]:
        d.ellipse([x0 - 7, y0 - 7, x0 + 7, y0 + 7], fill=GOLD)
    return img, d

def _riga_centrata(d, y, testo, font_path, size0, fill, max_w=W - 260, minimo=34):
    """scrive una riga centrata, rimpicciolendo il carattere finche' sta nella cornice.
    Ritorna l'altezza della riga."""
    size = size0
    while True:
        f = ImageFont.truetype(font_path, size)
        bb = d.textbbox((0, 0), testo, font=f)
        if bb[2] - bb[0] <= max_w or size <= minimo:
            break
        size -= 2
    d.text(((W - (bb[2] - bb[0])) / 2 - bb[0], y), testo, font=f, fill=fill)
    return int(size * 1.22)

def make_chiusura(slug, citta=None):
    """schermata finale del reel: invito a mettere like, seguire e commentare.
    Stesso stile della copertina, uguale per tutte le storie. I testi stanno in
    citta_lib.CHIUSURA_DEFAULT."""
    citta = _citta(slug, citta)
    tx = citta_lib.chiusura(citta)
    img, d = _fondo()
    y = 560
    if tx.get("sopra"):
        spaced_text(d, W // 2, y, tx["sopra"], ImageFont.truetype(SANS, 40), GOLD_LIGHT, 14)
    y = 670
    for riga in tx.get("grande") or []:
        y += _riga_centrata(d, y, riga, SERIF, 104, CREAM)
    y += 46
    d.line([(W // 2 - 200, y), (W // 2 - 30, y)], fill=GOLD, width=2)
    d.line([(W // 2 + 30, y), (W // 2 + 200, y)], fill=GOLD, width=2)
    d.polygon([(W // 2, y - 14), (W // 2 + 14, y), (W // 2, y + 14), (W // 2 - 14, y)], fill=GOLD)
    y += 64
    for riga in tx.get("domanda") or []:
        y += _riga_centrata(d, y, riga, SERIF_I, 62, GOLD_LIGHT)
    y += 54
    if tx.get("sotto"):
        f_sotto = ImageFont.truetype(SANS, 36)
        larg = spaced_text(d, W // 2, y, tx["sotto"], f_sotto, CREAM, 8)
        # freccia verso il basso: i commenti stanno sotto il video
        ya = y + 86
        d.line([(W // 2, ya), (W // 2, ya + 46)], fill=GOLD, width=4)
        d.polygon([(W // 2 - 16, ya + 40), (W // 2 + 16, ya + 40), (W // 2, ya + 66)], fill=GOLD)
    out = f"{citta_lib.outdir(citta, slug)}/images/chiusura.png"
    os.makedirs(os.path.dirname(out), exist_ok=True)
    img.save(out)
    print("chiusura:", out)
    return out

def make_cover(slug, titolo=None, citta=None):
    """copertina brand: identica per tutte le storie, con il nome della citta'."""
    citta = _citta(slug, citta)
    nome_citta = citta_lib.REG.get(citta, {}).get("nome", citta).upper()
    img = Image.new("RGB", (W, H), (6, 10, 13))
    d = ImageDraw.Draw(img)
    # gradiente verticale teal-scuro -> nero
    for y in range(H):
        t = y / H
        r = int(8 + 10 * (1 - t)); g = int(16 + 14 * (1 - t)); b = int(20 + 12 * (1 - t))
        d.line([(0, y), (W, y)], fill=(r, g, b))
    # alone dorato centrale dietro il titolo (glow vero, con alpha)
    halo = Image.new("RGB", (W, H), (86, 66, 30))
    mask = Image.new("L", (W, H), 0)
    dm = ImageDraw.Draw(mask)
    cx, cy = W // 2, int(H * 0.40)
    dm.ellipse([cx - 380, cy - 380, cx + 380, cy + 380], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(220))
    img.paste(halo, (0, 0), mask)
    d = ImageDraw.Draw(img)
    # doppia cornice dorata
    for m, wd, col in [(60, 3, GOLD), (76, 1, (140, 115, 60))]:
        d.rectangle([m, m, W - m, H - m], outline=col, width=wd)
    # piccoli ornamenti agli angoli
    for (x0, y0) in [(60, 60), (W - 60, 60), (60, H - 60), (W - 60, H - 60)]:
        d.ellipse([x0 - 7, y0 - 7, x0 + 7, y0 + 7], fill=GOLD)

    f_top = ImageFont.truetype(SANS, 40)
    f_big = ImageFont.truetype(SERIF, 168)
    f_mid = ImageFont.truetype(SERIF, 96)
    f_small = ImageFont.truetype(SERIF_I, 56)

    # blocco titolo, centrato verticalmente
    #   STORIE · RACCONTI   (oro, spaziato)
    #   e LEGGENDE          (cream grande)
    #   di                  (corsivo oro)
    #   MILANO              (cream gigante)
    spaced_text(d, W // 2, 560, "STORIE  \u00b7  RACCONTI", f_top, GOLD_LIGHT, 16)
    spaced_text(d, W // 2, 660, "E LEGGENDE", f_mid, CREAM, 10)
    bb = d.textbbox((0, 0), "di", font=f_small)
    d.text(((W - bb[2] + bb[0]) / 2, 810), "di", font=f_small, fill=GOLD_LIGHT)
    # linea + rombo sotto
    y_div = 940
    d.line([(W//2 - 200, y_div), (W//2 - 30, y_div)], fill=GOLD, width=2)
    d.line([(W//2 + 30, y_div), (W//2 + 200, y_div)], fill=GOLD, width=2)
    d.polygon([(W//2, y_div - 14), (W//2 + 14, y_div), (W//2, y_div + 14), (W//2 - 14, y_div)], fill=GOLD)
    # auto-shrink del nome citta' per tenerlo dentro la cornice
    size, trk = 168, 24
    while size > 72:
        f_big = ImageFont.truetype(SERIF, size)
        total = sum(d.textbbox((0, 0), ch, font=f_big)[2] for ch in nome_citta) + trk * (len(nome_citta) - 1)
        if total <= W - 280:
            break
        size -= 4
    spaced_text(d, W // 2, 1000, nome_citta, f_big, CREAM, trk)
    out = f"{citta_lib.outdir(citta, slug)}/images/cover.png"
    os.makedirs(os.path.dirname(out), exist_ok=True)
    img.save(out)
    print("cover:", out)
    return out

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", nargs="+", required=True)
    ap.add_argument("--titolo", default=None)
    ap.add_argument("--citta", default=None)

    a = ap.parse_args()
    for s in a.slug:
        make_cover(s, a.titolo, a.citta)
        make_chiusura(s, a.citta)
