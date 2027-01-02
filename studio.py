# -*- coding: utf-8 -*-
"""Studio di revisione: storyboard editabile prima del montaggio.
Avvio: venv/bin/python studio.py  ->  http://localhost:8777"""
import json, os, random, re, shutil, signal, subprocess, sys, threading, time
from flask import Flask, request, jsonify, send_file, abort
import citta_lib
import pronuncia
import sistema
import caption as caption_mod
import db_storie

BASE = os.path.dirname(os.path.abspath(__file__))
OUTROOT = f"{BASE}/output"

# versione unica del progetto: tutti gli script/interfacce la leggono da qui
try:
    _v = open(f"{BASE}/VERSION", encoding="utf-8").read().strip().split("\n")
    VERSION = _v[0]
    BUILD = _v[1] if len(_v) > 1 else "?"
except OSError:
    VERSION, BUILD = "dev", "?"

def slug_citta(slug):
    try:
        return citta_lib.citta_di(slug)
    except KeyError:
        return "milano"

def all_slugs():
    """tutte le storie di tutte le citta', ordine stabile"""
    out = []
    for c in citta_lib.REG:
        out += list(citta_lib.archivio(c).keys())
    return out

SLUGS = all_slugs() or ["biscione"]

def _refresh_slugs():
    SLUGS[:] = all_slugs() or SLUGS
PY = f"{BASE}/venv/bin/python"          # PIL/torch/diffusers: copertina, montaggio, rigenera
PYVOICE = f"{BASE}/venv-kokoro/bin/python"  # kokoro: sintesi vocale
app = Flask(__name__)

@app.after_request
def no_cache(resp):
    # le pagine HTML non vanno in cache: il browser deve sempre prendere
    # la versione nuova (evita che restino pagine vecchie con bottoni morti)
    if resp.mimetype == "text/html":
        resp.headers["Cache-Control"] = "no-store, must-revalidate"
    return resp

def dpath(slug): return citta_lib.outdir(slug_citta(slug), slug)
def status_path(slug): return f"{dpath(slug)}/studio_status.json"

def json_load_rob(p, *fallbacks):
    """legge un JSON; se il file è vuoto/corrotto (scrittura a metà, ecc.)
    prova i fallback, poi alza. Evita 'Expecting value' su file a metà scrittura."""
    for f in (p, *fallbacks):
        try:
            with open(f, encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            continue
    raise ValueError(f"impossibile leggere il JSON: {p}")

def json_dump_atomic(d, p):
    """scrive il JSON su file temporaneo e fa rename atomico:
    i reader non vedono mai un file a metà."""
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
        fh.flush(); os.fsync(fh.fileno())
    os.replace(tmp, p)

_status_lock = threading.Lock()
# ---- INTERROMPI: un solo lavoro alla volta, quindi un solo lavoro da fermare ----
_lavoro = {"slug": "", "proc": None}     # storia in lavorazione e programma esterno in corso

def _controlla_stop():
    if scrittore_storie.STOP.is_set():
        raise scrittore_storie.Interrotto()

def _esegui(cmd, cwd=None):
    """come subprocess.run(capture_output=True, text=True), ma interrompibile:
    il programma parte in un gruppo suo, cosi' «Interrompi» chiude lui e i suoi
    figli (es. ffmpeg lanciato dal montaggio)."""
    _controlla_stop()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            cwd=cwd or BASE, start_new_session=True,
                            env=sistema.ambiente())        # quanti core usare lo dice il controllo del sistema
    _lavoro["proc"] = proc
    try:
        out, err = proc.communicate()
    finally:
        _lavoro["proc"] = None
    _controlla_stop()
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)

def _inizio_lavoro(slug):
    scrittore_storie.STOP.clear()
    _lavoro["slug"] = slug

def _fine_interrotto(slug):
    """chiusura pulita dopo «Interrompi»: stato chiaro, niente file a meta'."""
    try:
        d = dpath(slug)
        for f in os.listdir(d):
            if f.startswith(".inlavorazione_"):
                os.remove(os.path.join(d, f))
    except OSError:
        pass
    _gpu_choice_ev.pop(slug, None)
    _log_line(slug, "interrotto", "⏹ interrotto da te. Quello che era già pronto resta.")
    set_status(slug, state="interrotto", msg="interrotto: quello che era già pronto resta", regen_n=0)

# UN SOLO lavoro pesante alla volta in tutto lo studio: scrittura testi,
# generazione, rigenerazione di una tavola. Prima lo scrittore aveva un
# lucchetto suo e poteva partire insieme a «Fai tutto» sulla stessa storia.
_gen_lock = threading.Lock()

def set_status(slug, **kw):
    p = status_path(slug)
    with _status_lock:
        d = {}
        if os.path.exists(p):
            try: d = json.load(open(p))
            except Exception: pass
        d.update(kw); d["ts"] = time.time()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        json_dump_atomic(d, p)

def _sincronizza_db():
    """dopo un'installazione nuova il DB può non conoscere le storie già
    presenti negli archivi: le registra (forza) cosi' i controlli
    anti-duplicato funzionino anche su machine appena clonate."""
    try:
        for citta in citta_lib.REG:
            try:
                arch = citta_lib.archivio(citta)
            except Exception:
                continue
            for slug, storia in arch.items():
                try:
                    titolo = storia.get("titolo", slug.replace("_", " "))
                    if not db_storie.esiste(citta, titolo):
                        db_storie.crea_storia(citta, titolo, [], force=True)
                except Exception:
                    continue
    except Exception:
        pass

def _reset_stati_morti():
    """solo all'avvio del server: una generazione 'in corso' da una sessione
    precedente non è più viva → azzera. NON va chiamato a ogni page load,
    altrimenti un F5 durante la generazione spegne l'indicatore."""
    for s in all_slugs():
        p = status_path(s)
        if not os.path.exists(p):
            continue
        try:
            st = json.load(open(p))
            if st.get("state") in ("generazione", "voce", "musica", "montaggio", "scrittura"):
                st["state"], st["msg"] = "", ""
                json.dump(st, open(p, "w"))
        except Exception:
            pass

def _slug_ok(slug):
    """True solo se slug è una stringa presente in SLUGS: protegge le route
    da input malformati o di percorsi non autorizzati."""
    return isinstance(slug, str) and slug in SLUGS

# ---------------- pagine ----------------
@app.get("/")
def home():
    # senza indicazioni si riapre l'ultima storia su cui hai lavorato, non la prima dell'elenco
    f_ultima = f"{BASE}/ultima_storia.txt"
    slug = request.args.get("slug")
    if not slug:
        try:
            slug = open(f_ultima, encoding="utf-8").read().strip()
        except OSError:
            slug = ""
    if slug not in SLUGS:
        slug = SLUGS[0]
    elif request.args.get("slug"):
        try:
            with open(f_ultima, "w", encoding="utf-8") as fh:
                fh.write(slug)
        except OSError:
            pass
    # quando e' stata toccata l'ultima volta ogni storia (per ordinare il menu)
    tempi = {}
    for s in SLUGS:
        try:
            dd = dpath(s)
            tempi[s] = int(max(os.path.getmtime(os.path.join(dd, x)) for x in os.listdir(dd)))
        except (OSError, ValueError):
            tempi[s] = 0
    cards = []
    try:
        d = json_load_rob(f"{dpath(slug)}/sceneggiatura.json")
    except Exception:
        d = {"titolo": slug, "tavole": []}
    for t in d["tavole"]:
        n = t["n"]
        has_bak = os.path.exists(f"{dpath(slug)}/images/tavola_{n:02d}_bak.png")
        hist = []
        hdir = f"{dpath(slug)}/images/history"
        if os.path.isdir(hdir):
            hist = sorted((f for f in os.listdir(hdir) if f.startswith(f"tavola_{n:02d}_") and f.endswith(".png")),
                          reverse=True)
        cards.append({"n": n, "overlay": scrittore_storie.a_capo(t["overlay"]), "voce": t.get("voce", ""),
                      "ruolo": t.get("ruolo", ""), "has_bak": has_bak, "hist": hist,
                      "nota": t.get("nota_immagine", ""), "originale": t.get("prompt_originale", ""),
                      "richiesta": ", ".join(x for x in ((t.get("soggetto") or "").strip(), (t.get("prompt") or "").strip()) if x),
                      "has_img": os.path.exists(f"{dpath(slug)}/images/tavola_{n:02d}.png")})
    reel = f"{dpath(slug)}/reel_{slug}.mp4"
    citta = slug_citta(slug)
    info = citta_lib.REG.get(citta, {})
    # raggruppamento per citta' per le tab: {citta: [slug,...]}
    gruppi = {}
    for s in all_slugs():
        gruppi.setdefault(slug_citta(s), []).append(s)
    return PAGE.replace("__SLUGS__", json.dumps(gruppi)).replace("__SLUG__", slug) \
             .replace("__VERSION__", VERSION).replace("__BUILD__", BUILD) \
             .replace("__CITTA_TITOLO__", info.get("titolo_sito", slug.upper())) \
             .replace("__DATA__", json.dumps({"titolo": d["titolo"], "cards": cards, "n_tavole": len(cards), \
                                              "citta": citta, "apribile": info.get("apribile", ""),
                                              "chiusura": citta_lib.chiusura(citta), "tempi": tempi,
                                              "fonte": d.get("fonte", ""), "fonte_titolo": d.get("fonte_titolo", ""),
                                              "fonte_url": d.get("fonte_url", "")})) \
             .replace("__HASREEL__", "1" if os.path.exists(reel) else "0") \
             .replace("__REELURL__", f"/video/{slug}?t={int(time.time())}")

