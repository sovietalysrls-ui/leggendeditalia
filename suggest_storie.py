# -*- coding: utf-8 -*-
"""suggest_storie.py — propone storie/leggende per una citta' cercandole
sul web (API Wikipedia in italiano, senza chiavi). Filtra quanto e' gia'
nel DB globale (db_storie.db) cosi' non proporra' mai una storia gia' fatta.

Uso da studio: POST /api/storia_suggerisci {"citta": "bergamo"}
Uso da riga di comando: python3 suggest_storie.py bergamo"""
import json, re, sys, time, urllib.parse, urllib.request
from difflib import SequenceMatcher

import db_storie

UA = {"User-Agent": "MilanoIG-Studio/1.6 (suggerimenti locali; contatto: uso personale)"}
import scrittore_storie
API = "https://it.wikipedia.org/w/api.php"

# query di ricerca, dalla piu'pecifica alla piu'generica
QUERY_TMPL = [
    "leggende e racconti popolari di {c}",
    "leggende {c}",
    "mostri e leggende urbane {c}",
    "fantasmi e spiriti {c} leggenda",
    "folclore e tradizioni {c}",
    "leggende medievali {c}",
]

STOP = set("""il lo la lei lui loro di a da con per in su al dal del della dei degli delle
lo gli una un uno ed e che si non tra anche ma come piu' pero questo questa sono
essere stato era quando dove quale quali sopra sotto dopo prima fra vi ho ha hanno
had aveva avevo were which that this with from about into over under between
through during after before""".split())

MAGIC_WORDS = ("leggend", "stori", "raccont", "mito", "fantasm", "spirit",
               "folclore", "tradizion", "mostro", "strega", "diabol", "spettro",
               "fantasma", "meravigli", "antico", "medioevo")

# gentilizi: nome della citta' -> aggettivo/nome di abitante
GENTILIZI = {"milano": "milanese", "bergamo": "bergamasco", "brescia": "bresciano",
             "roma": "romano", "catania": "catanese", "torino": "torinese",
             "napoli": "napoletano", "venezia": "veneziano", "trento": "trentino",
             "tridente": "tridentino", "bolzano": "bolzanese", "verona": "veronese",
             "padova": "padovano", "genova": "genovese", "firenze": "fiorentino",
             "pisa": "pisano", "siena": "senese", "parma": "parmense",
             "modena": "modenese", "reggio": "reggiano", "como": "comasco",
             "lacomo": "comasco", "cremona": "cremonese", "mantova": "mantovano"}

# titoli palesemente non narrativi (da scartare)
GENERICI = re.compile(r"^(lista di|list of|premio|categoria|portale|calendario|"
                      r"musica|album|discografia|film|calcio|sport|club|evento|"
                      r"festival|storia di|demografia|economia|trasporti|"
                      r"istituzioni|geografia|clima|universita|diocesi)", re.I)
# falsi positivi noti (band,ibridi botanici, omonimie)
EXCLUDI = re.compile(r"(×|Storie Tese|Elio e le|band|gruppo musicale)", re.I)


def _e_introduzione(pid):
    """primo paragrafo della pagina (per verificare che parli davvero della citta')."""
    try:
        r = _get(API, {"action": "query", "prop": "extracts", "exintro": 1,
                       "explaintext": 1, "pageids": pid, "format": "json"})
        pages = r.get("query", {}).get("pages", {})
        for p in pages.values():
            return _strip(p.get("extract", ""))
    except Exception:
        pass
    return ""


def _parla_della_citta(testo, citta):
    t = _normalizza(testo)
    forme = {citta, citta.lower()}
    gen = GENTILIZI.get(citta)
    if gen:
        forme |= {gen, gen + "a", gen + "i", gen + "e"}
    return any(f in t for f in forme)


def _get(url, params):
    q = urllib.parse.urlencode(params)
    req = urllib.request.Request(f"{url}?{q}", headers=UA)
    return json.load(urllib.request.urlopen(req, timeout=20))


def _strip(s):
    return re.sub(r"<[^>]+>", "", s or "").replace("&#039;", "'").replace("&amp;", "&")


def _normalizza(t):
    return re.sub(r"[^a-z0-9 ]", "", (t or "").lower()).strip()


