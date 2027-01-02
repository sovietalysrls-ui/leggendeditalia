# -*- coding: utf-8 -*-
"""sistema.py - il controllo del computer.

Al primo avvio su un PC, e ogni volta che il PC cambia (altra scheda video, piu'
memoria, altro processore), il programma guarda cosa ha a disposizione e decide
COME fare ogni lavoro: testi, immagini, voce, montaggio.

Regole, tutte a codice (niente AI):
  - c'e' una scheda video adatta  -> la si usa;
  - si lavora col processore      -> si usano TUTTI i core veri, non uno;
  - la memoria video e' una sola  -> prima di disegnare si libera quella usata dai testi.

Il risultato sta in sistema.json (solo su questo PC, non va su GitHub).
Solo libreria standard.
"""
import json, os, platform, shutil, subprocess, time, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(BASE, "sistema.json")
OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434")

VRAM_IMMAGINI = 7000      # MiB liberi per il modello di immagini buono (Juggernaut XL)
VRAM_IMMAGINI_MIN = 4500  # MiB per il modello veloce (SDXL-Turbo)
VRAM_TESTI_MIN = 6000     # sotto, i testi sulla scheda video non convengono


# ------------------------------------------------------------------ cosa c'e' nel computer

def _cpu():
    nome, fisici = "", set()
    try:
        fis = core = None
        for riga in open("/proc/cpuinfo", encoding="utf-8", errors="ignore"):
            if ":" not in riga:
                if fis is not None and core is not None:
                    fisici.add((fis, core))
                fis = core = None
                continue
            k, v = (x.strip() for x in riga.split(":", 1))
            if k == "model name" and not nome:
                nome = v
            elif k == "physical id":
                fis = v
            elif k == "core id":
                core = v
        if fis is not None and core is not None:
            fisici.add((fis, core))
    except OSError:
        pass
    logici = os.cpu_count() or 1
    core = len(fisici) or max(1, logici // 2 if logici >= 4 else logici)
    return {"nome": nome or platform.processor() or "processore", "core": core, "thread": logici}


def _ram_gb():
    try:
        for riga in open("/proc/meminfo"):
            if riga.startswith("MemTotal"):
                return round(int(riga.split()[1]) / 1048576, 1)
    except OSError:
        pass
    try:
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30, 1)
    except (ValueError, OSError, AttributeError):
        return 0.0


def _gpu():
    """le schede video NVIDIA viste dal sistema: [{nome, vram, libera}] in MiB."""
    try:
        o = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,memory.free",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10)
        if o.returncode != 0:
            return []
        out = []
        for riga in o.stdout.strip().splitlines():
            nome, tot, lib = (x.strip() for x in riga.split(","))
            out.append({"nome": nome, "vram": int(tot), "libera": int(lib)})
        return out
    except Exception:
        return []


def _ollama(modello):
    """Ollama risponde? Quale dimensione ha il modello dei testi? (MiB, 0 se non si sa)"""
    try:
        d = json.load(urllib.request.urlopen(OLLAMA.rstrip("/") + "/api/tags", timeout=4))
        modelli = {m.get("name", ""): int(m.get("size", 0) / 1048576) for m in d.get("models", [])}
        return {"acceso": True, "modello_presente": modello in modelli, "modello_mib": modelli.get(modello, 0),
                "modelli": sorted(modelli)}
    except Exception:
        return {"acceso": False, "modello_presente": False, "modello_mib": 0, "modelli": []}


def rileva(modello=""):
    c = _cpu()
    try:
        disco = round(shutil.disk_usage(BASE).free / 2 ** 30, 1)
    except OSError:
        disco = 0.0
    return {"cpu": c, "ram_gb": _ram_gb(), "gpu": _gpu(), "disco_libero_gb": disco,
            "ffmpeg": bool(shutil.which("ffmpeg")), "ollama": _ollama(modello), "modello_testi": modello,
            "sistema": platform.system(),
            "venv": os.path.exists(os.path.join(BASE, "venv", "bin", "python")),
            "venv_voce": os.path.exists(os.path.join(BASE, "venv-kokoro", "bin", "python"))}


def impronta(r):
    """la «carta d'identita'» del computer: se cambia, il controllo si rifa'."""
    g = "+".join(f"{x['nome']}/{x['vram']}" for x in r["gpu"]) or "nessuna"
    return f"{r['cpu']['nome']}|{r['cpu']['core']}|{r['cpu']['thread']}|{round(r['ram_gb'])}|{g}"


# ------------------------------------------------------------------ come conviene lavorare