@app.get("/img/<slug>/<name>")
def img(slug, name):
    if slug not in SLUGS or ".." in name: abort(404)
    f = f"{dpath(slug)}/images/{name}"
    if not os.path.isfile(f): abort(404)   # non ancora generata: 404 pulito, niente traceback nel log
    return send_file(f)

@app.get("/video/<slug>")
def video(slug):
    if slug not in SLUGS: abort(404)
    p = request.args.get("p", "ig")
    f = {"ig": f"{dpath(slug)}/reel_{slug}_IG.mp4",
         "tt": f"{dpath(slug)}/reel_{slug}_TikTok.mp4"}.get(p)
    if not f or not os.path.exists(f):   # fallback: nome storico
        f = f"{dpath(slug)}/reel_{slug}.mp4"
    return send_file(f, conditional=True)

# ---------------- salvataggio testi ----------------
@app.post("/api/save")
def save():
    b = request.json
    slug = b["slug"]
    if not _slug_ok(slug):
        return jsonify({"ok": False, "msg": "slug sconosciuto"}), 400
    p = f"{dpath(slug)}/sceneggiatura.json"
    d = json_load_rob(p)
    prima = json.dumps(d, sort_keys=True, ensure_ascii=False)
    titolo_prima = d.get("titolo")
    for item in b["tavole"]:
        for t in d["tavole"]:
            if t["n"] == item["n"]:
                t["overlay"] = item["overlay"].rstrip()
                if item.get("voce", "").strip() and item["voce"].strip() != item["overlay"].strip():
                    t["voce"] = item["voce"].strip()
                else:
                    t.pop("voce", None)
    if b.get("titolo") is not None:
        d["titolo"] = b["titolo"]
    cambiato = json.dumps(d, sort_keys=True, ensure_ascii=False) != prima
    if cambiato:
        json_dump_atomic(d, p)
    if d.get("titolo") != titolo_prima:
        subprocess.run([PY, f"{BASE}/cover.py", "--slug", slug,
                        "--citta", slug_citta(slug)], capture_output=True)
    return jsonify({"ok": True, "cambiato": cambiato})

