# -*- coding: utf-8 -*-
"""numeri.py - i numeri come vanno DETTI.

Sullo schermo resta «400 cavalieri» e «Federico II». La voce deve sentire
«quattrocento cavalieri» e «Federico secondo»: la voce sintetica, lasciata sola,
legge i numeri in modo imprevedibile.

Tutto a regola fissa, niente AI. Solo libreria standard.

  400, 3000, 3.000        -> quattrocento, tremila
  1512                    -> millecinquecentododici
  3,5                     -> tre virgola cinque
  40%                     -> quaranta per cento
  1°, 2ª                  -> primo, seconda
  Federico II, Luigi XII  -> Federico secondo, Luigi dodicesimo
  Elisabetta II           -> Elisabetta seconda
  XVI secolo, secolo XVI  -> sedicesimo secolo, secolo sedicesimo
"""
import re

_UNITA = ["zero", "uno", "due", "tre", "quattro", "cinque", "sei", "sette", "otto", "nove", "dieci",
          "undici", "dodici", "tredici", "quattordici", "quindici", "sedici", "diciassette",
          "diciotto", "diciannove"]
_DECINE = ["", "", "venti", "trenta", "quaranta", "cinquanta", "sessanta", "settanta", "ottanta", "novanta"]


def _sotto_cento(n):
    if n < 20:
        return _UNITA[n]
    d, u = divmod(n, 10)
    base = _DECINE[d]
    if u == 0:
        return base
    if u in (1, 8):
        base = base[:-1]                 # ventuno, ventotto
    return base + ("tré" if u == 3 else _UNITA[u])


def _sotto_mille(n):
    c, r = divmod(n, 100)
    if c == 0:
        return _sotto_cento(r)
    testa = ("" if c == 1 else _UNITA[c]) + "cento"
    if r == 0:
        return testa
    if 80 <= r < 90:
        testa = testa[:-1]               # centottanta
    return testa + _sotto_cento(r)


def in_lettere(n):
    """numero intero -> parole. 0 .. 999.999.999.999; oltre, cifra per cifra."""
    n = int(n)
    if n < 0:
        return "meno " + in_lettere(-n)
    if n >= 10 ** 12:
        return " ".join(_UNITA[int(c)] for c in str(n))
    if n < 1000:
        return _sotto_mille(n)
    parti = []
    miliardi, n = divmod(n, 10 ** 9)
    milioni, n = divmod(n, 10 ** 6)
    mila, resto = divmod(n, 1000)
    if miliardi:
        parti.append("un miliardo" if miliardi == 1 else _sotto_mille(miliardi) + " miliardi")
    if milioni:
        parti.append("un milione" if milioni == 1 else _sotto_mille(milioni) + " milioni")
    coda = ""
    if mila:
        coda = "mille" if mila == 1 else _sotto_mille(mila) + "mila"
    if resto:
        coda += _sotto_mille(resto)
    if coda:
        parti.append(coda)
    return " ".join(parti)


_ORD = ["", "primo", "secondo", "terzo", "quarto", "quinto", "sesto", "settimo", "ottavo", "nono", "decimo"]


def ordinale(n, femminile=False):
    """1 -> primo/prima, 12 -> dodicesimo, 23 -> ventitreesimo."""
    n = int(n)
    if n <= 0:
        return in_lettere(n)
    if n <= 10:
        o = _ORD[n]
    else:
        c = in_lettere(n).replace(" ", "")
        if c.endswith("tré"):
            c = c[:-1] + "e"             # ventitré -> ventitreesimo
        elif c.endswith("sei"):
            pass                         # ventisei -> ventiseiesimo
        elif c.endswith("mila"):
            c = c[:-1]                   # duemila -> duemillesimo (raro)
            c = c[:-3] + "mill"
        else:
            c = c[:-1]                   # dodici -> dodic-esimo
        o = c + "esimo"
    return o[:-1] + "a" if femminile else o


_VAL = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
_ROMANO = re.compile(r"^M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$")


def da_romano(s):
    """«XVI» -> 16. None se non e' un numero romano scritto bene."""
    if not s or not _ROMANO.match(s):
        return None
    tot = 0
    for i, c in enumerate(s):
        v = _VAL[c]
        tot += -v if i + 1 < len(s) and _VAL[s[i + 1]] > v else v
    return tot or None


# nomi che finiscono in -a ma sono maschili: il loro numero resta «secondo», non «seconda»
_MASCHILI_IN_A = {"andrea", "luca", "nicola", "mattia", "elia", "enea", "barnaba", "giona", "papa", "duca",
                  "patriarca", "monarca", "doge", "zaccaria", "tobia", "isaia", "geremia"}