def _keywords_da(testo, citta, nome_citta, maxn=4):
    """estrae parole distintive dal testo (no stop-words, no nome citta')."""
    parole = re.findall(r"[a-zàéìòù]{5,}", _normalizza(testo))
    es_clan = {citta, nome_citta.lower()} | {p for p in parole if p in {citta, nome_citta.lower()}}
    freq = {}
    for p in parole:
        if p in STOP or p in es_clan or len(p) < 5:
            continue
        freq[p] = freq.get(p, 0) + 1
    out = sorted(freq, key=lambda p: -freq[p])
    # preferisci parole con aria 'narrativa'
    out.sort(key=lambda p: (not any(m in p for m in MAGIC_WORDS), -freq[p]))
    return out[:maxn]


def cerca(citta, n=8):
    """restituisce lista di suggerimenti: {titolo, url, estratto, keywords}."""
    nome_citta = citta.capitalize()
    visti = {}
    for tmpl in QUERY_TMPL:
        try:
            r = _get(API, {"action": "query", "list": "search",
                           "srsearch": tmpl.format(c=nome_citta),
                           "srlimit": 10, "format": "json"})
        except Exception:
            time.sleep(1)
            continue
        for x in r.get("query", {}).get("search", []):
            pid = x.get("pageid")
            if not pid or pid in visti:
                continue
            titolo = x["title"]
            if re.search(r"\(disambigua\w*\)", titolo, re.I):
                continue
            if re.match(r"^(Lista di|List of|Premio|Categoria|Portale|Wikipedia)", titolo):
                continue
            if GENERICI.match(titolo) or EXCLUDI.search(titolo):
                continue
            if scrittore_storie.NON_STORIA.search(titolo):
                continue   # campionati, stagioni sportive, elenchi: non sono storie
            estratto = (_strip(x.get("snippet", ""))
                        .replace("&quot;", '"').replace("&amp;", "&").strip())
            blob = (titolo + " " + estratto).lower()
            if not any(m in blob for m in MAGIC_WORDS):
                continue   # pagina non narrativa (geografia, istituzioni…)
            if _normalizza(titolo) in (_normalizza(citta), _normalizza(nome_citta)):
                continue   # la pagina della citta' stessa
            if "d'italia" in titolo.lower() or "italiane" in blob[:40] or "italiano" in blob[:40]:
                continue   # pagine troppo generiche (es. 'Folclore d'Italia')
            visti[pid] = {"titolo": titolo, "pid": pid,
                          "url": f"https://it.wikipedia.org/?curid={pid}",
                          "estratto": estratto[:220],
                          "keywords": _keywords_da(titolo + " " + estratto, citta, nome_citta)}
        time.sleep(0.4)   # cortesia verso l'API

    # punteggio: titolo narrativo + menzione della citta'
    cand = list(visti.values())
    for s in cand:
        t = s["titolo"].lower()
        score = 0
        if t.startswith("leggenda") or t.startswith("leggende"): score += 4
        if citta.lower() in t: score += 3
        if any(m in t for m in MAGIC_WORDS): score += 2
        if any(m in s["estratto"].lower() for m in MAGIC_WORDS): score += 1
        s["_score"] = score
    cand.sort(key=lambda s: -s["_score"])

    # verifica sul campo: la pagina deve davvero parlare della citta'
    verificati = []
    for s in cand[:15]:
        intro = _e_introduzione(s["pid"]) if s.get("pid") else ""
        time.sleep(0.25)
        if intro and not _parla_della_citta(intro, citta):
            continue
        verificati.append(s)
    cand = verificati

    # filtro anti-duplicato contro il DB globale (stessa citta')
    out = []
    for s in cand:
        dup, motivo = db_storie.controllo_duplicato(citta, s["titolo"], s["keywords"])
        if dup:
            continue
        s.pop("pid", None)
        # anche contro le altre proposte (evita ripetizioni nella stessa lista)
        if any(SequenceMatcher(None, _normalizza(s["titolo"]),
                               _normalizza(o["titolo"])).ratio() > 0.6 for o in out):
            continue
        s.pop("_score", None)
        out.append(s)
        if len(out) >= n:
            break
    return out


if __name__ == "__main__":
    c = sys.argv[1] if len(sys.argv) > 1 else "bergamo"
    for s in cerca(c):
        print(f"- {s['titolo']}  [{s['url']}]")
        print(f"    {s['estratto']}")
        print(f"    keywords: {', '.join(s['keywords'])}")
        print()