# ---------------- anteprima voce per tavola ----------------
@app.post("/api/preview")
def preview():
    b = request.json
    slug, n, testo = b["slug"], b["n"], b["text"]
    if not _slug_ok(slug):
        return jsonify({"ok": False, "msg": "slug sconosciuto"}), 400
    n = int(n)
    out = f"/tmp/prev_{slug}_{n}.wav"
    # sincrono: il browser chiede l'audio SUBITO, non deve arrivare prima che esista.
    # Kokoro vive nel venv dedicato (PYVOICE), non nel venv principale.
    r = subprocess.run([PYVOICE, "-c",
        "import sys, voice; voice.parla(voice.testo_voce(sys.argv[1]), sys.argv[2], 1.0)",
        testo, out], cwd=BASE, capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        return jsonify({"ok": False, "msg": (r.stderr or "")[-300:]}), 500
    return jsonify({"ok": True, "url": f"/prev/{slug}/{n}?t={int(os.path.getmtime(out))}"})

@app.get("/prev/<slug>/<n>")
def prev(slug, n):
    if not _slug_ok(slug):
        abort(404)
    return send_file(f"/tmp/prev_{slug}_{n}.wav")

# ---------------- rigenera immagine ----------------
PROMPT_NOTA = """Sei l'assistente di un disegnatore automatico (un modello che crea immagini da una descrizione in inglese).
L'immagine di una scena e' venuta sbagliata. Chi la guarda ha scritto una NOTA in italiano: dice cosa non va o cosa deve vedersi.
Riscrivi la descrizione della scena in modo che l'immagine rispetti la nota.

TESTO DELLA SCENA (italiano): {overlay}
DESCRIZIONE USATA FINORA (inglese): {vecchio}
NOTA (italiano): {nota}

Regole:
- Scrivi in INGLESE. Rispondi SOLO con questo JSON: {{"soggetto": "...", "prompt": "..."}}
- "soggetto": al massimo 14 parole. E' la cosa che la NOTA chiede di vedere, per prima.
- "prompt": al massimo 22 parole. Ambiente e inquadratura.
- Il disegnatore NON capisce le azioni: capisce le COSE VISIBILI. Trasforma ogni azione in oggetti che si vedono.
  Esempi: "il soffitto crolla" -> "collapsed cathedral ceiling, huge hole in the roof, falling stone blocks, rubble and dust cloud on the floor".
  "la citta' brucia" -> "houses on fire, tall flames, thick black smoke". "il fiume esonda" -> "flooded street, water up to the doors".
- Se la nota dice che qualcosa NON deve esserci, toglilo dalla descrizione (non scrivere "no ..." o "without ...").
- Niente stile, niente secolo, niente nome della citta' (li aggiunge il programma). Niente nomi propri di persona:
  scrivi "an elderly bishop", "a young woman". Le persone: a campo medio o lontano, mai primo piano del volto.
"""

def _prompt_da_nota(slug, n, nota):
    """la nota in italiano diventa una nuova richiesta in inglese per il disegnatore (AI locale).
    Ritorna (soggetto, prompt). Solleva un errore se l'AI non da' una risposta utilizzabile."""
    p = f"{dpath(slug)}/sceneggiatura.json"
    doc = json_load_rob(p)
    t = next(x for x in doc["tavole"] if int(x["n"]) == n)
    vecchio = ", ".join(x for x in ((t.get("soggetto") or "").strip(), (t.get("prompt") or "").strip()) if x)
    ultimo = None
    for _ in (1, 2):
        try:
            r = scrittore_storie._ollama(PROMPT_NOTA.format(overlay=" ".join(str(t.get("overlay", "")).split()),
                                                           vecchio=vecchio, nota=nota), maxtok=300, ctx=4096, temp=0.3)
            j = caption_mod._primo_json(r)
            pulito = lambda s, k: " ".join(re.sub(r"[^A-Za-z0-9 ,'\-]", " ", str(s or "")).split()[:k])
            sog, pr = pulito(j.get("soggetto"), 16), pulito(j.get("prompt"), 26)
            if len(sog.split()) < 3:
                raise ValueError("descrizione troppo corta")
            t.setdefault("prompt_originale", vecchio)          # la prima richiesta resta scritta, per confronto
            t["nota_immagine"], t["soggetto"], t["prompt"] = nota, sog, pr or "medium shot"
            json_dump_atomic(doc, p)
            return sog, t["prompt"]
        except scrittore_storie.Interrotto:
            raise
        except Exception as e:
            ultimo = e
    raise RuntimeError(f"l'AI locale non ha saputo tradurre la nota ({str(ultimo)[:80]}). È accesa? Riprova.")

@app.get("/api/tavola_richiesta/<slug>/<int:n>")
def tavola_richiesta(slug, n):
    if not _slug_ok(slug):
        abort(404)
    t = next((x for x in json_load_rob(f"{dpath(slug)}/sceneggiatura.json")["tavole"] if int(x["n"]) == n), {})
    return jsonify({"richiesta": ", ".join(x for x in ((t.get("soggetto") or "").strip(), (t.get("prompt") or "").strip()) if x),
                    "nota": t.get("nota_immagine", ""), "originale": t.get("prompt_originale", "")})

@app.post("/api/tavola_richiesta")
def tavola_richiesta_salva():
    """la richiesta al disegnatore scritta (o ritoccata) a mano nella pagina."""
    b = request.json or {}
    slug, n = b.get("slug", ""), int(b.get("n") or 0)
    if not _slug_ok(slug):
        return jsonify({"ok": False, "msg": "slug sconosciuto"}), 400
    testo = " ".join(re.sub(r"[^A-Za-zÀ-ÿ0-9 ,.'\-]", " ", str(b.get("richiesta") or "")).split())[:600]
    if len(testo.split()) < 3:
        return jsonify({"ok": False, "msg": "la richiesta è troppo corta: servono almeno tre parole"}), 400
    p = f"{dpath(slug)}/sceneggiatura.json"
    doc = json_load_rob(p)
    t = next((x for x in doc["tavole"] if int(x["n"]) == n), None)
    if t is None:
        return jsonify({"ok": False, "msg": "tavola non trovata"}), 400
    vecchio = ", ".join(x for x in ((t.get("soggetto") or "").strip(), (t.get("prompt") or "").strip()) if x)
    if testo != vecchio:
        t.setdefault("prompt_originale", vecchio)
        t.pop("soggetto", None)            # tutto il testo scritto a mano diventa la scena, nell'ordine in cui l'hai scritto
        t["prompt"] = testo
        json_dump_atomic(doc, p)
    return jsonify({"ok": True, "richiesta": testo, "originale": t.get("prompt_originale", "")})

@app.post("/api/regen")
def regen():
    b = request.json
    slug, n = b["slug"], int(b["n"])
    nota = " ".join(str(b.get("nota") or "").split())[:400]
    if not _slug_ok(slug):
        return jsonify({"ok": False, "msg": "slug sconosciuto"}), 400
    def work():
        with _gen_lock:
            try:
                _inizio_lavoro(slug)
                if nota:
                    set_status(slug, regen_n=n, state="generazione", msg="leggo la tua nota e riscrivo la richiesta per il disegnatore (circa 1 minuto)…")
                    sog, pr = _prompt_da_nota(slug, n, nota)
                    _log_line(slug, "generazione", f"🎨 tavola {n}, nota «{nota[:60]}» → nuova richiesta: {sog}, {pr}")
                scrittore_storie.libera_gpu()
                set_status(slug, regen_n=n, state="generazione", msg="carico il modello delle immagini…")
                r = _esegui([PY, f"{BASE}/regen_worker.py", "--slug", slug, "--n", str(n)])
                if r.returncode != 0:
                    set_status(slug, regen_n=0, state="errore", msg=(r.stderr or r.stdout)[-300:])
                else:
                    # NIENTE rimontaggio automatico: prima partiva da solo, in silenzio,
                    # per alcuni minuti a ogni 🎲 (4 immagini = 4 montaggi). Ora la pagina
                    # avvisa che il video e' vecchio e si rimonta UNA volta, quando si vuole.
                    set_status(slug, regen_n=0, state="", msg="")
            except scrittore_storie.Interrotto:
                _fine_interrotto(slug)
            except Exception as e:
                set_status(slug, regen_n=0, state="errore", msg=str(e)[:200])
            finally:
                _lavoro["slug"] = ""
                scrittore_storie.STOP.clear()
    threading.Thread(target=work, daemon=True).start()
    return jsonify({"ok": True})

@app.get("/hist/<slug>/<name>")
def hist_img(slug, name):
    if slug not in SLUGS or ".." in name or not name.endswith(".png"):
        abort(404)
    return send_file(f"{dpath(slug)}/images/history/{name}")

@app.post("/api/restore")
def restore():
    b = request.json
    slug, n = b["slug"], int(b["n"])
    if not _slug_ok(slug):
        return jsonify({"ok": False, "msg": "slug sconosciuto"}), 400
    cur = f"{dpath(slug)}/images/tavola_{n:02d}.png"
    # salva la versione attuale in cronologia prima di ripristinare
    if os.path.exists(cur):
        import time as _t
        hdir = f"{dpath(slug)}/images/history"
        os.makedirs(hdir, exist_ok=True)
        src = f"{hdir}/tavola_{n:02d}_restore_{_t.strftime('%Y%m%d_%H%M%S')}.png"
        shutil.copy(cur, src)
    src_name = b.get("src")
    if src_name and ".." not in src_name:
        cand = f"{dpath(slug)}/images/history/{src_name}"
    else:
        hdir = f"{dpath(slug)}/images/history"
        h = sorted((f for f in os.listdir(hdir) if f.startswith(f"tavola_{n:02d}_") and f.endswith(".png")), reverse=True) if os.path.isdir(hdir) else []
        cand = f"{hdir}/{h[0]}" if h else f"{dpath(slug)}/images/tavola_{n:02d}_bak.png"
    if os.path.exists(cand):
        shutil.copy(cand, cur)
    return jsonify({"ok": True})

# ---------------- suggestione storie da Wikipedia ----------------
import suggest_storie
import scrittore_storie
import threading


def _scrivi_bg(slug, pid=None):
    """thread: lo scrittore LLM compila la sceneggiatura (10-30 min su CPU)."""
    citta = slug_citta(slug)
    with _gen_lock:
        try:
            _inizio_lavoro(slug)
            _log_line(slug, "scrittura", f"✍️ scrittore locale: {scrittore_storie.MODEL} (AI locale) — cerco la fonte e scrivo le tavole…")
            set_status(slug, state="scrittura", msg="lo scrittore locale sta scrivendo (10-30 min su CPU)...")
            storia = citta_lib.archivio(citta).get(slug, {})
            titolo = storia.get("titolo", slug.replace("_", " "))
            out = scrittore_storie.scrivi(citta, titolo, pid=pid,
                log=lambda m, _s=slug: _log_line(_s, "scrittura", str(m)))
            # salva nell'archivio della citta'
            arch = citta_lib.archivio(citta)
            arch[slug] = out
            ap = f"{citta_lib.BASE}/{citta_lib.REG[citta]['archivio']}"
            json_dump_atomic(arch, ap)
            # copia nella cartella di lavoro + copertina citta'
            dd = citta_lib.outdir(citta, slug)
            os.makedirs(f"{dd}/images", exist_ok=True)
            json_dump_atomic(out, f"{dd}/sceneggiatura.json")
            subprocess.run([PY, f"{BASE}/cover.py", "--slug", slug, "--citta", citta],
                           capture_output=True)
            _scrivi_didascalie(slug, log=lambda m, _s=slug: _log_line(_s, "scrittura", str(m)))
            _log_line(slug, "scrittura", f"✓ scrittura completata: {len(out['tavole'])} tavole — ora puoi generaLe le immagini sul testo definitivo")
            set_status(slug, state="pronto", msg=f"scrittura completata: {len(out['tavole'])} tavole")
        except scrittore_storie.Interrotto:
            _fine_interrotto(slug)
        except Exception as e:
            _log_line(slug, "errore", f"scrittura fallita: {str(e)[:200]}")
            set_status(slug, state="errore", msg=f"scrittura fallita: {e}")
        finally:
            _lavoro["slug"] = ""
            scrittore_storie.STOP.clear()

@app.post("/api/storia_scrivi")
def api_storia_scrivi():
    b = request.json or {}
    slug = b.get("slug") or ""
    if slug not in SLUGS:
        return jsonify({"ok": False, "msg": "slug sconosciuto"}), 400
    if _gen_lock.locked():
        return jsonify({"ok": False, "msg": "C'è già una lavorazione in corso: aspetta che finisca."}), 409
    threading.Thread(target=_scrivi_bg, args=(slug, b.get("pid")), daemon=True).start()
    return jsonify({"ok": True})

@app.post("/api/storia_suggerisci")
def api_storia_suggerisci():
    b = request.json or {}
    citta = (b.get("citta") or "").strip().lower()
    if not citta:
        return jsonify({"ok": False, "msg": "citta' obbligatoria"}), 400
    try:
        n = int(b.get("n", 8))
    except ValueError:
        n = 8
    try:
        sugg = suggest_storie.cerca(citta, n=n)
    except Exception as e:
        return jsonify({"ok": False, "msg": f"ricerca web fallita: {e}"}), 502
    return jsonify({"ok": True, "citta": citta, "suggerimenti": sugg, "avviso": suggest_storie.AVVISO[0]})

@app.get("/api/storia_suggerisci_passo")
def api_storia_suggerisci_passo():
    return jsonify(suggest_storie.PASSO)

# ---------------- meta / citta' / storie (pannello impostazioni) ----------------
@app.get("/api/meta")
def meta():
    per_citta = {c: len(citta_lib.archivio(c)) for c in citta_lib.REG}
    try:
        db_tot = len(db_storie.lista())
    except Exception:
        db_tot = None
    return jsonify({"versione": VERSION, "build": BUILD, "base": BASE,
                    "citta": list(citta_lib.REG.keys()), "archivi": per_citta,
                    "db_totale": db_tot, "db_path": db_storie.DB_PATH,
                    "scrittore_modello": getattr(scrittore_storie, "MODEL", "?")})

@app.post("/api/citta")
def api_citta():
    nome = (request.json.get("nome") or "").strip()
    if not nome:
        return jsonify({"ok": False, "msg": "nome vuoto"}), 400
    c = citta_lib.aggiungi_citta(nome)
    _refresh_slugs()
    return jsonify({"ok": True, "citta": c})

@app.post("/api/storia_check")
def api_storia_check():
    b = request.json
    kw = [k.strip() for k in (b.get("keywords") or "").split(",") if k.strip()]
    dup, motivo = db_storie.controllo_duplicato((b.get("citta") or "").strip().lower(),
                                                b.get("titolo") or "", kw)
    return jsonify({"dup": dup, "motivo": motivo})

@app.post("/api/storia_crea")
def api_storia_crea():
    b = request.json
    citta = (b.get("citta") or "").strip().lower()
    titolo = (b.get("titolo") or "").strip()
    if not citta or not titolo:
        return jsonify({"ok": False, "msg": "citta' e titolo obbligatori"}), 400
    cmd = [sys.executable, f"{BASE}/nuova_storia.py", "--citta", citta,
           "--titolo", titolo, "--keywords", b.get("keywords") or ""]
    if b.get("force"):
        cmd.append("--force")
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=BASE)
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    _refresh_slugs()
    m = re.search(r"Storia:\s*\S+?/(\S+)", out)
    slug_nuovo = m.group(1) if m else None
    # rendi subito la storia editabile nello studio: scrivi lo sceneggiatura
    # di lavoro (scheletro) nella cartella output, se non esiste ancora
    scrittura = False
    try:
        if r.returncode == 0 and slug_nuovo:
            storia = citta_lib.archivio(citta).get(slug_nuovo)
            d = citta_lib.outdir(citta, slug_nuovo)
            if storia and not os.path.exists(f"{d}/sceneggiatura.json"):
                os.makedirs(f"{d}/images", exist_ok=True)
                json_dump_atomic(storia, f"{d}/sceneggiatura.json")
    except Exception as e:
        out += f"\n[warn] sceneggiatura non copiata: {e}"
    # fonte Wikipedia: se il frontend non ha già un pid, lo cerco io dal titolo
    pid = b.get("pid")
    _titolo_wiki = ""
    if not pid and r.returncode == 0 and slug_nuovo:
        try:
            pid, _titolo_wiki = scrittore_storie.cerca_pid(titolo)  # ritorna (pageid, titolo)
        except Exception:
            pid = None
    elif pid:
        _titolo_wiki = scrittore_storie.titolo_pagina(pid)
    # con la fonte: lo scrittore LLM compila tutta la storia da sé
    if r.returncode == 0 and slug_nuovo and pid:
        _refresh_slugs()
        threading.Thread(target=_scrivi_bg, args=(slug_nuovo, int(pid)),
                         daemon=True).start()
        scrittura = True
        out += f"\n📚 Fonte Wikipedia: «{_titolo_wiki or pid}». Scrittura automatica avviata. Se la fonte è sbagliata: Interrompi."
    return jsonify({"ok": r.returncode == 0, "msg": out[-600:], "slug": slug_nuovo,
                    "scrittura": scrittura})

