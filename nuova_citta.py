#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Aggiunge una nuova citta' al progetto (registra in citta.json, crea archivio vuoto).
Esempio:  python nuova_citta.py bergamo
         python nuova_citta.py bergamo --nome Bergamo
         python nuova_citta.py roma --nome Roma --stories stories_roma.json
"""
import argparse, json, os, sys
import citta_lib

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug", help="slug citta' (minuscolo, senza spazi): bergamo, roma, ...")
    ap.add_argument("--nome", default=None, help="nome mostrato (default: capitalize dello slug)")
    ap.add_argument("--stories", default=None, help="file JSON con le storie da importare nel formato archivio")
    args = ap.parse_args()
    c = citta_lib.aggiungi_citta(args.slug, args.nome)
    print(f"citta' registrata: {c}")
    if args.stories:
        if not os.path.exists(args.stories):
            raise SystemExit(f"file non trovato: {args.stories}")
        d = json.load(open(args.stories, encoding="utf-8"))
        target = f"{citta_lib.BASE}/{citta_lib.REG[c]['archivio']}"
        os.makedirs(os.path.dirname(target), exist_ok=True)
        json.dump(d, open(target, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print(f"archivio scritto: {target} ({len(d)} storie)")
    else:
        print(f"archivio vuoto creato: {citta_lib.REG[c]['archivio']}")
        print("aggiungi le storie in formato JSON (vedi archivio_storie/milano.json) oppure usa --stories")
    print("\nOra puoi lanciare: python pipeline.py --citta", c)

if __name__ == "__main__":
    main()
