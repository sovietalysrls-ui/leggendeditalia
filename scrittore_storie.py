# -*- coding: utf-8 -*-
"""scrittore_storie.py — Scrive AUTOMATICamente la sceneggiatura completa
(12 tavole + caption) di una storia partendo da una fonte Wikipedia,
usando l'LLM locale (ollama, sola CPU per non contendere la GPU).

Uso:
  python3 scrittore_storie.py --citta bergamo --titolo "Sante Pollastri" [--pid 123456]
  -> stampa lo JSON della sceneggiatura

Da studio:  POST /api/storia_scrivi {slug}
"""
import sistema
import unicodedata
import http.client, json, os, re, socket, sys, threading, time, urllib.request, urllib.parse

OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL = os.environ.get("SCRITTORE_MODEL", "gemma4:26b")
API = "https://it.wikipedia.org/w/api.php"
N_TAVOLE = 12
RUOLI = ["hook", "setup"] + ["sviluppo"] * 8 + ["payoff", "CTA"]

EPOCHE = [
    "ancient period, classical antiquity",
    "late antique / early medieval period",
    "medieval period, middle ages",
    "thirteenth century AD, medieval high middle ages",
    "fourteenth century AD, late medieval period",
    "fifteenth century AD, early renaissance",
    "sixteenth century AD, renaissance period",
    "seventeenth century AD, baroque period",
    "eighteenth century AD, 1700s",
    "nineteenth century AD, 1800s",
    "twentieth century AD, modern era",
]

SYSTEM = (
    "Sei uno sceneggiatore italiano specializzato in reel di Instagram su storie, "
    "racconti e leggende di una citta'. Tono: dark, cinematico, misterioso, ma "
    "sempre vero e basato sui fatti. Rispondi SOLO con JSON valido, senza testo "
    "extra, senza markdown, senza backtick."
)

# Nota: quando la fonte Wikipedia e' presente, il prompt dice esplicitamente
# che la sceneggiatura DEVE essere vincolata ai fatti della fonte (niente
# invenzioni). Quando la fonte e' assente, il prompt deve dire che si sta
# scrivendo dalla conoscenza del modello e che vanno evitati dettagli inventati.
# Questo e' gia' gestito dal codice: see scrivi() in scrittore_storie.py.