@app.post("/api/storia_elimina")
def api_storia_elimina():
    """Elimina una storia: cartella in output/_cestino (recuperabile),
    voce dall'archivio json e dal DB duplicati."""
    slug = (request.json.get("slug") or "").strip()
    if not slug or slug not in SLUGS or ".." in slug:
        return jsonify({"ok": False, "msg": "storia non trovata"}), 404
    citta = slug_citta(slug)
    d = citta_lib.outdir(citta, slug)
    # titolo per il messaggio e per il DB (dal lavoro corrente o dall'archivio)
    titolo = None
    try:
        titolo = json.load(open(f"{d}/sceneggiatura.json", encoding="utf-8")).get("titolo")
    except Exception:
        pass
    try:
        for k, v in citta_lib.archivio(citta).items():
            if v.get("slug") == slug or k == slug:
                titolo = titolo or v.get("titolo")
    except Exception:
        pass
    # 1) cartella in _cestino (non cancellata proprio: recuperabile)
    cest = f"{OUTROOT}/_cestino"
    os.makedirs(cest, exist_ok=True)
    dest = f"{cest}/{citta}__{slug}__{int(time.time())}"
    shutil.move(d, dest)
    # 2) tolgo dal json di archivio della citta'
    try:
        ap = f"{BASE}/{citta_lib.REG[citta]['archivio']}"
        arch = json.load(open(ap, encoding="utf-8"))
        arch = {k: v for k, v in arch.items() if k != slug and not (
            isinstance(v, dict) and v.get("slug") == slug)}
        json_dump_atomic(arch, ap)
    except Exception as e:
        return jsonify({"ok": False, "msg": f"cartella spostata ma archivio non aggiornato: {e}"}), 500
    # 3) tolgo dal DB duplicati (il DB ha il slug del TITOLO, non quello
    #    della cartella: provo con il titolo esatto e con lo slug normalizzato)
    try:
        rimosso_db = db_storie.elimina(citta, titolo=titolo, slug=slug.replace("_", "-"))
    except Exception:
        rimosso_db = False
    _refresh_slugs()
    return jsonify({"ok": True, "slug_rimosso": slug,
                    "msg": f"\u00ab{titolo or slug}\u00bb eliminata (cartella in output/_cestino, recuperabile; DB: {'ok' if rimosso_db else 'voce non presente'})"})

# ---------------- montaggio ----------------
def monta(slug):
    try:
        _sposta_invito(slug)
        set_status(slug, state="voce", msg="sintesi voce in corso (copertina + 12 tavole)...")
        r = subprocess.run([PYVOICE, f"{BASE}/voice.py", "--slug", slug], capture_output=True, text=True, cwd=BASE)
        if r.returncode != 0:
            set_status(slug, state="errore", msg=(r.stderr or r.stdout)[-300:]); return
        # musica: sempre rifatta dopo la voce (synth_music.py legge voce.wav).
        # Se fallisce, si continua lo stesso senza musica.
        set_status(slug, state="musica", msg="sintesi musica...")
        try:
            if os.path.exists(f"{dpath(slug)}/musica.wav"):
                os.remove(f"{dpath(slug)}/musica.wav")
            rm = _esegui([PYVOICE, f"{BASE}/synth_music.py", "--slug", slug])
            if rm.returncode != 0:
                print(f"[{slug}] ATT: musica fallita: {(rm.stderr or rm.stdout)[-300:]}", flush=True)
        except Exception:
            pass
        set_status(slug, state="montaggio", msg="montaggio reel IG + TikTok (2 export)...")
        r = subprocess.run([PY, f"{BASE}/assemble.py", "--slug", slug], capture_output=True, text=True, cwd=BASE)
        if r.returncode != 0:
            set_status(slug, state="errore", msg=(r.stderr or r.stdout)[-300:]); return
        set_status(slug, state="fatto", msg="reel IG + TikTok pronti")
    except Exception as e:
        set_status(slug, state="errore", msg=str(e)[:300])

@app.post("/api/monta")
def monta_start():
    slug = request.json["slug"]
    if not _slug_ok(slug):
        return jsonify({"ok": False, "msg": "slug sconosciuto"}), 400
    threading.Thread(target=monta, args=(slug,), daemon=True).start()
    return jsonify({"ok": True})

# ---------------- genera tutto (immagini + voce + musica + reel) ----------------
def _free_vram_mb():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free",
                              "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=30)
        return int(out.stdout.strip().splitlines()[0])
    except Exception:
        return 0

# ---------------- scelta GPU: modello capace + popup "svuota o turbo" ----------
# Regola decisa dall'utente: le tavole definitive usano il modello CAPACE
# (Juggernaut/SDXL Base, ~28 step) che va SOLO su GPU. Quando arriva la fase
# immagini:
#  · GPU libera e >=7GB -> carico il capace, senza chiedere nulla
#  · GPU occupata da processi che NON sono del programma -> popup nel browser:
#      "svuota la GPU e usa il capace" oppure "turbo su GPU (rischi OOM)"
#  · niente CUDA -> turbo su CPU (comportamento vecchio)
NOI = ("generate_images.py", "regen_worker.py")   # processi GPU nostri
_gpu_choice_ev = {}    # slug -> threading.Event (sblocco al clic nel popup)
_gpu_choice_res = {}   # slug -> "svuota" | "turbo"

CAPABLE_MB = 7000      # VRAM necessaria al modello capace (fp16 + margine)


def _cuda_presente():
    try:
        return subprocess.run(["nvidia-smi"], capture_output=True, timeout=15).returncode == 0
    except Exception:
        return False


