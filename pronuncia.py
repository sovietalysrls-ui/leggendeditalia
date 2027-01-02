# -*- coding: utf-8 -*-
"""pronuncia.py - come la voce deve leggere le parole.

Collega lo studio delle storie al DIZIONARIO DELLE PRONUNCE che Andrea usa gia'
per gli audiolibri (Audiobook Studio), cosi' una parola verificata la' vale anche
qui e non va verificata due volte.

Tre fonti, dalla piu' forte alla piu' debole:

  1. pronunce_storie.txt   le correzioni fatte in QUESTO programma. Vincono su tutto.
                           Formato:  parola scritta = come deve suonare
  2. pronunce.txt          il dizionario condiviso con gli audiolibri (stesso formato).
  3. accenti.json          il dizionario degli accenti degli audiolibri
                           (parola -> parola con l'accento scritto: dialogo -> diàlogo).

Dove si trovano i due file condivisi:
  - se questo PC e' collegato a Koofr con rclone (collegamento "audiolibri-backup",
    lo stesso degli audiolibri) si scaricano in dizionario_condiviso/ a ogni avvio
    e prima di ogni lettura. SOLO in lettura: da qui non si scrive mai su Koofr e
    non si tocca mai il dizionario degli audiolibri;
  - altrimenti si leggono da ~/audiolibro/ se su questo PC c'e' Audiobook Studio;
  - se non c'e' niente, valgono solo le correzioni di questo programma.

Le correzioni valgono SOLO per l'audio: i testi a schermo restano scritti giusti.
Tutto qui e' a regola fissa (niente AI): stesso testo, stessa lettura.
Solo libreria standard: lo importano sia lo studio sia voice.py (ambiente di Kokoro).
"""
import numeri
import json, os, re, shutil, subprocess, time

BASE = os.path.dirname(os.path.abspath(__file__))
LOCALE = os.path.join(BASE, "pronunce_storie.txt")
COPIE = os.path.join(BASE, "copie_pronunce")
CONDIVISO = os.path.join(BASE, "dizionario_condiviso")
AUDIOLIBRO = os.path.expanduser(os.environ.get("AUDIOLIBRO_CARTELLA", "~/audiolibro"))
REMOTO = "audiolibri-backup"
CARTELLA_REMOTA = "Audiolibri - dati"

MODELLO = """\
# Pronunce corrette in Milano IG Studio. Valgono solo per la VOCE: le scritte restano uguali.
# Una riga per parola:   parola scritta = come deve suonare
#
#   - accento sbagliato: riscrivi la parola con l'accento dove cade   dialogo = diàlogo
#   - parola straniera: scrivila come la diresti in italiano           Club = clab
#   - sigla letta lettera per lettera                                  CPU = ci pi u
#
# Le sigle in MAIUSCOLO valgono solo scritte in maiuscolo (AI non tocca "ai").
# Queste righe vincono sul dizionario condiviso con gli audiolibri.
"""

ACCENTATE = "àèéìòóùíú"
RE_PAROLA = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]+")
_RE_VOLTE = re.compile(r"\s*\(\d+ volte\)\s*$")

# Parole scritte uguali che si leggono con l'accento in due posti secondo il senso:
# un accento fisso sarebbe giusto in una frase e sbagliato in un'altra, quindi il
# dizionario degli accenti non le tocca. (Si correggono a mano nella "voce narrante".)
OMOGRAFI = {
    "ancora", "ancore", "principi", "capitano", "subito", "compito", "compiti", "circuito", "circuiti",
    "ambito", "ambiti", "intimo", "intimi", "intime", "nocciolo", "seguito", "desideri", "auguri", "balia",
    "condomini", "decade", "decadi", "impari", "nettare", "pagano", "rubino", "rubini", "tempera", "viola",
    "viole", "numero", "numeri", "termini", "limiti", "meriti", "liberi", "libera", "tenere", "esiti",
    "indici", "abito", "abiti", "sedano", "arbitri", "pubblico", "pubblica", "fabbrica", "fabbriche",
    "celebri", "regia", "trapano", "dubito", "titoli", "calamita", "altero", "agito", "tendine", "utensili",
}