PROMPT_TMPL = """Citta': {citta}
Storia: {titolo}
Keywords: {keywords}

{blocco_fonte}

Scrivi la sceneggiatura di un reel di Instagram di {n} tavole su questa storia.

Regole ferree:
1. {{"titolo": "...", "caption": "...", "tavole": [ ... ]}} — SOLO questo JSON.
2. Le tavole sono {n}, in ordine, con i ruoli esatti: """ + ", ".join(RUOLI) + """.
3. "overlay": testo su schermo in italiano, breve e d'impatto, max 3 righe corte
   separate da \n. Niente emoji. La prima e' un hook che aggancia.
3bis. VOCE NARRATIVA (fondamentale): racconta come un narratore che espone
   FATTI, non come un poeta. Ogni tavola deve contenere ALMENO UN fatto
   concreto e NUOVO preso dalla fonte (nome, data, luogo, cifra, azione); le
   tavole non devono ripetersi. VIETATE le frasi vuote che non comunicano
   nulla: niente "due destini", "il fato chiama", "un patto antico", "la citta'
   sussurra", "il tempo non perdona". L'hook (tavola 1): il fatto piu'
   STRANO e SPECIFICO della storia, mai una tesi astratta. Penultima tavola di
   sviluppo: la svolta o il dettaglio inatteso.
4. NON scrivere il campo "voce": numeri, numeri romani e pronunce li sistema il
   programma. La voce legge il testo visibile cosi' com'e'.
5. "prompt": descrizione della SCENA per un generatore di immagini, in INGLESE,
   max 35 parole. Solo soggetto+ambiente+azione+inquadratura. NON includere
   stili, NON includere secolo/anno (vanno nel campo epoca).
   Il generatore NON capisce le azioni, capisce le COSE VISIBILI: se qualcosa
   crolla scrivi "collapsed ceiling, falling stone blocks, rubble, dust cloud",
   non "the ceiling collapses"; se brucia scrivi "houses on fire, tall flames,
   black smoke". Lo stesso vale per il campo "soggetto".
5bis. "soggetto": la cosa LETTERALE che DEVE comparire nell'immagine, in
   INGLESE, max 20 parole: traduzione letterale di cio' che l'overlay dice.
   Se il testo dice "fioraio", l'immagine DEVE mostrare il fioraio al suo
   banco, non dei fiori vicino a una finestra. La scena deve raffigurare
   letteralmente tutto cio' di cui il testo parla. Le persone si possono
   mostrare: tieni volti e mani a campo medio, mai primissimo piano.
5ter. REGOLA SULLE PERSONE (fondamentale): ogni persona raffigurata va sempre
   identificata per SESSO ed ETA' in modo esplicito ("a man"/"a woman", con
   eta' approssimativa), mai "a person" o "a figure" ambigui. Nei nomi
   italiani maschili ricorre spesso la desinenza -o o nomi brevi storici
   (Sante, Francesco, Gino: UOMINI); "Santa" e i nomi in -a sono in genere
   donne. Se la fonte dice che il protagonista e' un uomo, la parola "man"
   va nel soggetto E nel prompt di ogni tavola che lo mostra. Se hai un
   dubbio su un nome, NON inventare: cerca nel testo della fonte.
6. "epoca": DEVE essere una di queste stringhe esatte (mai mescolarle):
""" + "\n".join("   - " + e for e in EPOCHE) + """
   Scegli quella giusta per ogni tavola: niente luminarie elettriche nel 1400,
   niente smartphone nel 1200. La storia si svolga nel periodo reale.
7. "umore": una parola (mistero, epico, cupo, horror, suspense, caos, rivelazione,
   sospeso, maestoso, finale).
8. "caption": UNA frase sola, senza emoji e senza hashtag, che dica di cosa parla
   la storia (le didascalie vere per Instagram e TikTok si scrivono dopo, a parte).
9. Resta FEDELE alla fonte: se l'articolo dice X, non inventare Y. Se un dettaglio
   non c'e', non citarlo.
10. Niente errori grossolani: l'ERGASTOLO e' l'ergastolo a vita — non scrivere mai
    "X anni di ergastolo". Se la fonte indica gli anni di detenzione, scrivi per
    esempio "ergastolo, liberato dopo X anni di detenzione" oppure
    semplicemente "X anni di detenzione".
11. Coerenza dell'epoca: se la storia si svolge in un solo periodo, la "epoca"
    deve essere la STESSA per tutte le 12 tavole. L'ultima tavola (CTA) non cambia
    mai epoca: se cita una canzone o un ricordo moderno, resta pur sempre nel
    periodo in cui si e' svolta la storia. Mai "medioevo" per fatti del 900.
12. L'ultima tavola chiude la storia e basta. NON scrivere inviti a seguire,
    a mettere like o a commentare: li aggiunge il programma in una schermata a parte.
13. Il canale racconta STORIA, LEGGENDE, MISTERI e CRONACA DEL PASSATO. Mai sport,
    campionati, classifiche, squadre, attualita', politica di oggi, dati su abitanti
    o economia. Se la fonte e' la pagina di un paese o di una citta', racconta un
    fatto storico o una leggenda che la pagina riporta, e ignora tutto il resto.
"""


def a_capo(s):
    """L'editor e il critico ricevono le frasi con ' / ' al posto dell'a capo e
    spesso lo restituiscono tale e quale: qui torna un a capo vero. Senza questo
    la barra finiva scritta sul video ('Anno 1333. / La terra...')."""
    return re.sub(r"[ \t]*\s/\s[ \t]*", "\n", str(s or "")).strip()