def _gpu_procs_esterne():
    """[(pid, MB, nome)] dei processi che usano la GPU ma NON sono del programma.
    Il nome si legge da /proc/<pid>/cmdline; se non leggibile, pid sconosciuto
    viene considerato esterno (meglio un popup di troppo che un OOM)."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_memory",
                              "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=30)
        res = []
        for line in out.stdout.strip().splitlines():
            pid, mb = [x.strip() for x in line.split(",")[:2]]
            pid = int(pid); mb = int(mb)
            try:
                cmd = open(f"/proc/{pid}/cmdline", "rb").read().decode("utf-8", "replace")
            except OSError:
                cmd = "?"   # non leggibile: trattalo come esterno
            nome = os.path.basename(cmd.split("\x00")[0]) or cmd.split()[0][:20]
            if any(p in cmd for p in NOI):
                continue    # nostro: non e' 'esterno'
            res.append((pid, mb, nome))
        return res
    except Exception:
        return []


def _svuota_gpu(serve_mb, timeout=90):
    """SIGTERM ai processi esterni, poi SIGKILL se non bastano. Ritorna la VRAM
    libera finale."""
    pids = [p for p, _, _ in _gpu_procs_esterne()]
    for p in pids:
        try:
            os.kill(p, signal.SIGTERM)
        except OSError:
            pass
    for _ in range(10):
        time.sleep(3)
        if _free_vram_mb() >= serve_mb:
            break
    for p in pids:   # i testardi li eliminiamo
        try:
            os.kill(p, signal.SIGKILL)
        except OSError:
            pass
    for _ in range(10):
        time.sleep(3)
        f = _free_vram_mb()
        if f >= serve_mb:
            return f
    return f


def _scelta_motore_gpu(slug, n_img):
    """Decide (model, argv_extra) per la fase immagini. Puo' BLOCCARE aspettando
    la scelta dell'utente nel popup (stato 'scelta_gpu')."""
    if scrittore_storie.libera_gpu():       # i testi hanno finito: la memoria video torna alle immagini
        _log_line(slug, "generazione", "♻️ tolgo il modello dei testi dalla scheda video: ora serve alle immagini")
    free = _free_vram_mb()
    if not _cuda_presente():
        return "stabilityai/sdxl-turbo", []
    ext = _gpu_procs_esterne()
    if not ext and free >= CAPABLE_MB:
        _log_line(slug, "generazione", f"✓ GPU libera ({free}MiB): modello CAPACE su GPU "
                                       f"(~{n_img} tavole × ~40-60s)")
        return "capable", ["--device", "cuda"]
    if ext:
        occ = ", ".join(f"{n} ({mb}MB)" for _, mb, n in ext[:4])
        ev = threading.Event()
        _gpu_choice_ev[slug] = ev
        _gpu_choice_res.pop(slug, None)
        _log_line(slug, "scelta_gpu", f"⚠ GPU occupata da: {occ} — libera: {free}MiB. "
                                      f"In attesa della tua scelta nel popup...")
        set_status(slug, state="scelta_gpu",
                   msg=f"GPU occupata da {occ} — scegli nel popup",
                   gpu_ext=[{"pid": p, "mb": mb, "nome": n} for p, mb, n in ext],
                   vram=free)
        ev.wait(timeout=3600)   # 1 ora: se non rispondi, fallback CPU
        _controlla_stop()       # «Interrompi» premuto mentre il popup aspettava
        choice = _gpu_choice_res.pop(slug, None)
        _gpu_choice_ev.pop(slug, None)
        if choice == "svuota":
            _log_line(slug, "scelta_gpu", "♻️ svuoto la GPU: chiudo i processi esterni...")
            set_status(slug, state="generazione", msg="svuoto la GPU e carico il modello capace...")
            f = _svuota_gpu(CAPABLE_MB)
            if f >= CAPABLE_MB:
                _log_line(slug, "generazione", f"✓ GPU svuotata ({f}MiB liberi): modello CAPACE su GPU")
                return "capable", ["--device", "cuda", "--svuota-ok"]
            _log_line(slug, "generazione", f"⚠ anche dopo la pulizia restano solo {f}MiB: turbo su CPU")
            return "stabilityai/sdxl-turbo", []
        _log_line(slug, "scelta_gpu", "⚡ scelta: turbo (GPU se basta, altrimenti CPU)")
        return "stabilityai/sdxl-turbo", []
    # GPU presente ma occupata da qualcosa di non identificabile e senza spazio:
    # comportamento vecchio (turbo, la scelta del dispositivo la fa lo script)
    return "stabilityai/sdxl-turbo", []

_gen_logs = {}  # slug -> [ {ts, state, msg}, ... ]

def _log_line(slug, state, msg, **extra):
    arr = _gen_logs.setdefault(slug, [])
    arr.append({"ts": time.time(), "state": state, "msg": msg})
    if len(arr) > 60: arr.pop(0)
    set_status(slug, state=state, msg=msg, logs=arr[-30:], **extra)

def _archivio_doc(citta, slug):
    """il doc di lavoro se leggibile, altrimenti l'archivio della citta'."""
    d = dpath(slug)
    try:
        return json_load_rob(f"{d}/sceneggiatura.json")
    except Exception:
        arch = json_load_rob(f"{citta_lib.BASE}/{citta_lib.REG[citta]['archivio']}")
        if slug not in arch:
            return None
        doc = arch[slug]
        json_dump_atomic(doc, f"{d}/sceneggiatura.json")
        return doc

