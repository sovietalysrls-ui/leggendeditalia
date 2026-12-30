#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""nuova_storia.py — Aggiunge una NUOVA storia a una citta', con controllo
duplicati globale (db_storie.json).

Esempi:
  python nuova_storia.py --citta bergamo --titolo "La Befana della Cavana" --keywords "befana,strega,cavana"
  python nuova_storia.py --citta roma --titolo "I Quattro Fili" --keywords "rope,oracolo" --stories stories.json
  python nuova_storia.py --citta milano --titolo "..." --keywords "..." --check   # solo controllo

Cosa fa:
 1. Se la citta' non esiste la registra (citta.json + archivio vuoto)
 2. Controlla il DB globale: titolo uguale/quasi uguale o >=2 keyword in
    comune con una storia della STESSA citta' => BLOCCA (usa --force per ignorare)
 3. Crea la voce nell'archivio della citta' (archivio_storie/<citta>.json):
    - con --stories <file.json>: importa lo sceneggiatura completa
    - altrimenti: scheletro da compilare (hook/setup/... + caption vuota)
 4. Registra la storia nel DB globale
Poi:  python pipeline.py --slug <slug>   (o lancia da studio)
"""
import argparse, json, os, sys
import citta_lib
import db_storie

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--citta", required=True)
    ap.add_argument("--titolo", required=True)
    ap.add_argument("--keywords", default="", help="parole chiave anti-duplicato, separate da virgola")
    ap.add_argument("--stories", default=None, help="file JSON con lo sceneggiatura completo (formato archivio)")
    ap.add_argument("--check", action="store_true", help="solo controllo duplicati, non scrive nulla")
    ap.add_argument("--force", action="store_true", help="crea anche se riscontra un duplicato")
    args = ap.parse_args()

    kw = [k.strip() for k in args.keywords.split(",") if k.strip()]
    c = args.citta.strip().lower()

    # 1. controllo duplicati PRIMA di toccare qualsiasi file
    dup, motivo = db_storie.controllo_duplicato(c, args.titolo, kw)
    if dup:
        if args.check or not args.force:
            print(f"[BLOCCATO] storia gia' presente: {motivo}")
            print("Suggerimento: usa --force solo se vuoi davvero rifarla, oppure cambia titolo/keyword.")
            sys.exit(1)
        print(f"[attenzione] duplicato ({motivo}) ma --force: proseguo")

    if args.check:
        print("[ok] nessun duplicato, la storia e' nuova")
        sys.exit(0)

    # 2. citta' esistente o nuova
    if not citta_lib.citta_esiste(c):
        citta_lib.aggiungi_citta(c)
        print(f"[ok] citta' registrata: {c}")

    # 3. voce nell'archivio
    arch_path = f"{citta_lib.BASE}/{citta_lib.REG[c]['archivio']}"
    arch = citta_lib.archivio(c)
    slug = db_storie._slugify(args.titolo).replace("-", "_")
    if slug in arch:
        # slug gia' usato: suffisso numerico
        i = 2
        while f"{slug}_{i}" in arch:
            i += 1
        slug = f"{slug}_{i}"

    if args.stories:
        if not os.path.exists(args.stories):
            sys.exit(f"file non trovato: {args.stories}")
        d = json.load(open(args.stories, encoding="utf-8"))
        # accetta sia il formato "archivio" ({slug: {...}}) sia la storia singola
        storia = d.get(slug) or (list(d.values())[0] if len(d) == 1 else d)
        arch[slug] = storia
        print(f"[ok] sceneggiatura importata da {args.stories}: {len(storia.get('tavole', []))} tavole")
    else:
        ruoli = ["hook", "setup"] + ["sviluppo"] * 8 + ["payoff", "CTA"]
        storia = {
            "titolo": args.titolo,
            "slug": slug,
            "caption": "TODO: caption Instagram",
            "tavole": [
                {"n": i + 1, "ruolo": r, "overlay": "TODO overlay",
                 "prompt": "TODO prompt", "umore": "mistero", "epoca": "medieval period, middle ages"}
                for i, r in enumerate(ruoli)
            ],
        }
        arch[slug] = storia
        print(f"[ok] scheletro creato con {len(ruoli)} tavole TODO (lancia lo scrittore automatico dallo studio, oppure compila a mano)")

    os.makedirs(os.path.dirname(arch_path), exist_ok=True)
    json.dump(arch, open(arch_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"[ok] archivio aggiornato: {arch_path} ({len(arch)} storie in {c})")

    # 4. registrazione nel DB globale
    ok, motivo = db_storie.crea_storia(c, args.titolo, kw, force=True)
    print(f"[ok] registro globale aggiornato (db_storie.json)")

    print(f"\nStoria: {c}/{slug}")
    print(f"Prossimo passo:  python pipeline.py --slug {slug}")

if __name__ == "__main__":
    main()