_SECOLO = r"(secolo|secoli|sec\.)"
# parole con la maiuscola (a inizio frase) che non sono nomi di persona: dopo di loro
# un numero romano non e' «il secondo», e' un'altra cosa
_NON_NOMI = set("""il lo la i gli le un uno una nel nello nella nei negli nelle del dello della dei degli delle
dal dallo dalla dai dagli dalle al allo alla ai agli alle con per tra fra su sul sulla in di da a ma e ed o od poi
quando dove come mentre dopo prima così cosi qui qua anno ecco oggi allora infine intanto anche ora non se che chi
perché perche però pero dunque quindi eppure ancora sempre mai già gia solo tutti tutte tutto molti alcuni
arrivano vennero furono erano sono via piazza corso vicolo largo capitolo parte volume atto scena""".split())


def _femminile(nome):
    n = nome.lower()
    return n.endswith("a") and n not in _MASCHILI_IN_A


def _romani(testo):
    # XVI secolo / secolo XVI
    testo = re.sub(r"\b([IVXLCDM]+)\s+" + _SECOLO, lambda m: (
        f"{ordinale(da_romano(m.group(1)))} {m.group(2)}" if da_romano(m.group(1)) else m.group(0)), testo)
    testo = re.sub(_SECOLO + r"\s+([IVXLCDM]+)\b", lambda m: (
        f"{m.group(1)} {ordinale(da_romano(m.group(2)))}" if da_romano(m.group(2)) else m.group(0)), testo)

    # Federico II, Luigi XII, Pio IX: dopo un Nome con l'iniziale maiuscola, SULLA STESSA RIGA.
    # Da sole, le lettere L C D M non si toccano (sono quasi sempre sigle o iniziali).
    # La «I» da sola e' quasi sempre l'articolo («I Normanni»): diventa «primo» solo se
    # quello che segue non e' un nome al plurale («Federico I Barbarossa», «Carlo I di Spagna»).
    def nome_numero(m):
        nome, rom, dopo = m.group(1), m.group(2), m.group(3) or ""
        v = da_romano(rom)
        if not v or (len(rom) == 1 and rom in "LCDM") or v > 40:
            return m.group(0)
        if nome.lower() in _NON_NOMI:
            return m.group(0)
        if rom == "I":
            parola = re.sub(r"[^a-zà-ÿ]", "", dopo.lower())
            if len(parola) > 3 and parola.endswith("i"):     # Normanni, soldati, Visconti
                return m.group(0)
        return f"{nome} {ordinale(v, _femminile(nome))}"
    testo = re.sub(r"\b([A-ZÀ-Ý][a-zà-ÿ]+)[ \t]+([IVXLCDM]+)\b(?![a-zà-ÿ'’])(?=([ \t]+[A-Za-zÀ-ÿ'’]+)?)", nome_numero, testo)
    # Ogni «I» maiuscola rimasta davanti a una parola e' l'articolo: alla voce arriva minuscola.
    # Cosi' nessun pezzo della voce (che di suo legge i numeri romani) puo' piu' dirla «primo».
    return re.sub(r"(?<![\w'’])I(?=\s+[A-Za-zÀ-ÿ])", "i", testo)


def _arabi(testo):
    # 1°, 2º, 3ª  -> primo, secondo, terza
    testo = re.sub(r"\b(\d{1,3})\s?([°ºª])", lambda m: ordinale(m.group(1), m.group(2) == "ª"), testo)
    # 3.000 / 12.500.000: il punto delle migliaia sparisce
    testo = re.sub(r"\b\d{1,3}(?:\.\d{3})+\b", lambda m: m.group(0).replace(".", ""), testo)
    # percentuali e decimali
    testo = re.sub(r"(\d)\s?%", r"\1 per cento", testo)
    testo = re.sub(r"\b(\d+),(\d+)\b", lambda m: f"{in_lettere(m.group(1))} virgola {in_lettere(m.group(2))}", testo)
    # tutto il resto: interi (anni compresi). Gli orari 15:30 restano come sono.
    def intero(m):
        if len(m.group(0)) > 12:
            return m.group(0)
        return in_lettere(m.group(0))
    return re.sub(r"(?<!\d:)(?<!\d)\b\d+\b(?!:\d)(?!\d)", intero, testo)


def per_la_voce(testo):
    """numeri e numeri romani scritti in lettere, per la voce."""
    return _arabi(_romani(str(testo or "")))