def genera_tutto(slug, tutto=False, solo=None):
    """Pipeline completa per lo studio.
    tutto=False → idempotente (salta le fasi già fatte).
    tutto=True  → 'rifai tutto': rigenera le immagini da zero anche se già
                  presenti (backup in images/history/), voce, musica e reel.
    solo=None          → pipeline completa
    solo='immagini'    → solo rigenera immagini (backup history), poi voce+musica+reel
    solo='voce'        → solo voce + musica + reel (immagini esistenti non toccate)
    solo='musica'      → solo musica + reel (voce e immagini esistenti non toccate)
    solo='testi'       → rigenera testi con LLM, poi voce+musica+reel
    La voce viene SEMPRE rifatta; di conseguenza la musica viene sempre rifatta
    dopo la voce (synth_music.py calcola la durata leggendo voce.wav), poi il reel.
    """
    with _gen_lock:
        try:
            _inizio_lavoro(slug)
            d = dpath(slug)
            citta = slug_citta(slug)
            doc = _archivio_doc(citta, slug)
            if doc is None:
                set_status(slug, state="errore", msg="manca la sceneggiatura (e l'archivio non ha questo slug)")
                return
            n_tot = len(doc["tavole"])
            _log_line(slug, "avvio", f"pipeline avviata{' (RIFAI TUTTO)' if tutto else ''}: {n_tot} tavole da valutare")
            # TESTO ANCORA DA SCRIVERE? (scheletro 'TODO'): prima la scrittura
            # LLM, poi le immagini. Le immagini si fanno SEMPRE sul testo
            # definitivo: niente tavole disegnate da un 'TODO overlay'.
            testo_da_scrivere = any(
                not str(t.get("overlay") or "").strip()
                or str(t.get("overlay") or "").strip().upper().startswith("TODO")
                for t in doc["tavole"])
            if testo_da_scrivere:
                _log_line(slug, "scrittura", "⚠ i testi sono ancora uno scheletro (TODO): scrivo prima la sceneggiatura con l'LLM, poi farò le immagini sul testo definitivo")
            vram = _free_vram_mb()
            # il motore della fase immagini NON si sceglie piu' qui: lo decide
            # _scelta_motore_gpu() (capace su GPU di default; popup se la GPU
            # e' occupata da processi esterni). Variabili di riserva per i log
            # delle fasi precedenti alla generazione.
            model = "(si sceglie prima della generazione)"
            da_fare = [n for n in range(1, n_tot + 1)
                       if not os.path.exists(f"{d}/images/tavola_{n:02d}.png")]
            # --- fase testi: scrittura/riscrittura con LLM (obbligatoria se
            #     il testo è TODO, oppure esplicita con solo='testi') ---
            if solo == 'testi' or testo_da_scrivere:
                pid = None
                try:
                    citta = slug_citta(slug)
                    storia = citta_lib.archivio(citta).get(slug, {})
                    titolo = storia.get("titolo", slug.replace("_", " "))
                    pid = storia.get("pid") or storia.get("wiki_pid")
                except Exception:
                    titolo = slug.replace("_", " ")
                _log_line(slug, "scrittura", f"rifacimento testi con LLM: {titolo}")
                _log_line(slug, "scrittura", f"✍️ modello scrittore: {scrittore_storie.MODEL} (AI locale)")
                set_status(slug, state="scrittura", msg="lo scrittore locale sta riscrivendo i testi (10-30 min su CPU)...")
                try:
                    out = scrittore_storie.scrivi(citta, titolo, pid=pid,
                        log=lambda m, _s=slug: _log_line(_s, "scrittura", str(m)))
                    arch = citta_lib.archivio(citta)
                    arch[slug] = out
                    json_dump_atomic(arch, f"{citta_lib.BASE}/{citta_lib.REG[citta]['archivio']}")
                    json_dump_atomic(out, f"{d}/sceneggiatura.json")
                    subprocess.run([PY, f"{BASE}/cover.py", "--slug", slug, "--citta", citta],
                                   capture_output=True)
                    doc = out  # aggiorna il doc locale
                    n_tot = len(doc["tavole"])
                    _scrivi_didascalie(slug, log=lambda m, _s=slug: _log_line(_s, "scrittura", str(m)))
                    doc = json_load_rob(f"{d}/sceneggiatura.json")
                    _log_line(slug, "scrittura", f"✓ testi riscritti ({n_tot} tavole) — ora immagini, voce, musica, reel")
                    da_fare = list(range(1, n_tot + 1))  # rigenera anche le immagini
                except Exception as e:
                    _log_line(slug, "errore", f"scrittura fallita: {e}")
                    set_status(slug, state="errore", msg=f"scrittura fallita: {e}")
                    return
            if solo == 'immagini':
                # backup history poi rigenera tutte
                import time as _t
                for n in range(1, n_tot + 1):
                    src = f"{d}/images/tavola_{n:02d}.png"
                    if os.path.exists(src):
                        hdir = f"{d}/images/history"
                        os.makedirs(hdir, exist_ok=True)
                        shutil.copy2(src, f"{hdir}/tavola_{n:02d}_{_t.strftime('%Y%m%d_%H%M%S')}.png")
                        os.remove(src)
                da_fare = list(range(1, n_tot + 1))
                _log_line(slug, "generazione", f"♻️ rifacimento immagini: {len(da_fare)} tavole — modello {model}")
            elif tutto:
                # backup delle versioni correnti prima di rifarle
                import time as _t
                for n in da_fare or range(1, n_tot + 1):
                    src = f"{d}/images/tavola_{n:02d}.png"
                    if os.path.exists(src):
                        hdir = f"{d}/images/history"
                        os.makedirs(hdir, exist_ok=True)
                        shutil.copy2(src, f"{hdir}/tavola_{n:02d}_{_t.strftime('%Y%m%d_%H%M%S')}.png")
                        os.remove(src)
                da_fare = [n for n in range(1, n_tot + 1)]
                _log_line(slug, "generazione", f"♻️ rifacimento completo: {len(da_fare)} immagini — modello {model}")
            elif not da_fare:
                _log_line(slug, "skip", "tutte le immagini gia' presenti")
            else:
                _log_line(slug, "generazione", f"parto con {len(da_fare)} immagini — modello {model} (~45s ciascuna su CPU)")
            if solo != 'voce' and da_fare:
                # BATCH: una sola chiamata per tutte le tavole, cosi' il modello
                # viene caricato UNA volta sola. La scelta del motore (capace su
                # GPU / popup se la GPU e' occupata) avviene qui, subito prima.
                model, extra = _scelta_motore_gpu(slug, len(da_fare))
                if model == "capable":
                    per_img = 60    # ~28 step su GPU: ~40-60s a tavola
                else:
                    per_img = 60 if _free_vram_mb() >= 4500 else 270
                etichetta = "Juggernaut/SDXL" if model == "capable" else "SDXL-Turbo"
                eta_min = len(da_fare) * per_img // 60 + 3
                _log_line(slug, "generazione",
                          f"{len(da_fare)} tavole in coda — {etichetta} (look 300/graphic-novel), "
                          f"~{eta_min} min totali", gen_i=0, gen_tot=len(da_fare))
                # TUTTO l'output del worker va su <storia>/generazione.log:
                # prima si tenevano solo le ultime 6 righe e i traceback veri
                # (es. errori dtype CUDA) erano persi del tutto.
                gen_log = f"{d}/generazione.log"
                from collections import deque

                def _batch_immagini(tavole):
                    tail = deque(maxlen=6)
                    with open(gen_log, "a", encoding="utf-8") as lf:
                        lf.write(f"\n=== {time.strftime('%d/%m %H:%M:%S')} batch: "
                                 f"{len(tavole)} tavole {tavole} ===\n")
                        lf.flush()
                        cmd = [PY, f"{BASE}/generate_images.py", "--storia", slug,
                               "--model", model, *extra,
                               "--tavola", *[str(n) for n in tavole]]
                        if tutto or solo == 'immagini':
                            cmd += ["--seed", str(random.randint(1, 10**9))]
                        _controlla_stop()
                        proc = subprocess.Popen(cmd,
                                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                                text=True, cwd=BASE, start_new_session=True)
                        _lavoro["proc"] = proc
                        for line in proc.stdout:
                            line = line.rstrip("\n")
                            lf.write(line + "\n"); lf.flush()
                            s = line.strip()
                            tail.append(s)
                            if s.startswith("PROGRESSI|"):
                                _, di, tot, n = s.split("|")
                                _log_line(slug, "generazione", f"✓ tavola {n} completata ({di}/{tot})",
                                          gen_i=int(di), gen_tot=int(tot))
                            elif s.startswith("FALLITE|"):
                                _, k, lista = s.split("|")
                                _log_line(slug, "errore",
                                          f"⚠ {k} tavole fallite ({lista}): dettagli in generazione.log")
                            elif s.startswith("Carico") or "ERRORE" in s:
                                _log_line(slug, "generazione", s[:160])
                        rc = proc.wait()
                        _lavoro["proc"] = None
                    _controlla_stop()
                    return rc, tail

                rc, tail = _batch_immagini(da_fare)
                missing = [n for n in da_fare
                           if not os.path.exists(f"{d}/images/tavola_{n:02d}.png")]
                if missing:
                    # retry automatico in PROCESSO NUOVO: contesto CUDA pulito.
                    # La majority degli errori di generatione (dtype/OOM strani)
                    # arriva da conflitti con il modello del chat riavviato a meta'.
                    _log_line(slug, "generazione",
                              f"♻️ {len(missing)} tavole mancanti ({missing}): "
                              f"ritento in processo nuovo (contesto GPU pulito)...")
                    set_status(slug, state="generazione",
                               msg=f"ritento {len(missing)} tavole fallite in processo nuovo...")
                    rc, tail = _batch_immagini(missing)
                    missing = [n for n in da_fare
                               if not os.path.exists(f"{d}/images/tavola_{n:02d}.png")]
                if rc != 0 or missing:
                    err = " | ".join(tail)[-300:]
                    _log_line(slug, "errore", f"generazione fallita (mancano: {missing}) — {err} — traceback completo in generazione.log")
                    set_status(slug, state="errore",
                               msg=f"generazione fallita (mancano tavole: {missing}) — {err} — dettagli in generazione.log")
                    return
                _log_line(slug, "generazione", f"✓ tutte le {len(da_fare)} immagini pronte")

            # --- fase voce ---
            if _sposta_invito(slug):
                _log_line(slug, "voce", "✓ invito a seguire tolto dall'ultima tavola: ora ha la sua schermata finale")
            # dizionario delle pronunce: prendo l'ultima versione condivisa con gli audiolibri
            try:
                ok_diz, msg_diz = pronuncia.aggiorna_condiviso()
                if ok_diz:
                    _log_line(slug, "voce", f"📖 dizionario delle pronunce aggiornato ({msg_diz})")
            except Exception:
                pass
            sd = pronuncia.stato()
            _log_line(slug, "voce", f"sintesi voce — dizionario: {sd['locali']} correzioni tue, "
                                    f"{sd['condivise']} pronunce e {sd['accenti']} accenti dagli audiolibri")
            set_status(slug, state="voce", msg="sintesi voce (copertina + tavole)...")
            r = _esegui([PYVOICE, f"{BASE}/voice.py", "--slug", slug])
            if r.returncode != 0:
                set_status(slug, state="errore", msg="voce fallita: " + (r.stderr or r.stdout)[-300:])
                return
            for riga in (r.stdout or "").splitlines():
                if riga.startswith("VOCE|"):          # VOCE|nuovi|riusati|elenco
                    _, nuovi, riusati, quali = riga.split("|", 3)
                    _log_line(slug, "voce", f"✓ voce: riletti {nuovi} pezzi ({quali}), riusati {riusati} già pronti")

            # --- fase musica ---
            # SEMPRE dopo la voce: synth_music.py calcola la durata della musica
            # leggendo voce.wav. E sempre rifatta (la voce viene sempre rifatta).
            _log_line(slug, "musica", "voce pronta — passo a sintesi musica")
            set_status(slug, state="musica", msg="sintesi musica...")
            musica_ok = True
            if os.path.exists(f"{d}/musica.wav"):
                os.remove(f"{d}/musica.wav")
            rm = _esegui([PYVOICE, f"{BASE}/synth_music.py", "--slug", slug])
            if rm.returncode != 0 or not os.path.exists(f"{d}/musica.wav"):
                musica_ok = False
                print(f"[{slug}] ATT: musica fallita: {(rm.stderr or rm.stdout)[-300:]}",
                      flush=True)
                set_status(slug, state="musica",
                           msg="⚠ sintesi musica fallita — continuo senza musica")

            # --- fase montaggio ---
            _log_line(slug, "montaggio", "voce+musica pronte — montaggio reel IG + TikTok + carousel")
            # storie nate prima della 2.8.18: le didascalie si scrivono qui, una volta sola
            try:
                if caption_mod.mancano(json_load_rob(f"{d}/sceneggiatura.json")):
                    _scrivi_didascalie(slug, log=lambda m, _s=slug: _log_line(_s, "montaggio", str(m)))
            except scrittore_storie.Interrotto:
                raise
            except Exception as e:
                _log_line(slug, "montaggio", f"[warn] didascalie non scritte ({str(e)[:100]}): il montaggio continua")
            set_status(slug, state="montaggio", msg="montaggio reel IG + TikTok + carousel...")
            r = _esegui([PY, f"{BASE}/assemble.py", "--slug", slug])
            if r.returncode != 0:
                set_status(slug, state="errore", msg="montaggio fallito: " + (r.stderr or r.stdout)[-300:])
                return
            _log_line(slug, "fatto", "✓ tutto completato — reel IG + TikTok pronti")
            set_status(slug, state="fatto", msg="reel IG + TikTok pronti")
        except scrittore_storie.Interrotto:
            _fine_interrotto(slug)
        except Exception as e:
            _log_line(slug, "errore", str(e)[:300])
            set_status(slug, state="errore", msg=str(e)[:300])
        finally:
            _lavoro["slug"] = ""
            scrittore_storie.STOP.clear()