# ------------------------------------------------------------------ lettura dei file

def leggi_riga(riga):
    """'ROM = rom' -> ('ROM', 'rom'); commenti e righe strane -> None."""
    if "=" not in riga or riga.lstrip().startswith("#"):
        return None
    scritta, detta = (x.strip() for x in riga.split("=", 1))
    detta = _RE_VOLTE.sub("", detta).strip()
    if not scritta or not detta or detta.startswith("?") or set(detta) <= {"="}:
        return None
    if len(scritta) > 40 or ": " in scritta:
        return None
    return scritta, detta


# Parole che non possono avere una correzione di pronuncia: sono dappertutto. Una riga come
# «I = primo» (pensata per «Federico I») cambia anche ogni «I tetti», «I soldati»...
# I numeri romani dopo un nome li sistema gia' numeri.py; qui queste righe vengono IGNORATE.
TROPPO_COMUNI = set("""i il lo la le gli l un uno una e ed o od a ad di da in con su per tra fra che chi non se ma
del dello della dei degli delle al allo alla ai agli alle nel nello nella nei negli nelle dal dallo dalla dai dagli
dalle sul sullo sulla sui sugli sulle è e' ha ho hai si no ne ci vi mi ti lo li più piu come poi qui qua già gia""".split())


def troppo_comune(scritta):
    scritta = str(scritta).strip()
    if len(scritta) == 1:
        return True
    if scritta.isupper():
        return False        # una sigla (AI, DI): vale solo scritta in maiuscolo, non tocca «ai» e «di»
    return scritta.lower() in TROPPO_COMUNI


def righe_ignorate(percorso=None):
    """le righe del file che esistono ma NON vengono applicate, perche' riguardano una parola troppo comune."""
    try:
        righe = open(percorso or LOCALE, encoding="utf-8").read().splitlines()
    except OSError:
        return []
    return [f"{v[0]} = {v[1]}" for v in map(leggi_riga, righe) if v and troppo_comune(v[0])]


def leggi_voci(percorso):
    """coppie (scritta, detta) nell'ordine del file; per i doppioni vale la prima."""
    voci, viste = [], set()
    try:
        righe = open(percorso, encoding="utf-8").read().splitlines()
    except OSError:
        return voci
    for riga in righe:
        v = leggi_riga(riga)
        if v and troppo_comune(v[0]):
            continue
        if v and _chiave(v[0]) not in viste:
            viste.add(_chiave(v[0]))
            voci.append(v)
    return voci


def _e_sigla(scritta):
    lettere = [c for c in scritta if c.isalpha()]
    return len(lettere) >= 1 and all(c.isupper() for c in lettere)


def _chiave(scritta):
    return scritta if _e_sigla(scritta) else scritta.lower()


def file_condivisi():
    """(pronunce.txt, accenti.json, origine) dei file condivisi con gli audiolibri; None dove mancano."""
    for cartella, origine in ((CONDIVISO, "Koofr"), (AUDIOLIBRO, "cartella di Audiobook Studio su questo PC")):
        p, a = os.path.join(cartella, "pronunce.txt"), os.path.join(cartella, "accenti.json")
        if os.path.exists(p) or os.path.exists(a):
            return (p if os.path.exists(p) else None, a if os.path.exists(a) else None, origine)
    return None, None, ""


# ------------------------------------------------------------------ Koofr: solo scaricare, mai scrivere

def koofr_collegato():
    if not shutil.which("rclone"):
        return False
    try:
        r = subprocess.run(["rclone", "listremotes"], capture_output=True, text=True, timeout=15)
        return f"{REMOTO}:" in r.stdout.split()
    except Exception:
        return False


