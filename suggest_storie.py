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
    "fantasmi e spiriti {c} leggenda",
    "castello leggenda provincia di {c}",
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


def _forme_citta(citta, nome_citta):
    """i modi in cui un testo nomina la citta': il nome e l'aggettivo (bresciano/a/i/e)."""
    forme = {_normalizza(nome_citta), _normalizza(citta)}
    gen = GENTILIZI.get(citta)
    if gen:
        if gen.endswith("o"):
            forme |= {gen[:-1] + v for v in "oaie"}
        else:
            forme |= {gen, gen[:-1] + "i"}
    return {f for f in forme if f}


def _parla_della_citta(testo, citta, nome_citta=None):
    t = " " + _normalizza(testo) + " "
    return any(f" {f} " in t for f in _forme_citta(citta, nome_citta or citta))


def _introduzioni(pids):
    """l'inizio di ogni pagina, 20 per volta: {pid: testo}. Serve a controllare che
    la pagina parli davvero della citta' e a mostrare due righe all'utente."""
    out = {}
    pids = list(pids)
    for i in range(0, len(pids), 20):
        _pausa(0.6)
        try:
            r = _get(API, {"action": "query", "prop": "extracts", "exintro": 1, "explaintext": 1,
                           "exlimit": 20, "pageids": "|".join(str(x) for x in pids[i:i + 20]), "format": "json"})
            for pg in r.get("query", {}).get("pages", {}).values():
                out[pg.get("pageid")] = _strip(pg.get("extract", ""))
        except Exception:
            pass
        _pausa(0.4)
    return out


def _dalla_categoria(nome, tipo="page"):
    """le pagine (o le sottocategorie) di una categoria di Wikipedia. Vuoto se non esiste."""
    try:
        r = _get(API, {"action": "query", "list": "categorymembers", "cmtitle": "Categoria:" + nome,
                       "cmtype": tipo, "cmlimit": 200, "format": "json"})
        return r.get("query", {}).get("categorymembers", [])
    except Exception:
        return []


import hashlib, os
ERRORI = []      # cosa e' andato storto nell'ultima ricerca (per dirlo, non per nasconderlo)
PASSO = {"n": 0, "cosa": ""}     # a che punto e' la ricerca in corso (la pagina lo mostra)
AVVISO = [""]    # frase per l'utente sull'ultima ricerca ("" = tutto bene)
TEMPO_MASSIMO = 45          # secondi: oltre, la ricerca si ferma e mostra quello che ha
GIORNI_MEMORIA = 7          # le risposte di Wikipedia si tengono sul disco per questi giorni
CARTELLA_MEMORIA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "memoria_wikipedia")
_stato = {"scadenza": 0.0, "falliti": 0, "ultima": 0.0}


def _pausa(sec):
    """le pause le fa _get, e solo quando chiede davvero a Wikipedia."""


def _get(url, params):
    """Una richiesta a Wikipedia, con tre protezioni:
    - memoria su disco: la stessa domanda, per 7 giorni, non viene rifatta;
    - limite di tempo dell'intera ricerca: oltre, non si chiede piu' niente;
    - se Wikipedia rifiuta 3 volte, si smette di insistere."""
    chiave = hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest()[:20]
    f = os.path.join(CARTELLA_MEMORIA, chiave + ".json")
    try:
        if time.time() - os.path.getmtime(f) < GIORNI_MEMORIA * 86400:
            return json.load(open(f, encoding="utf-8"))
    except (OSError, ValueError):
        pass
    if _stato["falliti"] >= 3:
        raise RuntimeError("Wikipedia sta rifiutando le richieste")
    q = urllib.parse.urlencode(params)
    req = urllib.request.Request(f"{url}?{q}", headers=UA)
    ultimo = None
    for tentativo in (1, 2):
        resta = _stato["scadenza"] - time.time()
        if resta < 2:
            ERRORI.append("tempo scaduto")
            raise TimeoutError("tempo massimo della ricerca superato")
        time.sleep(max(0.0, 0.7 - (time.time() - _stato["ultima"])))     # mai piu' di una richiesta ogni 0,7 s
        _stato["ultima"] = time.time()
        try:
            d = json.load(urllib.request.urlopen(req, timeout=min(12, resta)))
            try:
                os.makedirs(CARTELLA_MEMORIA, exist_ok=True)
                with open(f + ".tmp", "w", encoding="utf-8") as fh:
                    json.dump(d, fh, ensure_ascii=False)
                os.replace(f + ".tmp", f)
            except OSError:
                pass
            return d
        except Exception as e:
            ultimo = e
            if getattr(e, "code", None) not in (429, 503) or tentativo == 2:
                break
            try:
                attesa = min(5, int(e.headers.get("Retry-After", 2)))
            except Exception:
                attesa = 2
            time.sleep(min(attesa, max(0, _stato["scadenza"] - time.time() - 2)))
    _stato["falliti"] += 1
    ERRORI.append(f"{params.get('list') or params.get('prop')}: {str(ultimo)[:80]}")
    raise ultimo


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


