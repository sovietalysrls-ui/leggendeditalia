# -*- coding: utf-8 -*-
"""Copertina brand: stesso template per tutte le storie, ma con la citta' giusta.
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

def make_cover(slug, titolo=None, citta=None):
    """copertina brand: identica per tutte le storie, con il nome della citta'."""
    if not citta:
        try:
            citta = citta_lib.citta_di(slug)
        except KeyError:
            citta = "milano"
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