def togli_invito_dalla_tavola(d):
    """Dalla v2.8.15 l'invito a seguire ha una schermata sua, in fondo al reel.
    Le versioni 2.8.12-2.8.14 lo aggiungevano in coda all'ultima tavola
    ("Seguimi per la prossima / leggenda di <citta>."): qui si toglie, cosi' non
    si sente due volte. Tocca SOLO quella frase esatta; il resto resta com'e'.
    Ritorna True se ha tolto qualcosa."""
    tav = d.get("tavole") or []
    if not tav:
        return False
    t, tolto = tav[-1], False
    ov = str(t.get("overlay") or "")
    nuovo = re.sub(r"\s*Seguimi per la prossima\s+leggenda di [^\n.]+\.?\s*$", "", ov).strip()
    if nuovo != ov.strip() and nuovo:
        t["overlay"], tolto = nuovo, True
    vo = str(t.get("voce") or "")
    if vo:
        nuova = re.sub(r"\s*Seguimi per la prossima\s+leggenda di [^.]+\.?\s*$", "", vo).strip()
        if nuova != vo.strip():
            t["voce"], tolto = nuova, True
    return tolto


def _get(url, params, timeout=25):
    q = urllib.parse.urlencode(params)
    req = urllib.request.Request(f"{url}?{q}", headers={"User-Agent": "MilanoIG/1.7"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


# pagine che non sono storie: campionati, stagioni sportive, elenchi, elezioni...
NON_STORIA = re.compile(
    r"(\b(19|20)\d\d\s*[-–/]\s*(19|20)?\d\d\b|\bserie [a-d]\b|\bcampionat|\bstagion[ei]\b|\bcoppa\b"
    r"|\bgirone\b|\bclassific|\belezioni\b|\beccellenza\b|\bpromozione\b"
    r"|^(elenco|lista|liste|episodi|discografia|filmografia|statistiche|categoria|portale)\b"
    r"|\b(calcio|football club|associazione sportiva|unione sportiva|società sportiva|pallacanestro|pallavolo)\b)", re.I)


def _norm_titolo(t):
    t = unicodedata.normalize("NFD", re.sub(r"\s*\([^)]*\)", "", str(t)).lower())
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", "".join(c for c in t if not unicodedata.combining(c))).split())


def voce_coerente(overlay, voce):
    """Il campo «voce» serve solo a far PRONUNCIARE meglio il testo su schermo: deve
    dire la stessa frase. Se e' un pezzetto (un nome solo) o parla d'altro, e' un errore
    dello scrittore e la voce leggerebbe la cosa sbagliata."""
    o, v = _norm_titolo(overlay), _norm_titolo(voce)
    if not v:
        return False
    if len(v) < 0.6 * len(o) or len(v) > 2.5 * len(o) + 20:
        return False
    po = {p[:5] for p in o.split() if len(p) >= 4}
    pv = {p[:5] for p in v.split() if len(p) >= 4}
    return not po or len(po & pv) >= 0.4 * len(po)


def pulisci_voci(d, log=lambda m: None):
    """toglie i campi «voce» che non corrispondono al testo su schermo. Ritorna quanti."""
    tolti = 0
    for t in d.get("tavole", []):
        if (t.get("voce") or "").strip() and not voce_coerente(t.get("overlay", ""), t["voce"]):
            log(f"  ✓ tavola {t.get('n')}: tolta una «voce» che non corrispondeva al testo («{t['voce'][:40]}»)")
            t.pop("voce"); tolti += 1
    return tolti


def scegli_pagina(titolo, risultati):
    """Tra i risultati della ricerca Wikipedia sceglie la pagina giusta, o nessuna.
    1) la pagina che si chiama come il titolo; 2) la prima che non sia un campionato,
    una stagione sportiva o un elenco. Meglio nessuna fonte che una fonte sbagliata."""
    buoni = [x for x in risultati if not re.search(r"\(disambigua\w*\)", x["title"], re.I)]
    if not NON_STORIA.search(titolo):
        buoni = [x for x in buoni if not NON_STORIA.search(x["title"])]
    cercato = _norm_titolo(titolo)
    for x in buoni:
        if _norm_titolo(x["title"]) == cercato:
            return x["pageid"], x["title"]
    for x in buoni:
        return x["pageid"], x["title"]
    return None, None


def cerca_pid(titolo):
    """trova il pageid Wikipedia del titolo (o None)."""
    try:
        r = _get(API, {"action": "query", "list": "search", "srsearch": titolo,
                       "srlimit": 10, "format": "json"})
        return scegli_pagina(titolo, r.get("query", {}).get("search", []))
    except Exception:
        pass
    return None, None


def titolo_pagina(pid):
    """il titolo della pagina Wikipedia con quel numero (o '')."""
    try:
        r = _get(API, {"action": "query", "pageids": pid, "format": "json"})
        for p in r.get("query", {}).get("pages", {}).values():
            return p.get("title", "")
    except Exception:
        pass
    return ""


def articolo(pid, maxc=6500):
    """testoplain dell'articolo (tutto, non solo introduzione)."""
    try:
        r = _get(API, {"action": "query", "prop": "extracts", "explaintext": 1,
                       "exsectionformat": "plain", "pageids": pid, "format": "json"})
        pages = r.get("query", {}).get("pages", {})
        for p in pages.values():
            txt = p.get("extract", "")
            txt = re.sub(r"\n\{\{[^}]*\}\}\n", "\n", txt)  # toglie note/template
            txt = re.sub(r"\n{3,}", "\n\n", txt).strip()
            return txt[:maxc]
    except Exception:
        pass
    return ""


class Interrotto(BaseException):
    """L'utente ha premuto «Interrompi». E' una BaseException apposta: cosi' i
    vari `except Exception` sparsi (che ritentano o proseguono) non la fermano."""


STOP = threading.Event()      # acceso da ferma(): chi lavora controlla e si ferma
_conn_attiva = [None]         # collegamento a Ollama in corso, per poterlo chiudere da fuori


def ferma():
    """Ferma la scrittura in corso: chiude il collegamento con Ollama (che cosi'
    smette di generare) e segnala a tutti i passaggi di non proseguire."""
    STOP.set()
    c = _conn_attiva[0]
    try:
        if c is not None and c.sock is not None:
            c.sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def libera_gpu():
    """Dice a Ollama di togliere il modello dei testi dalla memoria della scheda video.
    Serve prima di disegnare: la memoria video e' una sola. Non fa mai fallire chi la chiama."""
    if not sistema.testi_su_gpu():
        return False
    try:
        req = urllib.request.Request(OLLAMA.rstrip("/") + "/api/generate",
                                     data=json.dumps({"model": MODEL, "keep_alive": 0}).encode(),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=30).read()
        time.sleep(1.5)            # il tempo di restituire la memoria
        return True
    except Exception:
        return False


def _ollama(prompt, maxtok=3200, ctx=14336, temp=0.7):
    """Chiede il testo all'AI locale. Dove lavora (scheda video o processore, e con quanti
    core) lo decide il controllo del sistema. Se sulla scheda video da' errore, riprova
    subito sul processore e se lo ricorda: il lavoro non si ferma."""
    opz = sistema.opzioni_ollama()
    try:
        return _ollama_una(prompt, maxtok, ctx, temp, opz)
    except Interrotto:
        raise
    except Exception as e:
        if "num_gpu" in opz or STOP.is_set():
            raise                                  # era gia' sul processore: l'errore e' un altro
        try:
            sistema.imposta("testi_cpu_forzato", str(e)[:120], MODEL)
        except Exception:
            pass
        return _ollama_una(prompt, maxtok, ctx, temp, sistema.opzioni_ollama() or {"num_gpu": 0})


def _ollama_una(prompt, maxtok, ctx, temp, opz):
    """una sola richiesta. La risposta arriva a pezzi ("stream"): cosi' si
    puo' interrompere a meta' invece di aspettare anche mezz'ora la fine."""
    if STOP.is_set():
        raise Interrotto()
    body = {
        "model": MODEL,
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": prompt}],
        "stream": True, "think": False,
        "options": dict({"num_ctx": ctx, "num_predict": maxtok,
                         "temperature": temp, "repeat_penalty": 1.1}, **opz),
    }
    u = urllib.parse.urlparse(OLLAMA)
    Conn = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
    conn = Conn(u.hostname, u.port or (443 if u.scheme == "https" else 80), timeout=1800)
    _conn_attiva[0] = conn
    try:
        conn.request("POST", (u.path.rstrip("/") or "") + "/api/chat", body=json.dumps(body).encode(),
                     headers={"Content-Type": "application/json"})
        r = conn.getresponse()
        if r.status != 200:
            raise RuntimeError(f"Ollama ha risposto {r.status}: {r.read()[:300].decode('utf-8', 'replace')}")
        parti, finita = [], False
        for riga in r:
            if STOP.is_set():
                raise Interrotto()
            riga = riga.strip()
            if not riga:
                continue
            j = json.loads(riga)
            if j.get("error"):
                raise RuntimeError(f"Ollama: {j['error']}")
            parti.append((j.get("message") or {}).get("content") or "")
            if j.get("done"):
                finita = True
                break
        if STOP.is_set():          # collegamento chiuso da noi a meta' risposta
            raise Interrotto()
        if not finita:
            raise RuntimeError("Ollama ha chiuso il collegamento a metà risposta")
        return "".join(parti)
    except Interrotto:
        raise
    except Exception:
        if STOP.is_set():          # il collegamento e' caduto perche' l'abbiamo chiuso noi
            raise Interrotto()
        raise
    finally:
        _conn_attiva[0] = None
        try:
            conn.close()
        except Exception:
            pass


def _estrai_json(testo):
    """il modello a volte incolla prosa attorno: prendi il primo blocco {...} bilanciato."""
    s = testo.find("{")
    if s < 0:
        raise ValueError("nessun JSON nella risposta")
    depth, in_str, esc = 0, False, False
    for i in range(s, len(testo)):
        ch = testo[i]
        if in_str:
            if esc: esc = False
            elif ch == "\\": esc = True
            elif ch == '"': in_str = False
            continue
        if ch == '"': in_str = True
        elif ch == "{": depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(testo[s:i + 1])
    raise ValueError("JSON troncato")


def valida(d, citta, titolo):
    """completa/corregge la sceneggiatura; solleva ValueError se irrecuperabile."""
    tav = d.get("tavole")
    if not isinstance(tav, list) or len(tav) < 8:
        raise ValueError(f"tavole insufficienti: {len(tav) if isinstance(tav, list) else 0}")
    out = []
    for i, t in enumerate(tav[:N_TAVOLE]):
        ov = a_capo(t.get("overlay"))
        pr = (t.get("prompt") or "").strip()
        if not ov:
            ov = f"{titolo} — tavola {i + 1}"
        if not pr:
            pr = "dark street scene, silhouette figure from behind, " + citta
        ep = (t.get("epoca") or "").strip()
        if ep not in EPOCHE:
            # prova a matching parziale; se non c'e' sara' risolta dopo col fallback
            ep = next((e for e in EPOCHE if e.lower() == ep.lower()), None) or ""
        out.append({
            "n": i + 1,
            "ruolo": t.get("ruolo") or RUOLI[i],
            "overlay": ov,
            # il campo «voce» scritto dall'AI non si tiene: sbagliava («I tetti» -> «Primo tetti»,
            # un nome al posto della frase). Numeri e pronunce li fa il programma, a regola fissa.
            # Resta un campo solo tuo, da scrivere a mano nella pagina.
            "prompt": pr,
            **({"soggetto": t["soggetto"].strip()} if (t.get("soggetto") or "").strip() else {}),
            "umore": (t.get("umore") or "mistero").strip().lower(),
            "epoca": ep,
        })
    # epoca mancante/non valida: usa la piu' frequente tra le tavole valide,
    # altrimenti la moderna (mai "medioevo" di default per una storia qualunque)
    valide = [t["epoca"] for t in out if t["epoca"]]
    fallback = None
    if valide:
        fallback = max(set(valide), key=valide.count)
    else:
        fallback = EPOCHE[-1]
    for t in out:
        if not t["epoca"]:
            t["epoca"] = fallback
        # autocorrezione: "32 anni di ergastolo" e' un ossimoro (ergastolo = a vita)
        for campo in ("overlay", "voce"):
            if campo in t:
                t[campo] = re.sub(r"(\d+)\s*anni di\s+ergastolo", r"\1 anni di detenzione",
                                  t[campo], flags=re.I)
    d["tavole"] = out
    d.setdefault("titolo", titolo)
    if not (d.get("caption") or "").strip():
        d["caption"] = f"{titolo}."
    return d


EDITOR_SYSTEM = (
    "Sei un editor italiano che riscrive testi per reel di Instagram: frasi "
    "COMPLETE, concrete, facili da leggere, mai indovinelli. Rispondi SOLO con "
    "JSON valido, senza testo extra, senza markdown."
)

EDITOR_TMPL = """Queste sono le {n} frasi in sequenza di un reel su "{titolo}" ({citta}):

{frasi}

Riscrivile come UN Racconto unico e filato: ogni frase deve essere autonoma e
concrete (sostantivi concreti, niente enigme), la sequenza deve avere senso
leggendola di fila, tono dark ma chiaro. Mantieni I FATTI, cambia solo le
parole. Max 3 righe corte per frase (separate da \n). Niente emoji.

Rispondi SOLO con: {{"overlay": ["frase1", "frase2", ... {n} frasi in ordine]}}"""


def editor_overlay(d, citta, titolo, log=print):
    """Passaggio C: riscrive tutte le overlay insieme perche' il racconto fileti
    (prima venivano scritte una per una: ogni tavola 'nuotava')."""
    tav = d["tavole"]
    frasi = "\n".join(f"{i + 1}. " + t["overlay"].replace("\n", " / ")
                      for i, t in enumerate(tav))
    log("  editor: riscrivo le frasi come racconto unico…")
    raw = _ollama(EDITOR_TMPL.format(n=len(tav), titolo=titolo,
                                     citta=citta.capitalize(), frasi=frasi),
                  maxtok=2200, ctx=8192, temp=0.45)
    out = _estrai_json(raw).get("overlay")
    if not isinstance(out, list) or len(out) != len(tav):
        raise ValueError(f"editor: attese {len(tav)} frasi, ricevute "
                         f"{len(out) if isinstance(out, list) else '?' }")
    n_mod = 0
    for t, nuova in zip(tav, out):
        nuova = a_capo(nuova)
        if nuova and nuova.replace("\n", " / ") != t["overlay"].replace("\n", " / "):
            t["overlay"] = nuova
            n_mod += 1
    log(f"  editor: ✓ {n_mod}/{len(tav)} frasi riscritte")
    return d


CHECK_SYSTEM = (
    "Sei un controllore di coerenza testo-immagine. Rispondi SOLO con JSON "
    "valido, senza testo extra, senza markdown."
)

CHECK_TMPL = """Per ogni tavola di un reel hai il TESTO (quello che si legge) e
il PROMPT/SOGGETTO (quello che deve comparire nell'immagine).

{liste}

Verifica che il soggetto/prompt mostri LETTERALMENTE cio' di cui il testo parla:
se il testo dice 'fioraio', il soggetto DEVE essere un fioraio al banco, non
fiori generici. Se va bene, non toccarla. Se e' vaga o fuori tema, RISCRIVI
soggetto (max 20 parole, inglese) e/o prompt (max 35 parole, inglese) per
mostrare letteralmente il testo. Mantieni il periodo storico coerente: niente
oggetti modernissimi se il testo e' medievale.
Verifica ANCHE il SESSO delle persone: se il testo parla di un uomo (es.
"Sante Pollastri" e' un UOMO) il soggetto/prompt deve dire "man"/"a man";
mai "woman" per un uomo. Stessa cosa per l'eta'.

Rispondi SOLO con: {{"correzioni": [{{"n": N, "soggetto": "...", "prompt": "..."}}]}}
con SOLO le tavole che vanno corrette (lista vuota se tutto va bene)."""


CRITICA_TMPL = """Sei un critico cinematografico italiano. Hai la sceneggiatura
({n} frasi) di un reel su "{titolo}" ({citta}) e la FONTE enciclopedica
associata (articolo di riferimento).

FRASI ATTUALI:
{frasi}

FONTE:
{articolo}

Controlla ogni frase e correggi:
1. FATTI: ogni affermazione fattuale deve essere SOSTENUTA dalla fonte. Se la
   fonte smentisce o non contiene cio' che la frase dice, correggi usando la
   fonte.
2. FRASI VUOTE: elimina le frasi che non comunicano NESSUN fatto concreto
   (nomi, date, luoghi, cifre, azioni): sostituiscile con fatti della fonte.
3. RIPETIZIONI: se due tavole dicono la stessa cosa, rendile diverse.
Non embellire: cambia solo contenuti errati, vuoti o ripetuti.
Rispondi SOLO con JSON: {{"overlay": ["frase 1", ... esattamente {n} frasi...]}}"""


def critica_fatti(d, citta, titolo, art, log=print):
    """Passo D: rilegge le 12 frasi CONTROLLO ALLA FONTE: corregge affermazioni
    non supportate, frasi che non comunicano nessun fatto, ripetizioni."""
    if len(art or "") < 300:
        log("  critica fatti saltata: nessuna fonte disponibile")
        return d
    tav = d["tavole"]
    frasi = "\n".join(f"{i + 1}. " + t["overlay"].replace("\n", " / ")
                      for i, t in enumerate(tav))
    log("  critica fatti: confronto con la fonte…")
    raw = _ollama(CRITICA_TMPL.format(n=len(tav), titolo=titolo,
                                     citta=citta.capitalize(), frasi=frasi,
                                     articolo=art[:7000]),
                  maxtok=2400, ctx=12288, temp=0.3)
    out = _estrai_json(raw).get("overlay")
    if not isinstance(out, list) or len(out) != len(tav):
        raise ValueError(f"critica: attese {len(tav)} frasi, ricevute "
                         f"{len(out) if isinstance(out, list) else '?'}")
    n_mod = 0
    for t, nuova in zip(tav, out):
        nuova = a_capo(nuova)
        if nuova and nuova.replace("\n", " / ") != t["overlay"].replace("\n", " / "):
            t["overlay"] = nuova
            n_mod += 1
    log(f"  critica: {n_mod}/{len(tav)} frasi corrette")
    return d


def verifica_incrociata(d, citta, titolo, log=print):
    """Passaggio B: QA automatico testo->immagine prima di bruciare la GPU."""
    tav = d["tavole"]
    liste = "\n".join(
        f"{t['n']}. TESTO: {t['overlay'].replace(chr(10), ' / ')}\n"
        f"   SOGGETTO: {t.get('soggetto') or '(manca)'}\n"
        f"   PROMPT: {t['prompt']}\n   EPOCA: {t.get('epoca') or '?'}"
        for t in tav)
    log("  verifica incrociata: testo vs immagini…")
    raw = _ollama(CHECK_TMPL.format(liste=liste), maxtok=2400, ctx=12288, temp=0.2)
    corr = _estrai_json(raw).get("correzioni") or []
    if not isinstance(corr, list) or not corr:
        log("  verifica: ✓ nessuna correzione necessaria")
        return d
    by_n = {t["n"]: t for t in tav}
    n_app = 0
    for c in corr:
        t = by_n.get(int(c.get("n", 0)))
        if not t:
            continue
        if (c.get("soggetto") or "").strip():
            t["soggetto"] = c["soggetto"].strip()
            n_app += 1
        if (c.get("prompt") or "").strip():
            t["prompt"] = c["prompt"].strip()
            n_app += 1
    log(f"  verifica: ✓ {len(corr)} tavole corrette")
    return d


def scrivi(citta, titolo, keywords="", pid=None, log=print):
    """scrittura completa: fonte web + LLM locale. Restituisce il dict sceneggiatura."""
    trovato = ""
    if not pid:
        pid, trovato = cerca_pid(titolo)
    art = ""
    if pid:
        trovato = trovato or titolo_pagina(pid)
        log(f"  📚 fonte Wikipedia: «{trovato or '?'}» — https://it.wikipedia.org/?curid={pid}")
        if trovato and NON_STORIA.search(trovato) and not NON_STORIA.search(titolo):
            log(f"  ⚠ ATTENZIONE: la fonte «{trovato}» sembra una pagina di sport o un elenco, non una storia. "
                f"Se non è quella che volevi: Interrompi, elimina la storia e ricreala.")
        art = articolo(pid)
    if len(art) < 300:
        log("  [warn] fonte Wikipedia troppo corta o assente: scrivo dalla conoscenza del modello")
    if len(art) >= 300:
        blocco = ("Estratto da Wikipedia (fonte vera della storia):\n---\n" + art +
                  "\n---\n\nREGOLA FERREA SULLA FONTE: la sceneggiatura DEVE limitarsi\n"
                  "ESCLUSIVAMENTE ai fatti presenti nell'articolo. NON aggiungere\n"
                  "dettagli, date, nomi o eventi che non ci sono. Se un fatto non e'\n"
                  "nell'articolo, NON inventarlo. Se la fonte non basta per tutte le\n"
                  "tavole, usa solo cio' che c'e': scrivi di meno, mai di piu'.")
        fonte = "wikipedia"
    else:
        blocco = ("NESSUNA FONTE TROVATA: non c'e' un articolo di riferimento.\n"
                  "Puoi scrivere dalla conoscenza del modello, ma con onesta': non\n"
                  "presentare dettagli incerti (date, nomi, cifre) come certezze;\n"
                  "meglio dire 'secondo la tradizione' o 'si racconta che'.")
        fonte = "conoscenza"
    prompt = PROMPT_TMPL.format(citta=citta.capitalize(), titolo=titolo,
                                keywords=keywords or "—",
                                blocco_fonte=blocco,
                                n=N_TAVOLE)
    log(f"  LLM locale ({MODEL}, CPU) sta scrivendo {N_TAVOLE} tavole… (5-15 minuti)")
    t0 = time.time()
    raw = _ollama(prompt)
    log(f"  risposta ricevuta in {int(time.time() - t0)}s")
    d = _estrai_json(raw)
    d["fonte"] = fonte
    log(f"  fonte sceneggiatura: {'Wikipedia (vincolata)' if fonte == 'wikipedia' else 'conoscenza del modello (senza fonte)'}")
    d = valida(d, citta, titolo)
    # passo C: frasi più leggibili (racconto unico) — poi passo B: le immagini
    # devono corrispondere letteralmente al testo. Entrambi sono opzionali:
    # se falliscono, la sceneggiatura resta valida com'e'.
    try:
        d = editor_overlay(d, citta, titolo, log)
    except Exception as e:
        log(f"  [warn] editor overlay saltato: {e}")
    try:
        d = critica_fatti(d, citta, titolo, art, log)
    except Exception as e:
        log(f"  [warn] critica fatti saltata: {e}")
    try:
        d = verifica_incrociata(d, citta, titolo, log)
    except Exception as e:
        log(f"  [warn] verifica incrociata saltata: {e}")
    # l'invito a seguire non sta piu' nell'ultima tavola: ha una schermata sua
    togli_invito_dalla_tavola(d)
    pulisci_voci(d, log)          # dopo l'editor: una «voce» rimasta indietro leggerebbe la frase vecchia
    d["fonte"] = fonte
    if fonte == "wikipedia":
        d["fonte_titolo"] = trovato or ""
        d["fonte_url"] = f"https://it.wikipedia.org/?curid={pid}"
    return d


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--citta", required=True)
    ap.add_argument("--titolo", required=True)
    ap.add_argument("--keywords", default="")
    ap.add_argument("--pid", type=int, default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    d = scrivi(a.citta, a.titolo, a.keywords, a.pid)
    out = a.out or f"/tmp/sceneggiatura_{a.titolo[:20].replace(' ', '_')}.json"
    json.dump(d, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"[ok] {len(d['tavole'])} tavole -> {out}")