@app.post("/api/genera")
def genera_start():
    b = request.json or {}
    slug = b["slug"]
    if slug not in SLUGS:
        return jsonify({"ok": False, "msg": "slug sconosciuto"}), 400
    if _gen_lock.locked():
        return jsonify({"ok": False, "msg": "C'è già una lavorazione in corso: aspetta che finisca."}), 409
    _gen_logs.pop(slug, None)
    threading.Thread(target=genera_tutto, args=(slug, bool(b.get("tutto")), b.get("solo")), daemon=True).start()
    return jsonify({"ok": True})

@app.get("/api/pronunce")
def pronunce_leggi():
    """il dizionario delle pronunce: le correzioni di questo programma + da dove arriva quello condiviso."""
    return jsonify({"ok": True, "testo": pronuncia.leggi_locali(), "stato": pronuncia.stato()})

@app.post("/api/pronunce")
def pronunce_salva():
    b = request.json or {}
    testo = str(b.get("testo") or "")
    strane = pronuncia.controlla(testo)
    if strane:
        riga, cosa = strane[0]
        return jsonify({"ok": False, "msg": f"Riga {riga} non chiara: «{cosa}». "
                                             f"Il formato è:  parola scritta = come deve suonare"}), 400
    n = pronuncia.salva_locali(testo)
    return jsonify({"ok": True, "n": n, "stato": pronuncia.stato()})

@app.post("/api/pronunce/aggiungi")
def pronunce_aggiungi():
    b = request.json or {}
    try:
        n = pronuncia.aggiungi_locale(b.get("scritta") or "", b.get("detta") or "")
    except ValueError as e:
        return jsonify({"ok": False, "msg": str(e)}), 400
    return jsonify({"ok": True, "n": n, "testo": pronuncia.leggi_locali(), "stato": pronuncia.stato()})

@app.post("/api/pronunce/aggiorna")
def pronunce_aggiorna():
    ok, msg = pronuncia.aggiorna_condiviso()
    return jsonify({"ok": ok, "msg": msg, "stato": pronuncia.stato()})

@app.post("/api/pronunce/prova")
def pronunce_prova():
    """fa sentire come la voce legge una parola o una frase, col dizionario di adesso."""
    testo = str((request.json or {}).get("testo") or "").strip()[:300]
    if not testo:
        return jsonify({"ok": False, "msg": "scrivi una parola o una frase"}), 400
    out = "/tmp/prev_pronuncia.wav"
    r = subprocess.run([PYVOICE, "-c",
        "import sys, voice; voice.parla(voice.testo_voce(sys.argv[1]), sys.argv[2], 1.0)",
        testo, out], cwd=BASE, capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        return jsonify({"ok": False, "msg": (r.stderr or "")[-300:]}), 500
    return jsonify({"ok": True, "letto": pronuncia.testo_voce(testo), "url": f"/prev_pronuncia?t={int(time.time())}"})

@app.get("/prev_pronuncia")
def pronunce_prova_audio():
    f = "/tmp/prev_pronuncia.wav"
    if not os.path.isfile(f): abort(404)
    return send_file(f, mimetype="audio/wav")

@app.post("/api/interrompi")
def interrompi():
    """Ferma il lavoro in corso, qualunque sia e di qualunque storia sia."""
    if not _gen_lock.locked():
        return jsonify({"ok": False, "msg": "Non c'è nessun lavoro in corso."}), 409
    slug = _lavoro["slug"]
    scrittore_storie.ferma()                       # scrittura: chiude il collegamento con Ollama
    for ev in list(_gpu_choice_ev.values()):       # popup «GPU occupata» in attesa
        ev.set()
    p = _lavoro["proc"]                            # immagini, voce, musica, montaggio
    if p is not None and p.poll() is None:
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except OSError:
            pass
        def _forza(pp=p):
            if pp.poll() is None:
                try:
                    os.killpg(pp.pid, signal.SIGKILL)
                except OSError:
                    pass
        threading.Timer(5, _forza).start()
    return jsonify({"ok": True, "slug": slug})

@app.post("/api/gpu_choice")
def gpu_choice():
    """risposta al popup 'GPU occupata': 'svuota' (capace) oppure 'turbo'."""
    b = request.json or {}
    slug = b.get("slug") or ""
    choice = b.get("choice") or ""
    if slug not in SLUGS or choice not in ("svuota", "turbo"):
        return jsonify({"ok": False, "msg": "richiesta non valida"}), 400
    if slug not in _gpu_choice_ev:
        return jsonify({"ok": False, "msg": "nessuna scelta in attesa per questa storia"}), 409
    _gpu_choice_res[slug] = choice
    _gpu_choice_ev[slug].set()
    return jsonify({"ok": True})

@app.get("/api/sys")
def sysinfo():
    """Monitor di sistema: CPU, RAM, SWAP, disco, VRAM."""
    import psutil
    m = psutil.virtual_memory(); sw = psutil.swap_memory()
    d = shutil.disk_usage(BASE)
    cpu = psutil.cpu_percent(interval=None)
    gpu = None
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.used,memory.total,memory.free,utilization.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5)
        if out.returncode == 0 and out.stdout.strip():
            nome, used, tot, free, util = [x.strip() for x in out.stdout.strip().split(",")]
            gpu = {"nome": nome, "used": int(used), "total": int(tot),
                   "free": int(free), "util": int(util)}
    except Exception:
        pass
    return jsonify({
        "cpu": round(cpu, 1),
        "ram": {"used": m.used, "total": m.total},
        "swap": {"used": sw.used, "total": sw.total},
        "disk": {"used": d.used, "total": d.total},
        "gpu": gpu,
        "lavoro": (_lavoro["slug"] or "?") if _gen_lock.locked() else "",
        "core": psutil.cpu_count(logical=False) or 0, "thread": psutil.cpu_count() or 0,
        "piano": {k: (sistema.piano() or {}).get(k, {}).get("dove", "") for k in ("testi", "immagini", "voce")},
        "sistema_da_mostrare": bool((sistema.leggi() or {}).get("da_mostrare")),
    })

@app.get("/api/sistema")
def api_sistema():
    return jsonify(sistema.leggi() or sistema.controlla(scrittore_storie.MODEL))

@app.post("/api/sistema/ricontrolla")
def api_sistema_ricontrolla():
    return jsonify(sistema.controlla(scrittore_storie.MODEL, forza=True))

@app.post("/api/sistema/scelta")
def api_sistema_scelta():
    b = request.json or {}
    if b.get("chiave") != "testi" or b.get("valore") not in ("auto", "cpu"):
        return jsonify({"ok": False, "msg": "scelta non valida"}), 400
    return jsonify(sistema.imposta("testi", b["valore"], scrittore_storie.MODEL))

@app.post("/api/sistema/visto")
def api_sistema_visto():
    sistema.visto()
    return jsonify({"ok": True})

@app.get("/api/status/<slug>")
def status(slug):
    if not _slug_ok(slug):
        return jsonify({"state": "", "msg": ""}), 404
    p = status_path(slug)
    try:
        return jsonify(json.load(open(p)))
    except Exception:
        return jsonify({"state": "", "msg": ""})

def _salva_didascalie(slug, campi):
    """scrive le didascalie nella sceneggiatura, nell'archivio della citta' e nei file di testo."""
    citta = slug_citta(slug)
    d = dpath(slug)
    p = f"{d}/sceneggiatura.json"
    doc = json_load_rob(p)
    doc.update(campi)
    json_dump_atomic(doc, p)
    try:
        ap = f"{citta_lib.BASE}/{citta_lib.REG[citta]['archivio']}"
        arch = json_load_rob(ap)
        if slug in arch:
            arch[slug].update(campi)
            json_dump_atomic(arch, ap)
    except Exception:
        pass
    ig, tt = (doc.get("caption_ig") or "").strip(), (doc.get("caption_tt") or "").strip()
    for nome, testo in (("caption.txt", ig), ("caption_instagram.txt", ig), ("caption_tiktok.txt", tt)):
        if testo:
            with open(f"{d}/{nome}", "w", encoding="utf-8") as f:
                f.write(testo + "\n")
    return doc