# categorie di Wikipedia che, per costruzione, contengono solo pagine di QUELLA citta'
CATEGORIE_TMPL = ["Storia di {c}", "Storia della provincia di {c}", "Cultura a {c}",
                  "Leggende di {c}", "Tradizioni popolari di {c}"]

# parole che fanno di una pagina UNA STORIA da raccontare (un fatto, un mistero, un personaggio)
FATTO = re.compile(
    r"\b(assedi|sacco di|battagli[ae]\b|rivolt|insurrezion|giornate|congiur|strage|eccidi|attentat|delitt|omicid|"
    r"process|rog[oh]|streg|inquisi|eresi|peste|pestilenz|carestia|terremot|alluvion|incendi|disastr|incidente|"
    r"naufragi|crollo|esplosion|miracol|reliqui|apparizion|martiri|sant[oai']|beat[oa]|legend|leggend|fantasm|"
    r"spettr|diavol|demoni|mostr|drag[oh]|tesoro|maledizion|mister|segret|scandal|rapiment|bandit|brigant|"
    r"duell|tradiment|vendett|fuga|prigioni|condann|esecuzion|impiccat|decapit|ribell|tumult|sommoss|"
    r"scomparsa|ritrovament|profezi|prodigi)", re.I)
# pagine vere ma senza una storia dentro: enti, reparti militari, elenchi, temi d'arte o d'economia
NON_RACCONTO = re.compile(
    r"\b(banca|banco|credito|cassa di risparmio|societ[aà]|azienda|brigata|battaglione|reggimento|divisione|"
    r"legione|distretto|monetazion|zecca|provincia di|dipartimento|diocesi|collegio|riunione|rinascimento|"
    r"pittura|scuola|architettura|urbanistica|casa della memoria|museo|archivio|biblioteca|fondazione|"
    r"associazione|istituto|ateneo|universit|garibaldini|sindaci|podest[aà]|vescovi|cronologia|toponomastica|"
    r"stemma|gonfalone|statuti|dialetto|cucina|trasporti|tranvi|ferrovia [a-z]|stazione di)|\dº|\d°", re.I)


def _scartabile(titolo, citta, nome_citta):
    if re.search(r"\(disambigua\w*\)", titolo, re.I) or ":" in titolo.split(" ")[0]:
        return True
    if re.match(r"^(Lista di|List of|Premio|Categoria|Portale|Wikipedia)", titolo):
        return True
    if GENERICI.match(titolo) or EXCLUDI.search(titolo) or scrittore_storie.NON_STORIA.search(titolo):
        return True
    if _normalizza(titolo) in (_normalizza(citta), _normalizza(nome_citta)):
        return True                      # la pagina della citta' stessa
    if NON_RACCONTO.search(titolo) and not FATTO.search(titolo):
        return True                      # ente, reparto, elenco: niente da raccontare
    return False