def aggiorna_condiviso(timeout=45):
    """Scarica da Koofr l'ultima versione del dizionario degli audiolibri in dizionario_condiviso/.
    Solo lettura. Se qualcosa va storto resta la copia di prima. Ritorna (riuscito, messaggio)."""
    if not koofr_collegato():
        return False, "Koofr non collegato su questo PC"
    os.makedirs(CONDIVISO, exist_ok=True)
    presi = []
    for nome in ("pronunce.txt", "accenti.json"):
        tmp = os.path.join(CONDIVISO, f".{nome}.arrivo")
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
            r = subprocess.run(["rclone", "copyto", f"{REMOTO}:{CARTELLA_REMOTA}/{nome}", tmp],
                               capture_output=True, text=True, timeout=timeout)
            if r.returncode == 0 and os.path.exists(tmp) and os.path.getsize(tmp) > 0:
                if nome.endswith(".json"):
                    json.load(open(tmp, encoding="utf-8"))      # se e' rovinato tengo quello di prima
                os.replace(tmp, os.path.join(CONDIVISO, nome))
                presi.append(nome)
        except Exception:
            pass
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    if presi:
        return True, "scaricati da Koofr: " + ", ".join(presi)
    return False, "Koofr non ha risposto: uso la copia di prima"


# ------------------------------------------------------------------ regole (parola intera, la piu' lunga vince)

class Regole:
    def __init__(self, voci):
        self.sigle, self.parole = {}, {}
        for scritta, detta in voci:
            if _e_sigla(scritta):
                self.sigle.setdefault(scritta, detta)
            else:
                self.parole.setdefault(scritta.lower(), detta)

        def schema(chiavi, flag):
            if not chiavi:
                return None
            alt = "|".join(re.escape(k) for k in sorted(chiavi, key=len, reverse=True))
            # prima della parola puo' esserci un apostrofo (l'AI, dell'MS-DOS): l'articolo
            # resta, la parola si corregge. Dopo no: "L'" non e' la sigla "L".
            return re.compile(rf"(?<!\w)(?:{alt})(?![\w'’])", flag)
        self.re_sigle = schema(self.sigle, 0)
        self.re_parole = schema(self.parole, re.I)

    def __len__(self):
        return len(self.sigle) + len(self.parole)

    def applica(self, testo):
        trovati = []
        for schema, cerca in ((self.re_sigle, lambda m: self.sigle[m.group(0)]),
                              (self.re_parole, lambda m: self.parole[m.group(0).lower()])):
            if schema:
                for m in schema.finditer(testo):
                    trovati.append((m.start(), m.end(), cerca(m)))
        if not trovati:
            return testo
        trovati.sort(key=lambda x: (x[0], -(x[1] - x[0])))
        uscita, pos = [], 0
        for a, b, detta in trovati:
            if a < pos:
                continue
            uscita.append(testo[pos:a]); uscita.append(detta); pos = b
        uscita.append(testo[pos:])
        return "".join(uscita)


_memo = {"impronta": None, "regole": None, "accenti": None}


def _mt(p):
    """data e misura del file: cambia a ogni salvataggio, anche due nello stesso secondo."""
    try:
        st = os.stat(p) if p else None
        return (st.st_mtime_ns, st.st_size) if st else 0
    except OSError:
        return 0


def _quando(p):
    try:
        return os.path.getmtime(p) if p else 0
    except OSError:
        return 0


def _carica():
    """rilegge i file solo se sono cambiati (li guarda a ogni chiamata: costa niente)."""
    p_cond, a_cond, _ = file_condivisi()
    impronta = (_mt(LOCALE), p_cond, _mt(p_cond), a_cond, _mt(a_cond))
    if impronta != _memo["impronta"]:
        voci = leggi_voci(LOCALE) + (leggi_voci(p_cond) if p_cond else [])     # le locali per prime: vincono
        accenti = {}
        if a_cond:
            try:
                accenti = json.load(open(a_cond, encoding="utf-8"))
                if not isinstance(accenti, dict):
                    accenti = {}
            except Exception:
                accenti = {}
        _memo.update(impronta=impronta, regole=Regole(voci), accenti=accenti)
    return _memo["regole"], _memo["accenti"]


# ------------------------------------------------------------------ dal testo scritto al testo per la voce

