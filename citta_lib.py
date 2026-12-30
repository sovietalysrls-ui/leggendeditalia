# -*- coding: utf-8 -*-
"""Registro citta' e path canonici. Ogni script usa SOLO queste funzioni,
cosi' aggiungere una citta' nuova non tocca nessun altro file."""
import json, os

BASE = os.path.dirname(os.path.abspath(__file__))
REG = json.load(open(f"{BASE}/citta.json", encoding="utf-8"))

def citta_di(slug):
    """slug storia -> nome citta'"""
    for c, info in REG.items():
        arch = f"{BASE}/{info['archivio']}"
        if os.path.exists(arch) and slug in json.load(open(arch, encoding="utf-8")):
            return c
    raise KeyError(f"slug sconosciuto: {slug}")

def slug_of(citta, story):
    return f"{citta}/{story}"

def outdir(citta, story):
    return f"{BASE}/output/{citta}/{story}"

def archivio(citta):
    p = f"{BASE}/{REG[citta]['archivio']}"
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}

def citta_esiste(citta):
    return citta in REG

def aggiungi_citta(citta, nome=None):
    citta = citta.strip().lower()
    if citta not in REG:
        REG[citta] = {
            "nome": nome or citta.capitalize(),
            "titolo_sito": f"{(nome or citta).upper()} · STORIE, RACCONTI E LEGGENDE",
            "apribile": f"Storie, racconti e leggende di {nome or citta.capitalize()}",
            "archivio": f"archivio_storie/{citta}.json",
        }
        json.dump(REG, open(f"{BASE}/citta.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return citta
