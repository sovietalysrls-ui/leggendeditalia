# -*- coding: utf-8 -*-
"""caption.py - le didascalie (caption) per Instagram e TikTok.

Due testi diversi per la stessa storia, perche' le due piattaforme mostrano e
leggono la didascalia in modo diverso. Le regole (quanti hashtag, quanti
caratteri si vedono, l'invito finale) NON stanno qui: stanno in
regole_caption.json, cosi' quando una piattaforma le cambia si aggiorna un file.

Chi fa cosa:
  - l'AI locale (Ollama) scrive SOLO le frasi: un gancio e un corpo per piattaforma,
    piu' tre hashtag sull'argomento;
  - tutto il resto e' a regola fissa: niente emoji, hashtag puliti e contati,
    hashtag della citta' e del canale sempre presenti, lunghezze rispettate,
    invito finale preso dalle regole. Se l'AI non c'e' o risponde male, la
    didascalia si costruisce lo stesso dai testi della storia.

Solo libreria standard.
"""
import json, os, re, unicodedata

BASE = os.path.dirname(os.path.abspath(__file__))
FILE_REGOLE = os.path.join(BASE, "regole_caption.json")
PIATTAFORME = ("instagram", "tiktok")
CAMPO = {"instagram": "caption_ig", "tiktok": "caption_tt"}


FILE_LOCALI = os.path.join(BASE, "regole_caption_locali.json")
NUMERI = {"hashtag_massimi": (1, 30), "caratteri_massimi": (100, 10000), "caratteri_visibili": (20, 500)}


def _numeri(r):
    return {p: {k: int(r[p][k]) for k in NUMERI} for p in PIATTAFORME}


def _data(s):
    try:
        g, m, a = (int(x) for x in str(s).split("/"))
        return (a, m, g)
    except Exception:
        return (0, 0, 0)


def regole():
    """Le regole in vigore. Base: regole_caption.json (arriva con gli aggiornamenti).
    Sopra: le correzioni fatte dalla pagina (regole_caption_locali.json, solo su questo PC).
    Le correzioni valgono finche' il file base non cambia i suoi numeri: se un
    aggiornamento porta numeri nuovi, vincono quelli nuovi."""
    r = json.load(open(FILE_REGOLE, encoding="utf-8"))
    r["origine"] = "base"
    try:
        loc = json.load(open(FILE_LOCALI, encoding="utf-8"))
    except Exception:
        return r
    if loc.get("base") != _numeri(r):
        r["origine"] = "base_nuova"          # il controllo mensile ha cambiato i numeri dopo le tue correzioni
        r["locali_del"] = loc.get("verificate_il", "")
        return r
    for p in PIATTAFORME:
        for k in NUMERI:
            r[p][k] = int(loc[p][k])
        if str(loc[p].get("invito") or "").strip():
            r[p]["invito"] = loc[p]["invito"]
    if _data(loc.get("verificate_il")) > _data(r.get("verificate_il")):
        r["verificate_il"] = loc["verificate_il"]
    r["origine"] = "locali"
    return r


def salva_locali(dati, oggi):
    """salva le correzioni fatte dalla pagina. Ritorna (ok, messaggio)."""
    base = json.load(open(FILE_REGOLE, encoding="utf-8"))
    loc = {"verificate_il": oggi, "base": _numeri(base)}
    for p in PIATTAFORME:
        loc[p] = {}
        for k, (minimo, massimo) in NUMERI.items():
            try:
                v = int(str((dati.get(p) or {}).get(k, "")).strip())
            except ValueError:
                return False, f"{base[p]['nome']}: «{k.replace('_', ' ')}» deve essere un numero"
            if not minimo <= v <= massimo:
                return False, f"{base[p]['nome']}: «{k.replace('_', ' ')}» deve stare tra {minimo} e {massimo}"
            loc[p][k] = v
        loc[p]["invito"] = senza_emoji((dati.get(p) or {}).get("invito") or "")[:300]
    tmp = FILE_LOCALI + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(loc, f, ensure_ascii=False, indent=2)
    os.replace(tmp, FILE_LOCALI)
    return True, "regole salvate"


# ------------------------------------------------------------------ pulizia a regola fissa

_AMMESSI = re.compile(r"[^\w\s.,;:!?'’\"«»“”()\-–—…%/@#&+]", re.UNICODE)