_ARTICOLO = re.compile(r"(?i)\b(l|un|dell|all|sull|nell|dall|quell)(['’])ancora\b")
_ANCORA = re.compile(r"(?i)(?<![\w'’])ancora\b")


def _maiuscola_come(originale, giusta):
    return giusta[0].upper() + giusta[1:] if originale[:1].isupper() else giusta


def _omografi(testo):
    """ancora: 'àncora' solo dopo un articolo (l'àncora), altrimenti 'ancòra' (ancora una volta)."""
    testo = _ARTICOLO.sub(lambda m: m.group(1) + m.group(2) + "àncora", testo)
    return _ANCORA.sub(lambda m: _maiuscola_come(m.group(0), "ancòra"), testo)


def _accenti(testo, dati):
    """scrive l'accento sulle parole del dizionario degli accenti (stessa regola degli audiolibri:
    solo dove serve, mai sugli omografi, mai su parole gia' accentate o sulle sigle)."""
    if not dati:
        return testo

    def sost(m):
        w = m.group(0)
        voce = dati.get(w.lower())
        if (not isinstance(voce, dict) or w.lower() in OMOGRAFI or any(c in ACCENTATE for c in w.lower())
                or (w.isupper() and len(w) > 1) or not voce.get("scrivi") or not voce.get("scritta")):
            return w
        if voce.get("fonte") != "a mano" and "gpt-oss" in (voce.get("da") or ""):
            return w                                   # risposte di un servizio rivelatosi poco affidabile
        return _maiuscola_come(w, voce["scritta"])
    return RE_PAROLA.sub(sost, testo)


def per_la_voce(testo):
    """il testo com'e' scritto -> il testo come va detto (pronunce, poi 'ancora', poi accenti)."""
    regole, accenti = _carica()
    t = regole.applica(str(testo or ""))      # prima le tue correzioni: vincono su tutto
    t = numeri.per_la_voce(t)                 # poi i numeri: 400 -> quattrocento, Federico II -> Federico secondo
    return _accenti(_omografi(t), accenti)


def pulisci(testo):
    """rende il testo leggibile dalla voce: via emoji e simboli, punteggiatura semplice.
    Gli accenti scritti restano: sono loro a dire alla voce dove cade l'accento."""
    t = str(testo or "").replace("\n", " ")
    t = re.sub(r"[^\w\s.,;:!?'\u2019-]", " ", t, flags=re.UNICODE)
    return re.sub(r"\s+", " ", t).strip()


def testo_voce(testo):
    """quello che arriva davvero a Kokoro."""
    return pulisci(per_la_voce(testo))


_PAROLA = re.compile(r"[\wÀ-ÿ'’]+", re.UNICODE)


def ripara_voce(overlay, voce):
    """Toglie da un campo «voce» gia' salvato l'errore tipico dello scrittore automatico:
    la «I» articolo del testo su schermo riscritta come «Primo»/«Prima»
    («I tetti crollano» -> «Primo tetti crollano»). Tutto il resto resta com'e'."""
    if not voce or not overlay:
        return voce
    po = _PAROLA.findall(str(overlay))
    pezzi = list(_PAROLA.finditer(str(voce)))
    if len(po) != len(pezzi):
        return voce
    # e' un articolo solo dove la regola dei numeri lo lascia «i» (Ruggero I resta «primo»)
    articolo = [a == "I" and b == "i" for a, b in zip(po, _PAROLA.findall(numeri._romani(str(overlay))))] \
        if len(_PAROLA.findall(numeri._romani(str(overlay)))) == len(po) else [False] * len(po)
    po = ["I" if art else "" for art in articolo]
    out, ultimo = [], 0
    for scritta, m in zip(po, pezzi):
        out.append(voce[ultimo:m.start()])
        detta = m.group(0)
        out.append("i" if scritta == "I" and detta.lower() in ("primo", "prima", "primi") else detta)
        ultimo = m.end()
    return "".join(out) + voce[ultimo:]