def cerca(citta, n=8, spiega=None):
    """Idee di storie DI QUELLA CITTA'. Restituisce {titolo, pid, url, estratto, keywords, perche}.
    Una pagina entra solo se e' legata alla citta' in modo verificabile:
      1) sta in una categoria Wikipedia della citta' (es. «Storia di Brescia»), oppure
      2) ha il nome della citta' nel titolo, oppure
      3) la sua introduzione nomina la citta' (o «bresciano/a/i/e»).
    Se il controllo non si puo' fare (rete giu'), la pagina NON entra."""
    spiega = spiega or (lambda m: None)
    try:
        import citta_lib
        nome_citta = citta_lib.REG.get(citta, {}).get("nome") or citta.title()
    except Exception:
        nome_citta = citta.title()
    visti = {}
    del ERRORI[:]
    AVVISO[0] = ""
    _stato.update(scadenza=time.time() + TEMPO_MASSIMO, falliti=0)

    # 1) le categorie della citta'
    for tmpl in CATEGORIE_TMPL:
        cat = tmpl.format(c=nome_citta)
        PASSO.update(n=1, cosa=f"leggo la categoria «{cat}»")
        membri = _dalla_categoria(cat)
        if tmpl in ("Storia di {c}", "Leggende di {c}"):      # un livello di sottocategorie
            for sub in _dalla_categoria(cat, "subcat")[:3]:
                membri += _dalla_categoria(sub["title"].split(":", 1)[1])
                _pausa(0.5)
        spiega(f"categoria «{cat}»: {len(membri)} pagine")
        for x in membri:
            pid, titolo = x.get("pageid"), x.get("title", "")
            if not pid or pid in visti or _scartabile(titolo, citta, nome_citta):
                continue
            visti[pid] = {"titolo": titolo, "pid": pid, "perche": f"categoria «{cat}»",
                          "_cat": 3, "estratto": ""}
        _pausa(0.5)

    # 2) la ricerca libera: entra solo chi supera il controllo sulla citta'
    for tmpl in QUERY_TMPL:
        PASSO.update(n=2, cosa=f"cerco «{tmpl.format(c=nome_citta)}» ({len(visti)} pagine trovate finora)")
        _pausa(0.6)
        try:
            r = _get(API, {"action": "query", "list": "search",
                           "srsearch": tmpl.format(c=nome_citta),
                           "srlimit": 10, "format": "json"})
        except Exception:
            _pausa(1)
            continue
        for x in r.get("query", {}).get("search", []):
            pid, titolo = x.get("pageid"), x.get("title", "")
            if not pid or pid in visti or _scartabile(titolo, citta, nome_citta):
                continue
            estratto = _strip(x.get("snippet", "")).replace("&quot;", '"').strip()
            if not any(m in (titolo + " " + estratto).lower() for m in MAGIC_WORDS):
                continue   # pagina non narrativa (geografia, istituzioni…)
            if "d'italia" in titolo.lower():
                continue   # pagine troppo generiche (es. 'Folclore d'Italia')
            visti[pid] = {"titolo": titolo, "pid": pid, "perche": "", "_cat": 0, "estratto": estratto}
        _pausa(0.4)   # cortesia verso l'API

    # punteggio: legame con la citta' + aria di storia
    cand = list(visti.values())
    for s in cand:
        t = s["titolo"].lower()
        score = s["_cat"]
        if FATTO.search(t): score += 5                      # un fatto, un mistero: e' una storia
        if any(m in t for m in MAGIC_WORDS): score += 1
        s["_score"] = score
    cand.sort(key=lambda s: -s["_score"])
    cand = [s for s in cand if s["_cat"]][:20] + [s for s in cand if not s["_cat"]][:20]   # 2 richieste in tutto

    # il controllo sulla citta', con l'introduzione vera della pagina
    PASSO.update(n=3, cosa=f"controllo che {len(cand)} pagine parlino davvero di {nome_citta}")
    intro = _introduzioni(s["pid"] for s in cand)
    spiega(f"introduzioni lette: {sum(1 for v in intro.values() if v)} su {len(cand)}")
    verificati = []
    for s in cand:
        testo = intro.get(s["pid"], "")
        if s["_cat"]:
            pass
        elif _parla_della_citta(s["titolo"], citta, nome_citta):
            s["perche"] = f"«{nome_citta}» nel titolo"
        elif testo and _parla_della_citta(testo, citta, nome_citta):
            s["perche"] = f"la pagina nomina {nome_citta} nell'introduzione"
        else:
            spiega(f"scartata «{s['titolo']}»: non risulta legata a {nome_citta}")
            continue
        if testo:
            s["estratto"] = testo
        s["estratto"] = " ".join(s["estratto"].split())[:220]
        s["keywords"] = _keywords_da(s["titolo"] + " " + s["estratto"], citta, nome_citta)
        s["url"] = f"https://it.wikipedia.org/?curid={s['pid']}"
        if FATTO.search(s["estratto"]): s["_score"] += 2
        if NON_RACCONTO.search(s["estratto"][:90]) and not FATTO.search(s["titolo"]): s["_score"] -= 3
        verificati.append(s)
    verificati.sort(key=lambda s: -s["_score"])

    # filtro anti-duplicato contro il DB globale (stessa citta')
    out = []
    for s in verificati:
        dup, motivo = db_storie.controllo_duplicato(citta, s["titolo"], s["keywords"])
        if dup:
            continue
        # anche contro le altre proposte (evita ripetizioni nella stessa lista)
        if any(SequenceMatcher(None, _normalizza(s["titolo"]),
                               _normalizza(o["titolo"])).ratio() > 0.6 for o in out):
            continue
        s["punti"] = s.pop("_score", 0); s.pop("_cat", None)
        out.append(s)
        if len(out) >= n:
            break
    for e in ERRORI[:5]:
        spiega(f"⚠ Wikipedia non ha risposto a una richiesta ({e})")
    PASSO.update(n=0, cosa="")
    if ERRORI:
        AVVISO[0] = ("Wikipedia ha risposto solo in parte (limita chi fa troppe richieste). "
                     "Quello che è arrivato è salvato: riprova tra un minuto e la ricerca riparte da lì.")
    return out


if __name__ == "__main__":
    c = sys.argv[1] if len(sys.argv) > 1 else "bergamo"
    trovate = cerca(c, n=40, spiega=lambda m: print("  ·", m))
    print(f"\n{len(trovate)} idee per {c} (le prime 12 sono quelle che vedi nel programma):")
    for s in trovate:
        print(f"- [{s['punti']:>2}] {s['titolo']}   ({s['perche']})")
        if s["estratto"]:
            print(f"        {s['estratto'][:120]}")