def senza_emoji(testo):
    """toglie emoji, simboli e segni decorativi. Lettere, numeri e punteggiatura restano."""
    t = unicodedata.normalize("NFC", str(testo or ""))
    t = _AMMESSI.sub("", t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r" *\n *", "\n", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def pulisci_hashtag(parola):
    """'Città Alta!' -> 'cittaalta'. Minuscolo, senza accenti, solo lettere e numeri."""
    t = unicodedata.normalize("NFD", str(parola or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", t)[:40]


def hashtag_di(testo):
    return re.findall(r"#([\w]+)", str(testo or ""), flags=re.UNICODE)


def _accorcia(testo, massimo):
    """taglia a fine parola, senza lasciare una frase mozza con la virgola."""
    t = " ".join(str(testo or "").split())
    if len(t) <= massimo:
        return t
    t = t[:massimo + 1]
    t = t[:t.rfind(" ")] if " " in t else t[:massimo]
    return t.rstrip(" ,;:-–—") + "…" if len(t) < massimo else t.rstrip(" ,;:-–—")


def _senza_hashtag(testo):
    return re.sub(r"\s*#[\w]+", "", str(testo or ""), flags=re.UNICODE).strip()


def _frase(testo):
    t = " ".join(senza_emoji(_senza_hashtag(testo)).split())
    return t if not t or t[-1] in ".!?…" else t + "."


def _in_frasi(overlay):
    """il testo di una tavola va a capo senza punti: qui diventa frasi normali."""
    righe = [" ".join(r.split()) for r in str(overlay or "").replace(" / ", "\n").split("\n")]
    return " ".join(r if r[-1] in ".!?…:,;" else r + "." for r in righe if r)


def scegli_hashtag(proposti, citta_nome, r, piattaforma):
    """Al massimo (limite - 1) hashtag sull'argomento + quello del canale, sempre ultimo.
    Quello della citta' c'e' sempre ed e' il primo. Niente doppioni, niente generici inutili."""
    canale = pulisci_hashtag(r["hashtag_canale"])
    massimo = int(r[piattaforma]["hashtag_massimi"]) - 1
    inutili = {"fyp", "foryou", "foryoupage", "viral", "virale", "perte", "neiperte", "trend", "trending",
               "reels", "reel", "tiktok", "instagram", "explore", "follow", "like", canale}
    scelti = []
    for h in [citta_nome] + list(proposti or []):
        p = pulisci_hashtag(h)
        if len(p) >= 3 and p not in inutili and p not in scelti:
            scelti.append(p)
    return scelti[:massimo] + [canale]


def componi(piattaforma, gancio, corpo, hashtag_proposti, citta_nome, r=None):
    """mette insieme la didascalia finale rispettando le regole della piattaforma."""
    r = r or regole()
    rp = r[piattaforma]
    gancio = _accorcia(_frase(gancio), int(rp["caratteri_visibili"]))
    corpo = _frase(corpo)
    tag = " ".join("#" + h for h in scegli_hashtag(hashtag_proposti, citta_nome, r, piattaforma))
    invito = _frase(rp.get("invito") or "")
    if piattaforma == "tiktok":
        # TikTok: tutto corto e compatto, il gancio in testa
        parti = [gancio, _accorcia(corpo, 200) if corpo else "", invito, tag]
        testo = "\n".join(p for p in parti[:3] if p) + "\n\n" + tag
    else:
        testo = "\n\n".join(p for p in (gancio, corpo, invito, tag) if p)
    limite = int(rp["caratteri_massimi"])
    if len(testo) > limite:                       # non dovrebbe succedere: taglio il corpo, mai gli hashtag
        eccesso = len(testo) - limite
        corpo = _accorcia(corpo, max(0, len(corpo) - eccesso - 2))
        testo = "\n\n".join(p for p in (gancio, corpo, invito, tag) if p)
    return testo


def controlla(testo, piattaforma, r=None):
    """cosa non va in una didascalia (anche scritta a mano): elenco di frasi. Vuoto = a posto."""
    r = r or regole()
    rp = r[piattaforma]
    testo = str(testo or "")
    guai = []
    if not testo.strip():
        return ["è vuota"]
    tag = hashtag_di(testo)
    if len(tag) > int(rp["hashtag_massimi"]):
        guai.append(f"{len(tag)} hashtag: {rp['nome']} ne accetta al massimo {rp['hashtag_massimi']}")
    if pulisci_hashtag(r["hashtag_canale"]) not in [pulisci_hashtag(t) for t in tag]:
        guai.append(f"manca #{r['hashtag_canale']}")
    if senza_emoji(testo) != unicodedata.normalize("NFC", testo).strip() and _AMMESSI.search(testo):
        guai.append("contiene emoji o simboli")
    if len(testo) > int(rp["caratteri_massimi"]):
        guai.append(f"{len(testo)} caratteri: il massimo è {rp['caratteri_massimi']}")
    prima = testo.strip().split("\n")[0]
    if len(prima) > int(rp["caratteri_visibili"]) + 5:
        guai.append(f"la prima riga è di {len(prima)} caratteri: se ne vedono circa {rp['caratteri_visibili']}")
    return guai


# ------------------------------------------------------------------ la parte scritta dall'AI

def prompt_per_ai(sceneggiatura, citta_nome, r=None):
    r = r or regole()
    tavole = "\n".join(f"- {_in_frasi(t.get('overlay'))}" for t in sceneggiatura.get("tavole") or [])
    ig, tt = r["instagram"], r["tiktok"]
    return f"""Devi scrivere le didascalie di un video che racconta una storia vera o una leggenda di {citta_nome}.
Titolo: {sceneggiatura.get('titolo', '')}
Testo del video, tavola per tavola:
{tavole}

Scrivi DUE didascalie diverse, una per Instagram e una per TikTok. Rispondi SOLO con questo JSON:
{{"instagram": {{"gancio": "...", "corpo": "...", "hashtag": ["...", "...", "..."]}},
 "tiktok": {{"gancio": "...", "corpo": "...", "hashtag": ["...", "...", "..."]}}}}

REGOLE PER TUTTE E DUE:
- Italiano corretto e naturale. NESSUNA emoji, nessun simbolo decorativo.
- Solo fatti che stanno nel testo del video: non inventare nomi, date o luoghi.
- Usa le parole che una persona scriverebbe per cercare questa storia: il nome di {citta_nome},
  il luogo preciso, il personaggio, l'epoca, e parole come "leggenda", "storia vera", "mistero"
  SOLO se sono vere per questa storia. Mettile in frasi normali: niente elenchi di parole chiave.
- NON scrivere hashtag dentro "gancio" e "corpo".
- NON scrivere inviti a seguire, a mettere like o a commentare: li aggiunge il programma.
- "hashtag": 3 parole sull'argomento specifico (un luogo, un personaggio, un tema), senza il simbolo #,
  minuscole, senza spazi. NON mettere {citta_nome} e NON mettere hashtag generici (viral, fyp, perte).

INSTAGRAM:
- "gancio": una frase sola, al massimo {int(ig['caratteri_visibili']) - 5} caratteri. Deve contenere {citta_nome}
  e il soggetto della storia, e far venire voglia di leggere. E' l'unica parte che si vede senza aprire.
- "corpo": {ig['frasi_corpo']}. Racconta di cosa parla la storia e perche' e' curiosa,
  senza svelare il finale.

TIKTOK:
- "gancio": una frase sola, al massimo {int(tt['caratteri_visibili']) - 5} caratteri, diversa da quella di Instagram,
  piu' diretta. Deve contenere {citta_nome}.
- "corpo": {tt['frasi_corpo']}. Diverso da quello di Instagram.
"""


def _primo_json(testo):
    s = testo.find("{")
    if s < 0:
        raise ValueError("nessun JSON nella risposta")
    prof, in_str, esc = 0, False, False
    for i in range(s, len(testo)):
        ch = testo[i]
        if in_str:
            esc = (ch == "\\") and not esc
            if ch == '"' and not esc:
                in_str = False
            if ch != "\\":
                esc = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            prof += 1
        elif ch == "}":
            prof -= 1
            if prof == 0:
                return json.loads(testo[s:i + 1])
    raise ValueError("JSON non chiuso")


def _di_riserva(sceneggiatura, citta_nome):
    """senza AI: gancio e corpo presi dai testi della storia. Meno brillante, ma corretto."""
    tav = [_in_frasi(t.get("overlay")) for t in sceneggiatura.get("tavole") or []]
    tav = [t for t in tav if t and not t.upper().startswith("TODO")]
    titolo = str(sceneggiatura.get("titolo") or "").strip()
    gancio = f"{titolo}: una storia di {citta_nome}" if titolo else f"Una storia di {citta_nome}"
    corpo = " ".join(tav[:3])
    pezzo = {"gancio": gancio, "corpo": corpo, "hashtag": ["storia", "leggende", "italia"]}
    return {"instagram": dict(pezzo), "tiktok": dict(pezzo, corpo=tav[0] if tav else "")}


def scrivi(sceneggiatura, citta_nome, chiedi_ai=None, log=lambda m: None):
    """Ritorna {"caption_ig": ..., "caption_tt": ..., "caption_fonte": ...}.
    chiedi_ai(prompt) -> testo: la funzione che interroga l'AI locale. Se manca o fallisce
    due volte, si usa la versione a regola fissa. Un'interruzione dell'utente passa oltre."""
    r = regole()
    grezzo, fonte = None, "regola fissa (AI non disponibile)"
    if chiedi_ai:
        for tentativo in (1, 2):
            try:
                risposta = _primo_json(chiedi_ai(prompt_per_ai(sceneggiatura, citta_nome, r)))
                for p in PIATTAFORME:
                    if not str((risposta.get(p) or {}).get("gancio") or "").strip():
                        raise ValueError(f"manca il gancio per {p}")
                grezzo, fonte = risposta, "AI locale"
                break
            except Exception as e:
                log(f"  [warn] didascalie, tentativo {tentativo}: {str(e)[:120]}")
    if grezzo is None:
        grezzo = _di_riserva(sceneggiatura, citta_nome)
        log("  didascalie scritte a regola fissa (l'AI non ha risposto in modo utilizzabile)")
    out = {"caption_fonte": fonte}
    for p in PIATTAFORME:
        g = grezzo[p]
        tag = g.get("hashtag") if isinstance(g.get("hashtag"), list) else []
        out[CAMPO[p]] = componi(p, g.get("gancio"), g.get("corpo"), tag, citta_nome, r)
    return out


def mancano(sceneggiatura):
    return not all(str(sceneggiatura.get(CAMPO[p]) or "").strip() for p in PIATTAFORME)