def testi_della_storia(sceneggiatura, citta):
    """l'elenco ordinato dei pezzi che la voce legge: copertina, tavole, schermata finale.
    Lo usano voice.py (per leggere) e lo studio (per sapere se la voce e' da rifare)."""
    import citta_lib
    info = citta_lib.REG.get(citta, {})
    pezzi = [{"n": 0, "tipo": "copertina",
              "testo": testo_voce(info.get("apribile", f"Storie, racconti e leggende di {citta}") + ".")}]
    for t in sceneggiatura.get("tavole") or []:
        pezzi.append({"n": t.get("n"), "tipo": "tavola",
                      "testo": testo_voce(ripara_voce(t.get("overlay"), t.get("voce")) or t.get("overlay") or "") or "..."})
    fine = testo_voce(citta_lib.chiusura(citta).get("voce") or "")
    if fine:
        pezzi.append({"n": 99, "tipo": "chiusura", "testo": fine})
    return pezzi


# ------------------------------------------------------------------ le correzioni di questo programma

def leggi_locali():
    try:
        return open(LOCALE, encoding="utf-8").read()
    except OSError:
        return MODELLO


def controlla(testo):
    """righe che non si capiscono: [(numero di riga, riga)]. Vuoto = tutto a posto."""
    strane = []
    for i, riga in enumerate(str(testo).splitlines(), 1):
        if riga.strip() and not riga.lstrip().startswith("#") and leggi_riga(riga) is None:
            strane.append((i, riga.strip()[:60]))
    return strane


def salva_locali(testo):
    """salva le correzioni. Prima fa una copia di quelle vecchie (restano le ultime 20):
    una parola corretta non deve andare persa."""
    testo = str(testo).replace("\r\n", "\n").rstrip("\n") + "\n"
    if os.path.exists(LOCALE):
        os.makedirs(COPIE, exist_ok=True)
        shutil.copy2(LOCALE, os.path.join(COPIE, f"pronunce_storie-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1000000000:09d}.txt"))
        for vecchia in sorted(f for f in os.listdir(COPIE) if f.startswith("pronunce_storie-"))[:-20]:
            os.remove(os.path.join(COPIE, vecchia))
    tmp = LOCALE + ".parziale"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(testo)
    os.replace(tmp, LOCALE)
    _memo["impronta"] = None                 # si rilegge subito
    return len(leggi_voci(LOCALE))


def aggiungi_locale(scritta, detta):
    """aggiunge (o cambia) UNA correzione, lasciando il resto del file com'e'."""
    scritta, detta = str(scritta).strip(), str(detta).strip()
    if leggi_riga(f"{scritta} = {detta}") is None:
        raise ValueError("servono la parola com'è scritta e come deve suonare")
    if troppo_comune(scritta):
        raise ValueError(f"«{scritta}» è una parola troppo comune: la correzione cambierebbe TUTTE le frasi che la contengono. "
                         "Scrivi la coppia intera, per esempio «Federico I = Federico primo».")
    righe = leggi_locali().rstrip("\n").split("\n")
    k, fatto = _chiave(scritta), False
    for i, riga in enumerate(righe):
        v = leggi_riga(riga)
        if v and _chiave(v[0]) == k:
            righe[i], fatto = f"{scritta} = {detta}", True
            break
    if not fatto:
        righe.append(f"{scritta} = {detta}")
    return salva_locali("\n".join(righe))


def stato():
    """riassunto per la pagina: quante voci, da dove arrivano, di quando sono."""
    p, a, origine = file_condivisi()
    _, accenti = _carica()
    quando = max(_quando(p), _quando(a))
    return {
        "locali": len(leggi_voci(LOCALE)),
        "condivise": len(leggi_voci(p)) if p else 0,
        "accenti": sum(1 for v in accenti.values() if isinstance(v, dict) and v.get("scrivi")),
        "origine": origine,
        "quando": time.strftime("%d/%m/%Y %H:%M", time.localtime(quando)) if quando else "",
        "koofr": koofr_collegato(),
        "ignorate": righe_ignorate(),
    }
