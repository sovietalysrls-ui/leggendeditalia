#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""db_storie.py — Database SQLite delle storie per deduplica tra citta'.

Uso:
  db_storie.py --citta milano --titolo "Il serpente e i Visconti" --keywords "serpente,visconti,biscione"
  db_storie.py --citta bergamo --titolo "La Befana di Bergamo" --keywords "befana,strega,cavana"
  db_storie.py --check milano "Il serpente e i Visconti" --keywords "serpente,visconti"   # solo controllo

Il DB SQLite (db_storie.db) e' un piccolo database relazionale con:
- tabella storie: id, slug, citta, titolo, keywords (JSON), created_at
- indici per citta' e keywords

Deduplica:
- esatta: stesso titolo nella stessa citta'
- fuzzy: almeno 2 keyword in comune con una storia esistente della STESSA citta'
  (storie di citta' diverse non si escludono: lo stesso santo o la stessa
  leggenda possono viverne in piu' di una con versioni diverse).

Funzioni principali:
- crea_storia(citta, titolo, keywords): crea se nuova, ritorna (ok, motivo)
- controllo_duplicato(citta, titolo, keywords): (duplicato: bool, motivo: str)
- lista(citta=None): tutte le storie, eventualmente filtrate per citta'
"""
import json, os, re, sqlite3, unicodedata
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = f"{BASE}/db_storie.db"

def _conn():
    """Apre la connessione SQLite."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def _init():
    """Crea la tabella se non esiste."""
    with _conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS storie (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT NOT NULL,
                citta TEXT NOT NULL,
                titolo TEXT NOT NULL,
                keywords TEXT NOT NULL DEFAULT '[]',  -- JSON array di stringhe
                created_at TEXT NOT NULL,
                UNIQUE(citta, slug)
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_citta ON storie(citta)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_titolo ON storie(titolo)")

def _norm(s):
    """Normalizzazione per confronto: minuscolo, senza accenti, token alfanumerici."""
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return set(re.findall(r"[a-z0-9]+", s))

def _slugify(s):
    """Slug da titolo: minuscolo, senza accenti, trattori invece di spazi."""
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"[^\w\s-]", "", s).strip().lower()
    s = re.sub(r"[\s_-]+", "-", s)
    return s

def _keywords_to_set(kw_list):
    """Converte lista keywords in set normalizzato."""
    return {k.strip().lower() for k in kw_list if k.strip()}

def controllo_duplicato(citta, titolo, keywords=None):
    """(duplicato, motivo). Duplicato se titolo uguale nella stessa citta'
    o almeno 2 keyword in comune con una storia della stessa citta'."""
    _init()
    t_norm = _norm(titolo)
    kw_norm = _keywords_to_set(keywords or [])
    with _conn() as conn:
        rows = conn.execute("SELECT titolo, keywords, slug FROM storie WHERE LOWER(citta)=LOWER(?)", (citta,)).fetchall()
        for row in rows:
            # titolo esattamente o quasi uguale
            s_norm = _norm(row["titolo"])
            if t_norm and t_norm == s_norm:
                return True, f"titolo identico a '{row['titolo']}' ({row['slug']})"
            # titolo con alta sovrapposizione (>70% token in comune)
            if t_norm and s_norm:
                inter = len(t_norm & s_norm)
                union = len(t_norm | s_norm)
                if union and inter / union > 0.7:
                    return True, f"titolo quasi identico a '{row['titolo']}' ({row['slug']})"
            # almeno 2 keyword in comune
            s_kw = _keywords_to_set(json.loads(row["keywords"]))
            comuni = kw_norm & s_kw
            if len(comuni) >= 2:
                return True, f"keywords in comune ({', '.join(sorted(comuni))}) con '{row['titolo']}' ({row['slug']})"
    return False, ""

def esiste(citta, titolo):
    dup, _ = controllo_duplicato(citta, titolo)
    return dup

def crea_storia(citta, titolo, keywords=None, force=False):
    """Aggiunge la storia al DB. Ritorna (ok, motivo)."""
    dup, motivo = controllo_duplicato(citta, titolo, keywords)
    if dup and not force:
        return False, motivo
    _init()
    slug = _slugify(titolo)
    now = datetime.utcnow().isoformat()
    kw_json = json.dumps([k.strip().lower() for k in (keywords or []) if k.strip()])
    with _conn() as conn:
        try:
            conn.execute(
                "INSERT INTO storie (slug, citta, titolo, keywords, created_at) VALUES (?, ?, ?, ?, ?)",
                (slug, citta.lower(), titolo, kw_json, now)
            )
        except sqlite3.IntegrityError:
            # slug gia' presente: suffisso numerico
            i = 2
            while True:
                new_slug = f"{slug}-{i}"
                try:
                    conn.execute(
                        "INSERT INTO storie (slug, citta, titolo, keywords, created_at) VALUES (?, ?, ?, ?, ?)",
                        (new_slug, citta.lower(), titolo, kw_json, now)
                    )
                    break
                except sqlite3.IntegrityError:
                    i += 1
    return True, ""

def elimina(citta, titolo=None, slug=None):
    """Rimuove una storia dal DB. Attenzione: il slug nel DB e' deriva dal
    TITOLO (_slugify), non dal nome cartella dello studio: per questo si
    accetta sia titolo (match esatto, senza distinzione maiuscole) sia slug.
    Ritorna True se almeno una riga e' stata rimossa."""
    cond, args = [], []
    if titolo:
        cond.append("LOWER(titolo)=LOWER(?)"); args.append(titolo)
    if slug:
        cond.append("slug=?"); args.append(slug)
    if not cond:
        return False
    with _conn() as conn:
        cur = conn.execute(f"DELETE FROM storie WHERE LOWER(citta)=LOWER(?) AND ({' OR '.join(cond)})",
                           [citta, *args])
        return cur.rowcount > 0

def lista(citta=None):
    """Ritorna la lista delle storie come dizionari, eventualmente filtrate per citta'."""
    _init()
    with _conn() as conn:
        if citta:
            rows = conn.execute("SELECT * FROM storie WHERE LOWER(citta)=LOWER(?) ORDER BY created_at", (citta,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM storie ORDER BY created_at").fetchall()
    result = []
    for row in rows:
        result.append({
            "id": row["id"],
            "slug": row["slug"],
            "citta": row["citta"],
            "titolo": row["titolo"],
            "keywords": json.loads(row["keywords"]),
            "created_at": row["created_at"]
        })
    return result

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--citta", required=True)
    ap.add_argument("--titolo", required=True)
    ap.add_argument("--keywords", help="separate da virgola")
    ap.add_argument("--check", action="store_true", help="solo controllo duplicati, non scrive")
    ap.add_argument("--force", action="store_true", help="crea anche se duplicato")
    args = ap.parse_args()
    kw = [k.strip() for k in args.keywords.split(",")] if args.keywords else []
    if args.check:
        dup, motivo = controllo_duplicato(args.citta, args.titolo, kw)
        if dup:
            print(f"[DUPLICATO] {motivo}")
            raise SystemExit(1)
        print("[ok] nessun duplicato")
        raise SystemExit(0)
    ok, motivo = crea_storia(args.citta, args.titolo, kw, force=args.force)
    if ok:
        print(f"[ok] storia registrata: {args.citta}/{args.titolo}")
    else:
        print(f"[BLOCCATO] duplicato: {motivo}")
        raise SystemExit(1)