def _scrivi_didascalie(slug, log=None):
    """le due didascalie (Instagram e TikTok): frasi dall'AI locale, regole a codice.
    Non fa mai fallire il lavoro che la chiama: senza AI le scrive a regola fissa."""
    log = log or (lambda m: None)
    citta = slug_citta(slug)
    nome = citta_lib.REG.get(citta, {}).get("nome", citta)
    doc = json_load_rob(f"{dpath(slug)}/sceneggiatura.json")
    log("📝 scrivo le didascalie per Instagram e TikTok…")
    campi = caption_mod.scrivi(doc, nome, log=log,
        chiedi_ai=lambda pr: scrittore_storie._ollama(pr, maxtok=900, ctx=8192, temp=0.6))
    _salva_didascalie(slug, campi)
    log(f"✓ didascalie pronte ({campi['caption_fonte']}): le trovi in fondo alla pagina")
    return campi

def _eta_regole(r):
    """giorni passati dall'ultima verifica delle regole (data gg/mm/aaaa nel file)."""
    try:
        g, m, a = (int(x) for x in str(r.get("verificate_il", "")).split("/"))
        import datetime
        return (datetime.date.today() - datetime.date(a, m, g)).days
    except Exception:
        return None

@app.get("/api/caption/<slug>")
def caption_leggi(slug):
    if not _slug_ok(slug):
        abort(404)
    try:
        doc = json_load_rob(f"{dpath(slug)}/sceneggiatura.json")
    except Exception:
        doc = {}
    r = caption_mod.regole()
    ig, tt = doc.get("caption_ig") or "", doc.get("caption_tt") or ""
    return jsonify({"ig": ig, "tt": tt, "fonte": doc.get("caption_fonte", ""),
                    "guai_ig": caption_mod.controlla(ig, "instagram", r) if ig else [],
                    "guai_tt": caption_mod.controlla(tt, "tiktok", r) if tt else [],
                    "regole": r, "regole_giorni": _eta_regole(r)})

@app.post("/api/caption/regole")
def caption_regole_salva():
    """le regole corrette dalla pagina: restano su questo PC, con la data di oggi."""
    ok, msg = caption_mod.salva_locali(request.json or {}, time.strftime("%d/%m/%Y"))
    return jsonify({"ok": ok, "msg": msg}), (200 if ok else 400)

@app.post("/api/caption/controlla")
def caption_controlla():
    b = request.json or {}
    r = caption_mod.regole()
    return jsonify({"guai_ig": caption_mod.controlla(b.get("ig", ""), "instagram", r),
                    "guai_tt": caption_mod.controlla(b.get("tt", ""), "tiktok", r)})

@app.post("/api/caption/salva")
def caption_salva():
    b = request.json or {}
    slug = b.get("slug", "")
    if not _slug_ok(slug):
        return jsonify({"ok": False, "msg": "slug sconosciuto"}), 400
    r = caption_mod.regole()
    campi = {"caption_ig": str(b.get("ig", "")).strip(), "caption_tt": str(b.get("tt", "")).strip(),
             "caption_fonte": "ritoccate a mano"}
    _salva_didascalie(slug, campi)
    return jsonify({"ok": True, "guai_ig": caption_mod.controlla(campi["caption_ig"], "instagram", r),
                    "guai_tt": caption_mod.controlla(campi["caption_tt"], "tiktok", r)})

@app.post("/api/caption/scrivi")
def caption_scrivi():
    """riscrive le due didascalie con l'AI locale. Aspetta la fine (1-4 minuti su CPU)."""
    slug = (request.json or {}).get("slug", "")
    if not _slug_ok(slug):
        return jsonify({"ok": False, "msg": "slug sconosciuto"}), 400
    if not _gen_lock.acquire(blocking=False):
        return jsonify({"ok": False, "msg": "c'è già un lavoro in corso: aspetta che finisca"}), 409
    try:
        _inizio_lavoro(slug)
        campi = _scrivi_didascalie(slug)
        return jsonify({"ok": True, "fonte": campi["caption_fonte"]})
    except scrittore_storie.Interrotto:
        return jsonify({"ok": False, "msg": "interrotto: le didascalie di prima restano"}), 200
    except Exception as e:
        return jsonify({"ok": False, "msg": str(e)[:200]}), 500
    finally:
        _lavoro["slug"] = ""
        scrittore_storie.STOP.clear()
        _gen_lock.release()

def _sposta_invito(slug):
    """Prima di voce e montaggio: se l'ultima tavola ha ancora l'invito a seguire
    aggiunto dalle versioni 2.8.12-2.8.14, lo toglie (ora ha una schermata sua).
    Ritorna True se ha cambiato qualcosa."""
    try:
        p = f"{dpath(slug)}/sceneggiatura.json"
        d = json_load_rob(p)
        if scrittore_storie.togli_invito_dalla_tavola(d):
            json_dump_atomic(d, p)
            return True
    except Exception:
        pass
    return False

def _reel_vecchio(d, slug, tavole=()):
    """Perche' il reel va rimontato: "testi" (testi salvati dopo il video),
    "immagini" (una tavola rifatta o ripristinata dopo il video), oppure ""."""
    try:
        reel = f"{d}/reel_{slug}.mp4"
        if not os.path.exists(reel):
            return ""
        t_reel = os.path.getmtime(reel) + 1
        if os.path.getmtime(f"{d}/sceneggiatura.json") > t_reel:
            return "testi"
        for t in tavole:
            f = f"{d}/images/tavola_{int(t['n']):02d}.png"
            if os.path.exists(f) and os.path.getmtime(f) > t_reel:
                return "immagini"
        # la voce del video ha letto questi testi: se col dizionario di adesso
        # verrebbero letti in modo diverso, una pronuncia usata qui e' cambiata
        fv = f"{d}/voce_testi.json"
        if os.path.exists(fv):
            letti = json.load(open(fv, encoding="utf-8"))
            ora = [p["testo"] for p in pronuncia.testi_della_storia({"tavole": list(tavole)}, slug_citta(slug))]
            if letti != ora:
                return "pronunce"
    except (OSError, KeyError, ValueError, TypeError):
        pass
    return ""

@app.get("/api/wf/<slug>")
def workflow(slug):
    """Checklist del workflow in stile Salesforce: a che punto e' la storia.
    Passo passo: Testo -> Immagini -> Voce -> Musica -> Reel."""
    if slug not in SLUGS:
        abort(404)
    d = dpath(slug)
    try:
        doc = json_load_rob(f"{d}/sceneggiatura.json") or {"tavole": []}
    except Exception:
        doc = {"tavole": []}
    tav = doc.get("tavole", [])
    n = len(tav)
    def _scritto(o):
        s = str(o or "").strip()
        return bool(s) and not s.upper().startswith("TODO")
    testi = sum(1 for t in tav if _scritto(t.get("overlay")))
    img = sum(1 for t in tav if os.path.exists(f"{d}/images/tavola_{int(t['n']):02d}.png"))
    st = {}
    p = status_path(slug)
    if os.path.exists(p):
        try: st = json.load(open(p))
        except Exception: pass
    return jsonify({
        "n": n, "testi": testi, "immagini": img,
        "voce": os.path.exists(f"{d}/voce.wav"),
        "musica": os.path.exists(f"{d}/musica.wav"),
        "video": os.path.exists(f"{d}/reel_{slug}.mp4"),
        "video_tt": os.path.exists(f"{d}/reel_{slug}_TikTok.mp4"),
        "reel_vecchio": bool(_reel_vecchio(d, slug, tav)),
        "reel_motivo": _reel_vecchio(d, slug, tav),
        "stato": st.get("state", ""),
        "gen_i": st.get("gen_i", 0), "gen_tot": st.get("gen_tot", 0),
    })

PAGE = open(f"{BASE}/studio.html", encoding="utf-8").read()

if __name__ == "__main__":
    _reset_stati_morti()
    _sincronizza_db()
    # dizionario delle pronunce degli audiolibri: lo scarico in sottofondo, senza far aspettare l'avvio
    threading.Thread(target=lambda: pronuncia.aggiorna_condiviso(), daemon=True).start()
    # controllo del computer: primo avvio, oppure scheda video / memoria / processore cambiati
    try:
        _sis = sistema.controlla(scrittore_storie.MODEL)
        _p = _sis["piano"]
        print(f"Sistema ({_sis['motivo']}): testi -> {_p['testi']['come']} · immagini -> {_p['immagini']['come']} · "
              f"montaggio -> {_p['montaggio']['come']}", flush=True)
    except Exception as _e:
        print(f"[warn] controllo del sistema non riuscito: {_e}", flush=True)
    print(f"Studio {VERSION} (build {BUILD}): http://localhost:8777", flush=True)
    app.run(host="0.0.0.0", port=8777, threaded=True)