def decidi(r, scelte=None):
    scelte = scelte or {}
    core, thread = r["cpu"]["core"], r["cpu"]["thread"]
    gpu = max(r["gpu"], key=lambda g: g["vram"]) if r["gpu"] else None
    vram = gpu["vram"] if gpu else 0
    nome_gpu = gpu["nome"] if gpu else ""
    p = {}

    # --- immagini
    if vram >= VRAM_IMMAGINI + 500:
        p["immagini"] = {"dove": "gpu", "come": f"scheda video {nome_gpu}, modello buono (Juggernaut XL)",
                         "perche": f"ha {vram} MiB di memoria video: ne servono circa {VRAM_IMMAGINI}"}
    elif vram >= VRAM_IMMAGINI_MIN + 300:
        p["immagini"] = {"dove": "gpu", "come": f"scheda video {nome_gpu}, modello veloce (SDXL-Turbo)",
                         "perche": f"ha {vram} MiB di memoria video: per il modello buono ne servono {VRAM_IMMAGINI}"}
    else:
        p["immagini"] = {"dove": "cpu", "come": f"processore, {core} core, modello veloce (SDXL-Turbo)",
                         "perche": ("non c'è una scheda video NVIDIA" if not gpu else
                                    f"la scheda video ha solo {vram} MiB di memoria") + ": sarà lento"}

    # --- testi (AI locale, Ollama)
    peso = r["ollama"]["modello_mib"]
    if scelte.get("testi") == "cpu":
        p["testi"] = {"dove": "cpu", "num_gpu": 0, "come": f"processore, {core} core",
                      "perche": "l'hai scelto tu (Testi: solo processore)"}
    elif scelte.get("testi_cpu_forzato"):
        p["testi"] = {"dove": "cpu", "num_gpu": 0, "come": f"processore, {core} core",
                      "perche": "sulla scheda video ha dato errore: " + str(scelte["testi_cpu_forzato"])[:90]}
    elif vram < VRAM_TESTI_MIN:
        p["testi"] = {"dove": "cpu", "num_gpu": 0, "come": f"processore, {core} core",
                      "perche": "non c'è una scheda video NVIDIA" if not gpu else f"la scheda video ha solo {vram} MiB"}
    elif peso and peso * 1.1 + 1500 <= vram:
        p["testi"] = {"dove": "gpu", "num_gpu": None, "come": f"scheda video {nome_gpu}",
                      "perche": f"il modello dei testi pesa {peso} MiB e sta tutto nei {vram} MiB della scheda"}
    else:
        p["testi"] = {"dove": "gpu+cpu", "num_gpu": None, "come": f"scheda video {nome_gpu} + processore ({core} core)",
                      "perche": (f"il modello dei testi pesa {peso} MiB, la scheda ne ha {vram}: "
                                 "una parte va sulla scheda, il resto sul processore") if peso else
                                "la scheda video c'è: l'AI ci mette sopra quanto ci sta"}
    p["testi"]["num_thread"] = core

    # --- voce e montaggio
    p["voce"] = ({"dove": "gpu", "come": f"scheda video {nome_gpu}", "perche": "la voce è un modello piccolo: ci sta sempre"}
                 if vram >= 3000 else
                 {"dove": "cpu", "come": f"processore, {core} core", "perche": "senza scheda video adatta"})
    lavori = max(1, min(core, 12, int(max(r["ram_gb"], 2) // 1.5)))
    p["montaggio"] = {"dove": "cpu", "in_parallelo": lavori,
                      "come": f"processore: {lavori} pezzi di video alla volta",
                      "perche": f"{core} core veri, {r['ram_gb']} GB di memoria: prima si faceva un pezzo alla volta"}
    p["core"], p["thread"] = core, thread
    return p


def controlli(r):
    """la lista «c'e' tutto?»: [(ok, cosa, consiglio)]"""
    o = r["ollama"]
    return [
        [r["venv"], "Programmi per immagini e montaggio (cartella venv)", "" if r["venv"] else "manca: va rifatta l'installazione"],
        [r["venv_voce"], "Programmi per la voce (cartella venv-kokoro)", "" if r["venv_voce"] else "manca: va rifatta l'installazione"],
        [r["ffmpeg"], "ffmpeg (il programma che monta il video)", "" if r["ffmpeg"] else "manca: sudo apt install ffmpeg"],
        [o["acceso"], "Ollama (l'AI locale che scrive i testi) acceso", "" if o["acceso"] else "non risponde: avvialo, oppure i testi non si possono scrivere"],
        [o["modello_presente"] or not o["acceso"], f"Modello dei testi «{r['modello_testi']}» scaricato",
         "" if (o["modello_presente"] or not o["acceso"]) else f"manca: ollama pull {r['modello_testi']}"],
        [bool(r["gpu"]), "Scheda video NVIDIA", "" if r["gpu"] else "non trovata: funziona lo stesso, ma molto più lento"],
        [r["disco_libero_gb"] >= 10, f"Spazio libero sul disco ({r['disco_libero_gb']} GB)",
         "" if r["disco_libero_gb"] >= 10 else "poco: ogni storia occupa circa 0,2 GB"],
        [r["ram_gb"] >= 12, f"Memoria ({r['ram_gb']} GB)", "" if r["ram_gb"] >= 12 else "poca: chiudi gli altri programmi mentre lavora"],
    ]


# ------------------------------------------------------------------ memoria del controllo

_memo = {"dati": None, "mtime": -1}


def leggi():
    try:
        m = os.stat(FILE).st_mtime_ns
        if _memo["mtime"] != m:
            _memo["dati"], _memo["mtime"] = json.load(open(FILE, encoding="utf-8")), m
        return _memo["dati"]
    except (OSError, ValueError):
        return None


def _scrivi(d):
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, FILE)
    _memo["mtime"] = -1


def _differenze(prima, ora):
    out = []
    if not prima:
        return out
    a, b = prima["rilevato"], ora
    if a["cpu"]["nome"] != b["cpu"]["nome"] or a["cpu"]["core"] != b["cpu"]["core"]:
        out.append(f"processore: da «{a['cpu']['nome']}» ({a['cpu']['core']} core) a «{b['cpu']['nome']}» ({b['cpu']['core']} core)")
    if round(a["ram_gb"]) != round(b["ram_gb"]):
        out.append(f"memoria: da {a['ram_gb']} a {b['ram_gb']} GB")
    ga = ", ".join(f"{g['nome']} {g['vram']} MiB" for g in a["gpu"]) or "nessuna"
    gb = ", ".join(f"{g['nome']} {g['vram']} MiB" for g in b["gpu"]) or "nessuna"
    if ga != gb:
        out.append(f"scheda video: da {ga} a {gb}")
    return out


def controlla(modello="", forza=False):
    """Rifa' il controllo se serve (primo avvio, computer cambiato, richiesta esplicita).
    Ritorna il contenuto di sistema.json aggiornato."""
    prima = leggi()
    r = rileva(modello or (prima or {}).get("rilevato", {}).get("modello_testi", ""))
    imp = impronta(r)
    scelte = dict((prima or {}).get("scelte") or {})
    nuovo_pc = not prima
    cambiato = bool(prima) and prima.get("impronta") != imp
    if cambiato:
        scelte.pop("testi_cpu_forzato", None)      # computer diverso: l'errore di prima non vale piu'
    d = {"impronta": imp, "quando": time.strftime("%d/%m/%Y %H:%M"), "rilevato": r, "scelte": scelte,
         "piano": decidi(r, scelte), "controlli": controlli(r),
         "motivo": ("primo avvio su questo computer" if nuovo_pc else "il computer è cambiato" if cambiato
                    else "controllo chiesto a mano" if forza else "controllo all'avvio"),
         "differenze": _differenze(prima, r) if cambiato else [],
         # la pagina mostra l'avviso finche' non lo chiudi
         "da_mostrare": nuovo_pc or cambiato or (bool((prima or {}).get("da_mostrare")) and not forza)}
    _scrivi(d)
    return d


def piano():
    d = leggi()
    return d["piano"] if d and d.get("piano") else None


def imposta(chiave, valore, modello=""):
    d = leggi() or controlla(modello)
    scelte = dict(d.get("scelte") or {})
    if valore in (None, "", "auto"):
        scelte.pop(chiave, None)
        if chiave == "testi":
            scelte.pop("testi_cpu_forzato", None)
    else:
        scelte[chiave] = valore
    d["scelte"] = scelte
    d["piano"] = decidi(d["rilevato"], scelte)
    _scrivi(d)
    return d


def visto():
    d = leggi()
    if d and d.get("da_mostrare"):
        d["da_mostrare"] = False
        _scrivi(d)


def opzioni_ollama():
    """le opzioni da passare a Ollama secondo il piano. Senza piano: come prima (processore)."""
    p = piano()
    if not p:
        return {"num_gpu": 0}
    t = p["testi"]
    o = {"num_thread": int(t.get("num_thread") or 1)}
    if t["dove"] == "cpu":
        o["num_gpu"] = 0
    return o


def testi_su_gpu():
    p = piano()
    return bool(p) and p["testi"]["dove"] != "cpu"


def ambiente(base=None):
    """le variabili che dicono ai programmi lanciati quanti core usare."""
    env = dict(base if base is not None else os.environ)
    p = piano()
    core = str((p or {}).get("core") or _cpu()["core"])
    for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        env[k] = core
    env["STUDIO_CORE"] = core
    env["STUDIO_PARALLELO"] = str(((p or {}).get("montaggio") or {}).get("in_parallelo") or max(1, int(core) // 2))
    env["STUDIO_VOCE"] = ((p or {}).get("voce") or {}).get("dove", "")
    return env


if __name__ == "__main__":
    d = controlla(os.environ.get("SCRITTORE_MODEL", "gemma4:26b"), forza=True)
    r, p = d["rilevato"], d["piano"]
    print(f"Computer: {r['cpu']['nome']} — {r['cpu']['core']} core veri, {r['cpu']['thread']} thread — {r['ram_gb']} GB di memoria")
    print("Scheda video:", ", ".join(f"{g['nome']} ({g['vram']} MiB)" for g in r["gpu"]) or "nessuna")
    for k in ("testi", "immagini", "voce", "montaggio"):
        print(f"  {k:10} -> {p[k]['come']}   [{p[k]['perche']}]")
    for ok, cosa, consiglio in d["controlli"]:
        print(("  ✅ " if ok else "  ⚠  ") + cosa + (f" — {consiglio}" if consiglio else ""))
